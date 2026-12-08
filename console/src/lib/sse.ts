/**
 * Run-monitor SSE: wire parser, idempotent reducer and a fetch-based controller.
 *
 * Wire format is the frozen OpenAPI `SseEvent` envelope over standard SSE framing
 * (`id:`, `event:`, `data:` lines; `:` comment keepalives). `fetch` streaming is used
 * instead of `EventSource` so reconnects use bounded backoff and always send
 * `Last-Event-ID` explicitly.
 */
import type { Schemas } from '../api/client';

export type RunState = Schemas['RunStateResponse'];
export type SseEventName = Schemas['SseEvent']['event'];

export interface WireEvent {
  id: number;
  event: SseEventName | string;
  data: Record<string, unknown>;
  ts: string;
}

/** Incremental parser. Feed text chunks; returns complete events. */
export class SseParser {
  private buf = '';
  private id: string | null = null;
  private event: string | null = null;
  private data: string[] = [];
  private ts: string | null = null;

  feed(chunk: string): WireEvent[] {
    this.buf += chunk;
    const out: WireEvent[] = [];
    let idx: number;
    while ((idx = this.buf.search(/\r\n|\r|\n/)) >= 0) {
      // A trailing CR may be the first half of a CRLF split across chunks: wait for more.
      if (this.buf[idx] === '\r' && idx === this.buf.length - 1) break;
      const line = this.buf.slice(0, idx);
      const nl = this.buf[idx] === '\r' && this.buf[idx + 1] === '\n' ? 2 : 1;
      this.buf = this.buf.slice(idx + nl);
      if (line === '') {
        const ev = this.dispatch();
        if (ev) out.push(ev);
        continue;
      }
      if (line.startsWith(':')) continue;
      const colon = line.indexOf(':');
      const field = colon >= 0 ? line.slice(0, colon) : line;
      let value = colon >= 0 ? line.slice(colon + 1) : '';
      if (value.startsWith(' ')) value = value.slice(1);
      if (field === 'id') this.id = value;
      else if (field === 'event') this.event = value;
      else if (field === 'data') this.data.push(value);
      else if (field === 'ts') this.ts = value;
    }
    return out;
  }

  private dispatch(): WireEvent | null {
    const id = this.id;
    const event = this.event;
    const raw = this.data.join('\n');
    const tsLine = this.ts;
    this.id = null;
    this.event = null;
    this.data = [];
    this.ts = null;
    if (id === null || !/^\d+$/.test(id) || !event) return null;
    let data: Record<string, unknown> = {};
    if (raw) {
      try {
        const parsed: unknown = JSON.parse(raw);
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) data = parsed as Record<string, unknown>;
      } catch {
        return null;
      }
    }
    // The frozen envelope declares `ts`; the WP1 stream currently omits it (contract gap),
    // so callers fall back to the receive time.
    const ts = tsLine ?? (typeof data.ts === 'string' ? data.ts : '');
    return { id: Number(id), event, data, ts };
  }
}

export type ConnState = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed';

export interface LogEntry {
  id: number;
  event: string;
  ts: string;
  receivedAt: number;
  summary: string;
}

export interface OperatorPrompt {
  prompt_id: string;
  model_label?: string;
  model_id?: string;
  server_model_key?: string;
  host?: string;
  ctx_len?: number;
  reason?: string;
  steps?: string[];
}

export interface MonitorState {
  snapshot: RunState | null;
  lastEventId: number;
  log: LogEntry[];
  liveTokS: number | null;
  liveModel: string | null;
  prompt: OperatorPrompt | null;
  hostChecks: Record<string, unknown>[];
  resumedAt: number | null;
  conn: ConnState;
  /** Last task_result, applied to the matrix only when its `progress` event moves past the snapshot. */
  pendingResult: Record<string, unknown> | null;
  /** Status from the last authoritative snapshot (replayed history never triggers "resumed"). */
  snapStatus: string | null;
}

export const initialMonitor: MonitorState = {
  snapshot: null,
  lastEventId: 0,
  log: [],
  liveTokS: null,
  liveModel: null,
  prompt: null,
  hostChecks: [],
  resumedAt: null,
  conn: 'idle',
  pendingResult: null,
  snapStatus: null,
};

export type MonitorAction =
  | { type: 'snapshot'; state: RunState; at?: number }
  | { type: 'event'; ev: WireEvent; at?: number }
  | { type: 'conn'; conn: ConnState };

export const TERMINAL = new Set(['done', 'cancelled', 'failed']);
export const STREAM_CLOSING = new Set(['paused', 'interrupted']);
const ACTIVE_RESUME = new Set(['queued', 'preflight', 'running']);

const str = (v: unknown): string => (typeof v === 'string' ? v : v === null || v === undefined ? '' : String(v));
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

