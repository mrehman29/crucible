import { describe, expect, it, vi } from 'vitest';
import { initialMonitor, monitorReducer, SseController, SseParser, type MonitorState, type RunState, type WireEvent } from '../../src/lib/sse';

const frame = (id: number, event: string, data: object) => `id: ${id}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

describe('SseParser', () => {
  it('parses frames split across chunks, CRLF, comments and keepalives', () => {
    const p = new SseParser();
    const all = `: keepalive\n\n${frame(1, 'progress', { tasks_done: 1, tasks_total: 4 })}`.replace(/\n/g, '\r\n') + frame(2, 'state', { status: 'running' });
    const out: WireEvent[] = [];
    for (let i = 0; i < all.length; i += 7) out.push(...p.feed(all.slice(i, i + 7)));
    expect(out.map((e) => [e.id, e.event])).toEqual([
      [1, 'progress'],
      [2, 'state'],
    ]);
    expect(out[0].data).toEqual({ tasks_done: 1, tasks_total: 4 });
    expect(out[0].ts).toBe(''); // WP1 wire omits ts (recorded contract gap)
  });
  it('accepts an optional ts line and ignores malformed frames', () => {
    const p = new SseParser();
    const evs = p.feed('id: 3\nevent: state\nts: 2026-01-01T00:00:00Z\ndata: {"status":"done"}\n\nid: x\nevent: state\ndata: {}\n\nid: 4\nevent: state\ndata: {bad\n\n');
    expect(evs).toHaveLength(1);
    expect(evs[0].ts).toBe('2026-01-01T00:00:00Z');
  });
});

const snap = (over: Partial<RunState> = {}): RunState =>
  ({
    study: 's',
    run_id: 'r1',
    status: 'running',
    tasks_done: 2,
    tasks_total: 8,
    progress: { A: { on: { s1: { done: 2, total: 4 } } }, B: { on: { s1: { done: 0, total: 4 } } } },
    errors: {},
    ...over,
  }) as RunState;
const ev = (id: number, event: string, data: Record<string, unknown>): WireEvent => ({ id, event, data, ts: '' });
const run = (s: MonitorState, evs: WireEvent[]) => evs.reduce((acc, e) => monitorReducer(acc, { type: 'event', ev: e, at: 1 }), s);

describe('monitorReducer', () => {
  const base = monitorReducer(initialMonitor, { type: 'snapshot', state: snap() });

  it('applies a live task_result + progress to the matrix', () => {
    const s = run(base, [ev(10, 'task_result', { model_label: 'B', thinking: true, suite: 's1', tok_per_s: 41.5, error: 'timeout' }), ev(11, 'progress', { tasks_done: 3, tasks_total: 8 })]);
    expect(s.snapshot?.tasks_done).toBe(3);
    expect((s.snapshot?.progress as never)['B']['on']['s1']).toEqual({ done: 1, total: 4, errors: 1 });
    expect(s.snapshot?.errors).toEqual({ timeout: 1 });
    expect(s.liveTokS).toBe(41.5);
    expect(s.lastEventId).toBe(11);
  });

  it('replayed history after a snapshot never counts twice', () => {
    // Snapshot already has 2 done; the server replays the two events that produced them.
    const s = run(base, [
      ev(1, 'task_result', { model_label: 'A', thinking: true, suite: 's1' }),
      ev(2, 'progress', { tasks_done: 1, tasks_total: 8 }),
      ev(3, 'task_result', { model_label: 'A', thinking: true, suite: 's1' }),
      ev(4, 'progress', { tasks_done: 2, tasks_total: 8 }),
    ]);
    expect(s.snapshot?.tasks_done).toBe(2);
    expect((s.snapshot?.progress as never)['A']['on']['s1']).toEqual({ done: 2, total: 4 });
  });

  it('ignores events with id ≤ lastEventId (reconnect dedupe)', () => {
    const once = run(base, [ev(5, 'task_result', { model_label: 'B', thinking: true, suite: 's1' }), ev(6, 'progress', { tasks_done: 3 })]);
    const twice = run(once, [ev(5, 'task_result', { model_label: 'B', thinking: true, suite: 's1' }), ev(6, 'progress', { tasks_done: 3 })]);
    expect(twice).toBe(once);
  });

  it('operator prompt is set by the event and cleared when the run goes active', () => {
    const p = { prompt_id: 'p1', model_label: 'B', server_model_key: 'key-b', host: 'h', ctx_len: 8192, reason: 'not loaded', steps: ['Load'] };
    let s = run(base, [ev(7, 'operator_prompt', p), ev(8, 'state', { status: 'paused', sub_state: 'waiting_operator' })]);
    expect(s.prompt?.prompt_id).toBe('p1');
    expect(s.snapshot?.sub_state).toBe('waiting_operator');
    s = run(s, [ev(9, 'state', { status: 'running', sub_state: null })]);
    expect(s.prompt).toBeNull();
  });

  it('marks "resumed" only after an authoritative interrupted snapshot', () => {
    const interrupted = monitorReducer(initialMonitor, { type: 'snapshot', state: snap({ status: 'interrupted' }) });
    const s = run(interrupted, [ev(20, 'state', { status: 'running' })]);
    expect(s.resumedAt).toBe(1);
    // replayed history of an old interruption does not toast on page load
    const live = run(base, [ev(1, 'state', { status: 'interrupted' }), ev(2, 'state', { status: 'running' })]);
    expect(live.resumedAt).toBeNull();
  });

  it('terminal state clears the current task', () => {
    const s = run(monitorReducer(initialMonitor, { type: 'snapshot', state: snap({ current_task: { task_id: 't' } }) }), [ev(30, 'state', { status: 'done' })]);
    expect(s.snapshot?.status).toBe('done');
    expect(s.snapshot?.current_task).toBeNull();
  });
});

function streamResponse(chunks: string[]): Response {
  const enc = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(c) {
        chunks.forEach((x) => c.enqueue(enc.encode(x)));
        c.close();
      },
    }),
    { status: 200, headers: { 'content-type': 'text/event-stream' } },
  );
}

describe('SseController', () => {
  it('sends Last-Event-ID, reconciles after close and stops on terminal', async () => {
    const seen: WireEvent[] = [];
    let last = 0;
    const conns: string[] = [];
    const statuses = ['running', 'done'];
    const fetchImpl = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const h = init?.headers as Record<string, string>;
      return streamResponse([frame(last + 1, 'progress', { tasks_done: last + 1, h: h['Last-Event-ID'] ?? null })]);
    });
    const done = new Promise<void>((resolve) => {
      const c = new SseController({
        runId: 'r1',
        fetchImpl: fetchImpl as unknown as typeof fetch,
        reconcile: async () => ({ status: statuses.shift() ?? 'done' }) as RunState,
        onEvent: (e) => {
          seen.push(e);
          last = e.id;
        },
        onConn: (x) => {
          conns.push(x);
          if (x === 'closed') resolve();
        },
        getLastEventId: () => last,
        sleep: async () => undefined,
      });
      c.subscribe();
    });
    await done;
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(seen.map((e) => e.data.h)).toEqual([null, '1']);
    expect(conns).toContain('reconnecting');
    expect(conns.at(-1)).toBe('closed');
  });

  it('does not reconnect when the run pauses (expected server close)', async () => {
    const fetchImpl = vi.fn(async () => streamResponse([]));
    const conns: string[] = [];
    await new Promise<void>((resolve) => {
      new SseController({
        runId: 'r1',
        fetchImpl: fetchImpl as unknown as typeof fetch,
        reconcile: async () => ({ status: 'paused' }) as RunState,
        onEvent: () => undefined,
        onConn: (x) => {
          conns.push(x);
          if (x === 'idle') resolve();
        },
        getLastEventId: () => 0,
        sleep: async () => undefined,
      }).subscribe();
    });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it('backs off exponentially with a cap', () => {
    const c = new SseController({ runId: 'r', reconcile: async () => null, onEvent: () => undefined, onConn: () => undefined, getLastEventId: () => 0, baseDelayMs: 500, maxDelayMs: 4000 });
    expect([1, 2, 3, 4, 5].map((n) => c.backoff(n))).toEqual([500, 1000, 2000, 4000, 4000]);
  });
});