export function summarize(ev: WireEvent): string {
  const d = ev.data;
  // A server-written one-line summary wins over the generic one.
  if (typeof d.summary === 'string' && d.summary) return d.summary;
  switch (ev.event) {
    case 'progress':
      return `${str(d.tasks_done)} / ${str(d.tasks_total)} tasks`;
    case 'current_task':
      return [d.task_id, d.model_label, d.thinking === true ? 'on' : d.thinking === false ? 'off' : '', d.suite]
        .map(str)
        .filter(Boolean)
        .join(' · ');
    case 'task_result': {
      const verdict = d.error ? `error ${str(d.error)}` : d.passed ? 'passed' : 'failed';
      return [d.task_id, d.model_label, d.thinking === true ? 'on' : d.thinking === false ? 'off' : '', verdict]
        .map(str)
        .filter(Boolean)
        .join(' · ');
    }
    case 'operator_prompt':
      return d.server_model_key
        ? `Load ${str(d.server_model_key)} at ${str(d.host)}${d.ctx_len ? ` with ctx ${str(d.ctx_len)}` : ''}, then Continue`
        : 'Operator action required';
    case 'host_check':
      return [d.status, d.model_key, d.detail].map(str).filter(Boolean).join(' · ');
    case 'state':
      return [d.status, d.sub_state, d.reason, d.error].map(str).filter(Boolean).join(' · ');
    case 'warning':
    case 'error':
      return str(d.message) || Object.entries(d).map(([k, v]) => `${k}=${str(v)}`).join(' ');
    default:
      return '';
  }
}

type Matrix = Record<string, Record<string, Record<string, { done: number; total: number; errors?: number }>>>;

function asMatrix(p: unknown): Matrix | null {
  return p && typeof p === 'object' ? (p as Matrix) : null;
}

function applyResult(snap: RunState, d: Record<string, unknown>): void {
  const m = asMatrix(snap.progress);
  const label = str(d.model_label);
  const mode = d.thinking === true ? 'on' : d.thinking === false ? 'off' : '';
  const suite = str(d.suite);
  const cell = m?.[label]?.[mode]?.[suite];
  if (m && cell) {
    const copy: Matrix = structuredClone(m);
    const c = copy[label][mode][suite];
    c.done = Math.min(c.total, c.done + 1);
    if (d.error) c.errors = (c.errors ?? 0) + 1;
    snap.progress = copy;
  }
  if (d.error) {
    const errs = { ...(snap.errors ?? {}) };
    const k = str(d.error);
    errs[k] = (errs[k] ?? 0) + 1;
    snap.errors = errs;
  }
}

/** Reducer. Events with id ≤ lastEventId are ignored, so replays are no-ops. */
export function monitorReducer(s: MonitorState, a: MonitorAction): MonitorState {
  if (a.type === 'conn') return s.conn === a.conn ? s : { ...s, conn: a.conn };
  if (a.type === 'snapshot') {
    const prevStatus = s.snapshot?.status;
    const st = a.state;
    const promptObj = st.prompt && typeof st.prompt === 'object' ? (st.prompt as unknown as OperatorPrompt) : null;
    const waiting = st.sub_state === 'waiting_operator' || st.status === 'waiting_operator';
    const resumed =
      prevStatus === 'interrupted' && st.status && ACTIVE_RESUME.has(st.status) ? (a.at ?? Date.now()) : s.resumedAt;
    return {
      ...s,
      snapshot: st,
      snapStatus: st.status ?? null,
      prompt: waiting && promptObj?.prompt_id ? promptObj : waiting ? s.prompt : null,
      resumedAt: resumed,
    };
  }
  const ev = a.ev;
  if (ev.id <= s.lastEventId) return s;
  const at = a.at ?? Date.now();
  const next: MonitorState = {
    ...s,
    lastEventId: ev.id,
    log: [{ id: ev.id, event: ev.event, ts: ev.ts, receivedAt: at, summary: summarize(ev) }, ...s.log].slice(0, 200),
  };
  const snap = s.snapshot ? { ...s.snapshot } : null;
  const d = ev.data;
  switch (ev.event) {
    case 'progress':
      if (snap) {
        const done = num(d.tasks_done);
        const total = num(d.tasks_total);
        // Replayed events (Last-Event-ID 0 after a snapshot) carry older absolute counts:
        // counts only move forward, and a task_result is applied to the matrix only when its
        // progress event is ahead of what the snapshot already contains. Nothing counts twice.
        const before = snap.tasks_done ?? 0;
        if (done !== null && done > before) {
          snap.tasks_done = done;
          if (s.pendingResult) applyResult(snap, s.pendingResult);
        }
        if (total !== null) snap.tasks_total = total;
      }
      next.pendingResult = null;
      break;
    case 'current_task':
      if (snap) snap.current_task = d;
      break;
    case 'task_result': {
      const t = num(d.tok_per_s);
      if (t !== null && t > 0) next.liveTokS = t;
      next.liveModel = str(d.model_label) || next.liveModel;
      next.pendingResult = d;
      break;
    }
    case 'operator_prompt':
      if (typeof d.prompt_id === 'string') next.prompt = d as unknown as OperatorPrompt;
      break;
    case 'host_check':
      next.hostChecks = [d, ...s.hostChecks].slice(0, 20);
      break;
    case 'state': {
      const status = str(d.status);
      if (snap && status) {
        const prev = snap.status;
        snap.status = status as RunState['status'];
        if (typeof d.sub_state === 'string' || d.sub_state === null) snap.sub_state = d.sub_state as RunState['sub_state'];
        const done = num(d.tasks_done);
        if (done !== null && done > (snap.tasks_done ?? 0)) snap.tasks_done = done;
        if (num(d.tasks_total) !== null) snap.tasks_total = num(d.tasks_total)!;
        if (prev === 'interrupted' && s.snapStatus === 'interrupted' && ACTIVE_RESUME.has(status)) {
          next.resumedAt = at;
          next.snapStatus = status;
        }
        if (ACTIVE_RESUME.has(status)) next.prompt = null;
        if (TERMINAL.has(status)) snap.current_task = null;
      }
      break;
    }
    default:
      break;
  }
  next.snapshot = snap;
  return next;
}

export interface ControllerOptions {
  runId: string;
  /** Fetch the authoritative status (GET /api/runs/{id}); used to reconcile after every close. */
  reconcile: () => Promise<RunState | null>;
  onEvent: (ev: WireEvent) => void;
  onConn: (c: ConnState) => void;
  getLastEventId: () => number;
  fetchImpl?: typeof fetch;
  baseDelayMs?: number;
  maxDelayMs?: number;
  sleep?: (ms: number) => Promise<void>;
}

/** Per-monitor SSE controller. One active stream at a time; safe to call subscribe() again. */
export class SseController {
  private o: Required<Omit<ControllerOptions, 'fetchImpl'>> & { fetchImpl: typeof fetch };
  private abort: AbortController | null = null;
  private generation = 0;
  private stopped = false;
  attempts = 0;

  constructor(opts: ControllerOptions) {
    this.o = {
      baseDelayMs: 500,
      maxDelayMs: 10_000,
      sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
      fetchImpl: opts.fetchImpl ?? ((...args) => fetch(...args)),
      ...opts,
    } as typeof this.o;
  }

  /** Start (or restart) the stream from the last received event id. */
  subscribe(): void {
    this.stopped = false;
    this.abort?.abort();
    const gen = ++this.generation;
    void this.loop(gen);
  }

  stop(): void {
    this.stopped = true;
    this.generation++;
    this.abort?.abort();
    this.abort = null;
  }

  backoff(attempt: number): number {
    return Math.min(this.o.maxDelayMs, this.o.baseDelayMs * 2 ** Math.max(0, attempt - 1));
  }

  private async loop(gen: number): Promise<void> {
    this.attempts = 0;
    while (!this.stopped && gen === this.generation) {
      this.o.onConn(this.attempts === 0 ? 'connecting' : 'reconnecting');
      const ok = await this.streamOnce(gen);
      if (this.stopped || gen !== this.generation) return;
      // Stream closed: reconcile with the authoritative status.
      const state: RunState | null = await this.o.reconcile().catch(() => null);
      if (this.stopped || gen !== this.generation) return;
      const status = state?.status ?? '';
      if (TERMINAL.has(status)) {
        this.o.onConn('closed');
        return;
      }
      if (STREAM_CLOSING.has(status)) {
        // Expected server-side close; wait for an explicit resubscribe after resume/continue.
        this.o.onConn('idle');
        return;
      }
      this.attempts = ok ? 1 : this.attempts + 1;
      this.o.onConn('reconnecting');
      await this.o.sleep(this.backoff(this.attempts));
    }
  }

  /** Returns true when the stream opened (HTTP 200) before closing. */
  private async streamOnce(gen: number): Promise<boolean> {
    const ac = new AbortController();
    this.abort = ac;
    const headers: Record<string, string> = { Accept: 'text/event-stream' };
    const last = this.o.getLastEventId();
    if (last > 0) headers['Last-Event-ID'] = String(last);
    let opened = false;
    try {
      const res = await this.o.fetchImpl(`/api/runs/${encodeURIComponent(this.o.runId)}/events`, {
        headers,
        signal: ac.signal,
        cache: 'no-store',
      });
      if (!res.ok || !res.body) return false;
      opened = true;
      this.o.onConn('open');
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      const parser = new SseParser();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        if (gen !== this.generation) {
          await reader.cancel().catch(() => undefined);
          break;
        }
        for (const ev of parser.feed(dec.decode(value, { stream: true }))) this.o.onEvent(ev);
      }
    } catch {
      // transport failure → handled by the caller as an unexpected close
    } finally {
      if (this.abort === ac) this.abort = null;
    }
    return opened;
  }
}
