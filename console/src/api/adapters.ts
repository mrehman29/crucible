/**
 * Runtime guards for the parts of the frozen schema declared as broad objects
 * (`additionalProperties: true`). Adapters only read documented/accepted (A5.8 G01–G26)
 * field names, never invent values, and return `null`/`undefined` for anything missing so
 * the UI can label the degradation explicitly.
 */
import type { Schemas } from './client';
import { asCI, type CI } from '../lib/format';

type Obj = Record<string, unknown>;
export const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);

/* ---------- Hosts (G04) ---------- */

export type HostState = 'up' | 'down' | 'error' | 'unknown';

export function hostState(status: string | undefined): HostState {
  if (status === 'up' || status === 'down' || status === 'error') return status;
  return 'unknown';
}

export interface HostView {
  raw: Schemas['HostStatus'];
  name: string;
  endpoint: string;
  backend: string;
  remote: boolean;
  state: HostState;
  latencyMs: number | null;
  loadedModels: string[];
  configuredModels: string[];
  engineHistory: string[];
  apiKeyEnv: string | null;
  error: string | null;
  httpStatus: number | null;
  /** Fields accepted in G04 but not typed in the frozen schema; shown only when present. */
  mode: string | null;
  versions: string | null;
  gpu: string | null;
  /** G04 extras, shown only when present. */
  serverVersion: string | null;
  engineVersion: string | null;
  loaded: { model: string; ctxLen: number | null; modelId: string | null } | null;
  checkedAt: string | null;
  errorDetail: string | null;
  statusDetail: string | null;
  driftDetail: string | null;
  serverLabel: string | null;
  engineRuns: { run: string; engine: string }[];
}

/** Host fields a probe measures; everything else (configuration, engine history) comes from fresh data. */
export const PROBE_MEASURED_FIELDS = ['status', 'latency_ms', 'models', 'error', 'http_status'] as const;

/**
 * Overlay the last explicit host check on a later unprobed refresh. For a host the fresh
 * data reports as unchecked, only the fields the probe measured are taken from the probe,
 * and only when the probe found it non-unknown; the fresh row keeps its configuration
 * (configured models, engine history, backend). Hosts the probe never covered stay
 * unchecked, and checked fresh data wins.
 */
/**
 * Identity a retained measurement must match: host name, endpoint and authentication
 * configuration (the name of the API-key environment variable; its value is never read
 * here). Changing the key variable invalidates an earlier authenticated result.
 */
function probeKey(h: Schemas['HostStatus']): string {
  return [h.name, h.endpoint, h.api_key_env ?? ''].join('\u0000');
}

export function mergeProbedEnv(
  fresh: Schemas['EnvStatusResponse'] | null,
  probe: Schemas['EnvStatusResponse'] | null,
): Schemas['EnvStatusResponse'] | null {
  if (!fresh || !probe) return fresh;
  const probed = new Map((probe.hosts ?? []).map((h) => [probeKey(h), h]));
  return {
    ...fresh,
    hosts: (fresh.hosts ?? []).map((h) => {
      const last = probed.get(probeKey(h));
      if (!last || toHost(h).state !== 'unknown' || toHost(last).state === 'unknown') return h;
      const measured: Obj = {};
      for (const key of PROBE_MEASURED_FIELDS) {
        if (key in last) measured[key] = (last as unknown as Obj)[key];
      }
      return { ...h, ...measured } as Schemas['HostStatus'];
    }),
  };
}

/** The applied host check, tagged with the sequence number it was started with. */
export interface ProbeState {
  seq: number;
  result: Schemas['EnvStatusResponse'];
}

/**
 * Apply a host-check result started as check number ``seq``. A completion older than the
 * result already applied is ignored, so a slow earlier check cannot overwrite a newer one.
 */
export function acceptProbe(current: ProbeState | null, seq: number, result: Schemas['EnvStatusResponse']): ProbeState | null {
  if (current && current.seq > seq) return current;
  return { seq, result };
}

export function toHost(h: Schemas['HostStatus']): HostView {
  const x = h as unknown as Obj;
  const cfg = Array.isArray(x.configured_models) ? x.configured_models.filter((m): m is string => typeof m === 'string') : [];
  const versions = isObj(x.versions)
    ? Object.entries(x.versions)
        .map(([k, v]) => `${k} ${String(v)}`)
        .join(' · ')
    : str(x.engine_version) ?? str(x.versions);
  const gpu = isObj(x.gpu) ? str(x.gpu.name) ?? JSON.stringify(x.gpu) : str(x.gpu);
  return {
    raw: h,
    name: h.name,
    endpoint: h.endpoint,
    backend: h.backend,
    remote: h.remote,
    state: hostState(h.status),
    latencyMs: h.latency_ms ?? null,
    loadedModels: h.models ?? [],
    configuredModels: cfg,
    engineHistory: h.engine_history ?? [],
    apiKeyEnv: h.api_key_env ?? null,
    error: str(x.error),
    httpStatus: num(x.http_status),
    mode: str(x.mode),
    versions: versions ?? null,
    gpu: gpu ?? null,
    serverVersion: str(x.server_version),
    engineVersion: str(x.engine_version),
    loaded: isObj(x.loaded) && str(x.loaded.model) ? { model: String(x.loaded.model), ctxLen: num(x.loaded.ctx_len), modelId: str(x.loaded.model_id) } : null,
    statusDetail: str(x.status_detail),
    driftDetail: str(x.drift_detail),
    serverLabel: str(x.server_label),
    checkedAt: str(x.checked_at),
    errorDetail: str(x.error_detail),
    // engine_history entries are "<run_id> · <engine>" (G04); a bare engine string has no run.
    engineRuns: (h.engine_history ?? []).map((e) => {
      const i = e.indexOf(' · ');
      return i > 0 ? { run: e.slice(0, i), engine: e.slice(i + 3) } : { run: '', engine: e };
    }),
  };
}

/* ---------- Models (G03/G20) ---------- */

export type ModelSummary = Schemas['ModelSummary'] & Partial<Schemas['ModelSpec']> & { error?: string };

export function modelTags(m: ModelSummary): Record<string, string> {
  const t = (m as Obj).tags;
  if (!isObj(t)) return {};
  return Object.fromEntries(Object.entries(t).map(([k, v]) => [k, String(v)]));
}

export function modelServing(m: ModelSummary): Partial<Schemas['ServingSpec']> {
  const s = (m as Obj).serving;
  return isObj(s) ? (s as Partial<Schemas['ServingSpec']>) : {};
}

export function modelReasoning(m: ModelSummary): Partial<Schemas['ReasoningSpec']> {
  const s = (m as Obj).reasoning;
  return isObj(s) ? (s as Partial<Schemas['ReasoningSpec']>) : {};
}

export function modelSha(m: ModelSummary): string | null | undefined {
  const a = (m as Obj).artifact;
  return isObj(a) ? (a.sha256 as string | null | undefined) : undefined;
}

/* ---------- Studies (G06) ---------- */

export type StudyItem = Schemas['StudySpec'] | ({ name: string; error?: string } & Obj);

export interface StudyView {
  name: string;
  title: string;
  labels: string[];
  models: Record<string, string>;
  suites: string[];
  modes: string[];
  comparisons: number;
  hypotheses: number;
  autoHypotheses: number;
  publicSeeds: number[];
  privateEnv: string | null;
  error: string | null;
  /** Study-level backend override (e.g. mock for CI smoke studies). */
  backend: string | null;
}

export function toStudy(s: StudyItem | Record<string, unknown>): StudyView {
  const x = s as Obj;
  const models = isObj(x.models) ? (Object.fromEntries(Object.entries(x.models).map(([k, v]) => [k, String(v)])) as Record<string, string>) : {};
  const seeds = isObj(x.seeds) ? x.seeds : {};
  const hyps = Array.isArray(x.hypotheses) ? x.hypotheses : [];
  return {
    name: String(x.name ?? ''),
    title: str(x.title) ?? String(x.name ?? ''),
    labels: Object.keys(models),
    models,
    suites: Array.isArray(x.suites) ? x.suites.map(String) : [],
    modes: Array.isArray(x.thinking_modes) ? x.thinking_modes.map(String) : [],
    comparisons: Array.isArray(x.comparisons) ? x.comparisons.length : 0,
    hypotheses: hyps.length,
    autoHypotheses: hyps.filter((h) => isObj(h) && isObj(h.check)).length,
    publicSeeds: Array.isArray(seeds.public) ? seeds.public.filter((n): n is number => typeof n === 'number') : [],
    privateEnv: str(seeds.private_env),
    error: str(x.error),
    backend: str(x.backend),
  };
}

/* ---------- Runs (G08/G11) ---------- */

export type RunState = Schemas['RunStateResponse'];
export type Cell = { done: number; total: number; errors?: number };
export type ProgressMatrix = Record<string, Record<string, Record<string, Cell>>>;

export function progressMatrix(r: RunState | null | undefined): ProgressMatrix {
  const p = r?.progress;
  if (!isObj(p)) return {};
  const out: ProgressMatrix = {};
  for (const [label, modes] of Object.entries(p)) {
    if (!isObj(modes)) continue;
    for (const [mode, suites] of Object.entries(modes)) {
      if (!isObj(suites)) continue;
      for (const [suite, cell] of Object.entries(suites)) {
        if (!isObj(cell)) continue;
        const done = num(cell.done);
        const total = num(cell.total);
        if (done === null || total === null) continue;
        ((out[label] ??= {})[mode] ??= {})[suite] = { done, total, errors: num(cell.errors) ?? 0 };
      }
    }
  }
  return out;
}

export function runField<T = unknown>(r: RunState | null | undefined, k: string): T | undefined {
  return r ? ((r as unknown as Obj)[k] as T | undefined) : undefined;
}

export function runStudy(r: RunState): string {
  return str(runField(r, 'study')) ?? '';
}

/* ---------- Analysis (G14/G15/G16) ---------- */

export interface ScoreCI {
  score: number | null;
  ci: CI | null;
  n: number | null;
}

export interface ModelRow {
  label: string;
  modelId: string | null;
  displayName: string | null;
  tags: Record<string, string>;
  crucible: ScoreCI;
  suites: Record<string, ScoreCI>;
  nTasks: number | null;
  passRate: number | null;
  tokS: number | null;
}

function scoreCI(v: unknown): ScoreCI {
  if (typeof v === 'number') return { score: v, ci: null, n: null };
  if (isObj(v)) return { score: num(v.score), ci: asCI(v.ci), n: num(v.n) };
  return { score: null, ci: null, n: null };
}

export type Analysis = Schemas['AnalysisResponse'];

/**
 * Scope of the analysis payload being displayed: its recorded `requested_scope`. Never the
 * URL's new run selection (a refetch may still be pending or may have failed) and never the
 * run that supplied the data (`run_id`: a pooled analysis of one run has one too).
 */
export type DisplayedScope = { kind: 'pooled' } | { kind: 'run'; runId: string } | { kind: 'unrecorded' };

export function analysisScope(a: Analysis): DisplayedScope {
  const s = (a as Obj).requested_scope;
  if (isObj(s) && s.kind === 'pooled') return { kind: 'pooled' };
  if (isObj(s) && s.kind === 'run' && typeof s.run_id === 'string' && s.run_id) return { kind: 'run', runId: s.run_id };
  return { kind: 'unrecorded' };
}

/** Run id of a run-scoped payload, else undefined. */
export const scopeRunId = (scope: DisplayedScope | null | undefined): string | undefined => (scope?.kind === 'run' ? scope.runId : undefined);

/** Human label of a displayed scope. */
export function scopeLabel(scope: DisplayedScope): string {
  return scope.kind === 'run' ? `run ${scope.runId}` : scope.kind === 'pooled' ? 'all runs pooled' : 'scope not recorded';
}

/** File-name token of a displayed scope. */
export function scopeToken(scope: DisplayedScope): string {
  return scope.kind === 'run' ? scope.runId : scope.kind === 'pooled' ? 'pooled' : 'scope-not-recorded';
}

/** Seed sets the persisted analysis actually covers (`seed_sets`), public first; null when absent. */
export function analysisSeedSets(a: Analysis): string[] | null {
  const raw = (a as Obj).seed_sets;
  if (!Array.isArray(raw)) return null;
  const sets = [...new Set(raw.filter((v): v is string => typeof v === 'string' && v.length > 0))];
  if (!sets.length) return null;
  const rank = (v: string) => (v === 'public' ? 0 : v === 'private' ? 1 : 2);
  return sets.sort((x, y) => rank(x) - rank(y) || x.localeCompare(y));
}

/** Mode key: `on`/`off`. `modes` is typed `boolean[]` in the frozen schema (thinking on = true). */
export function analysisModes(a: Analysis): string[] {
  const m = (a as Obj).modes;
  if (Array.isArray(m)) return m.map((v) => (v === true ? 'on' : v === false ? 'off' : String(v)));
  if (isObj(m)) return Object.keys(m);
  return [];
}

/**
 * Leaderboard rows. Reads the per-model entries the frozen schema allows (`models: object`),
 * and, if the accepted G14 per-mode block is present, the scores for the selected mode.
 */
export function analysisRows(a: Analysis, mode: string | null): ModelRow[] {
  const models = isObj(a.models) ? a.models : {};
  const modesBlock = isObj((a as Obj).modes)
    ? ((a as Obj).modes as Obj)
    : isObj((a as Obj).modes_stats)
      ? ((a as Obj).modes_stats as Obj)
      : null;
  const modeKey = mode && modesBlock && isObj(modesBlock[mode]) ? mode : modesBlock && isObj(modesBlock.all) ? 'all' : null;
  const byMode = modeKey && modesBlock ? (modesBlock[modeKey] as Obj) : null;
  const eff = isObj(a.efficiency) ? a.efficiency : {};
  return Object.entries(models).map(([label, raw]) => {
    const m = isObj(raw) ? raw : {};
    const modeEntry = byMode && isObj(byMode[label]) ? (byMode[label] as Obj) : null;
    const src = modeEntry ?? m;
    let crucible = scoreCI(src.crucible ?? src.crucible_score);
    if (crucible.ci === null) crucible = { ...crucible, ci: asCI(src.crucible_ci ?? src.ci) };
    const suitesRaw = isObj(src.suites) ? src.suites : {};
    const suites = Object.fromEntries(Object.entries(suitesRaw).map(([k, v]) => [k, scoreCI(v)]));
    const modeEff = modeEntry && isObj(modeEntry.efficiency) ? (modeEntry.efficiency as Obj) : null;
    const e = modeEff ?? (isObj(eff[label]) ? (eff[label] as Obj) : {});
    const tags = isObj(m.tags) ? Object.fromEntries(Object.entries(m.tags).map(([k, v]) => [k, String(v)])) : {};
    return {
      label,
      modelId: str(m.model_id),
      displayName: str(m.display_name),
      tags,
      crucible,
      suites,
      nTasks: num(crucible.n) ?? num(m.n_tasks),
      // A mode block's pass rate wins; older pooled `all` blocks omit it, so fall back to the
      // model-level pooled pass rate only for the pooled view, never for a specific mode.
      passRate:
        num(modeEntry?.crucible && isObj(modeEntry.crucible) ? modeEntry.crucible.pass_rate : undefined) ??
        (modeEntry && modeKey !== 'all' ? null : num(m.pass_rate)),
      // A mode-specific efficiency block is authoritative: a null mode speed stays null rather
      // than borrowing the pooled model-level mean_tok_per_s.
      tokS: modeEff
        ? num(e.gen_tok_per_s) ?? num(e.mean_tok_per_s)
        : num(e.gen_tok_per_s) ?? num(e.mean_tok_per_s) ?? num(m.mean_tok_per_s),
    };
  });
}

/** Errors by type per model when provided (`errors: {M1: {timeout: 4}}`), else study totals. */
export function analysisErrors(a: Analysis): { byModel: Record<string, Record<string, number>> | null; totals: Record<string, number> } {
  const e = (a as Obj).errors;
  const totals: Record<string, number> = {};
  if (!isObj(e)) return { byModel: null, totals };
  const vals = Object.values(e);
  if (vals.length && vals.every(isObj)) {
    const byModel: Record<string, Record<string, number>> = {};
    for (const [label, m] of Object.entries(e)) {
      byModel[label] = {};
      for (const [k, v] of Object.entries(m as Obj)) {
        const n = num(v) ?? 0;
        byModel[label][k] = n;
        totals[k] = (totals[k] ?? 0) + n;
      }
    }
    return { byModel, totals };
  }
  for (const [k, v] of Object.entries(e)) totals[k] = num(v) ?? 0;
  return { byModel: null, totals };
}

/**
 * Row identity: the overall (Crucible Score) row or one suite's row. A suite may be named like
 * the overall metric, so code never identifies a row by its metric string. v15+ payloads carry
 * `kind`/`suite`; older payloads (v13/v14 and earlier) list the overall row first and suite
 * rows after it, which is the explicit legacy fallback here.
 */
export type ComparisonRowKind = 'overall' | 'suite' | 'other';

export interface ComparisonRow {
  kind: ComparisonRowKind;
  /** Suite id of a suite row; null for the overall row. */
  suite: string | null;
  /** Stable key within one comparison (React keys, lookups). */
  key: string;
  metric: string;
  diff: number | null;
  ci: CI | null;
  p: number | null;
  pHolm: number | null;
  verdict: string | null;
  reason: string | null;
}

export interface ComparisonView {
  id: string;
  a: string;
  b: string;
  question: string;
  /** What the pairing isolates (study comparison note), when given. */
  isolates: string | null;
  rows: ComparisonRow[];
  verdict: string | null;
  fairness: { withheld: boolean; reason: string | null; engine?: string | null } | null;
  speed: ComparisonRow | null;
}

function toRow(metric: string, v: unknown, identity: { kind: ComparisonRowKind; suite: string | null }): ComparisonRow {
  const r = isObj(v) ? v : {};
  return {
    kind: identity.kind,
    suite: identity.suite,
    key: identity.kind === 'suite' ? `suite:${identity.suite ?? metric}` : identity.kind === 'overall' ? 'overall' : `other:${metric}`,
    metric,
    diff: num(r.diff),
    ci: asCI(r.ci),
    p: num(r.p),
    pHolm: num(r.p_holm),
    verdict: str(r.verdict),
    reason: str(r.reason),
  };
}

/** Identity of one comparison row: its own `kind`/`suite` (v15+), else the legacy order (overall first). */
function rowIdentity(v: unknown, index: number, metric: string): { kind: ComparisonRowKind; suite: string | null } {
  const r = isObj(v) ? v : {};
  if (r.kind === 'overall') return { kind: 'overall', suite: null };
  if (r.kind === 'suite' && typeof r.suite === 'string') return { kind: 'suite', suite: r.suite };
  return index === 0 ? { kind: 'overall', suite: null } : { kind: 'suite', suite: metric };
}

/** The comparison's overall (Crucible Score) row, by identity. */
export function overallRow<T extends { rows: ComparisonRow[] }>(c: T): ComparisonRow | undefined {
  return c.rows.find((r) => r.kind === 'overall');
}

/** Comparisons: frozen schema says array of objects; G14 proposes keyed `{C1: {...}}`; stats.py emits `comparison_summaries`. */
export function analysisComparisons(a: Analysis, mode: string | null = null): ComparisonView[] {
  const summaries = isObj((a as Obj).comparison_summaries) ? ((a as Obj).comparison_summaries as Obj) : null;
  const summaryKey = mode && summaries && Array.isArray(summaries[mode]) ? mode : summaries && Array.isArray(summaries.all) ? 'all' : null;
  const raw = summaryKey && summaries ? summaries[summaryKey] : (a as Obj).comparisons;
  const entries: [string, Obj][] = Array.isArray(raw)
    ? raw.filter(isObj).map((c) => [String(c.id ?? ''), c])
    : isObj(raw)
      ? Object.entries(raw).filter((e): e is [string, Obj] => isObj(e[1]))
      : [];
  return entries.map(([id, c]) => {
    const rows: ComparisonRow[] = isObj(c.rows)
      ? Object.entries(c.rows).map(([k, v], i) => toRow(k, v, rowIdentity(v, i, k)))
      : Array.isArray(c.rows)
        ? c.rows.filter(isObj).map((r, i) => toRow(String(r.metric ?? ''), r, rowIdentity(r, i, String(r.metric ?? ''))))
        : 'diff' in c
          ? [toRow(str(c.suite) ?? 'crucible_score', c, str(c.suite) !== null ? { kind: 'suite', suite: str(c.suite) } : { kind: 'overall', suite: null })]
          : [];
    const f = isObj(c.fairness) ? c.fairness : null;
    return {
      id,
      a: String(c.a ?? ''),
      b: String(c.b ?? ''),
      question: String(c.question ?? ''),
      isolates: str(c.isolates),
      rows,
      verdict: str(c.verdict),
      fairness: f ? { withheld: f.withheld === true || f.speed_withheld === true || f.comparable === false, reason: str(f.reason), engine: str(f.engine) } : null,
      speed: isObj(c.speed) ? toRow('speed', c.speed, { kind: 'other', suite: null }) : null,
    };
  });
}

export interface HypothesisView {
  id: string;
  text: string;
  hasCheck: boolean;
  verdict: string | null;
  values: Obj | null;
  evidence: { label: string; ref: string }[];
  /** One-line numbers behind the hypothesis, when the analysis provides them. */
  summary: string | null;
}

export function analysisHypotheses(a: Analysis): HypothesisView[] {
  const raw = (a as Obj).hypotheses;
  const entries: [string, Obj][] = Array.isArray(raw)
    ? raw.filter(isObj).map((h) => [String(h.id ?? ''), h])
    : isObj(raw)
      ? Object.entries(raw).filter((e): e is [string, Obj] => isObj(e[1]))
      : [];
  return entries.map(([id, h]) => {
    const verdict = str(h.verdict);
    const hasCheck = typeof h.has_check === 'boolean' ? h.has_check : verdict !== null && verdict !== 'text_only';
    const ev = Array.isArray(h.evidence)
      ? h.evidence.filter(isObj).map((e) => ({ label: String(e.label ?? e.ref ?? ''), ref: String(e.ref ?? '') }))
      : isObj(h.evidence)
        ? Object.entries(h.evidence).map(([k, v]) => ({ label: k, ref: String(v) }))
        : [];
    return { id, text: String(h.text ?? ''), hasCheck, verdict, values: isObj(h.values) ? h.values : null, evidence: ev, summary: str(h.summary) };
  });
}

export interface ChartView {
  id: string;
  title: string | null;
  subtitle: string | null;
  footnote: string | null;
  kinds: string[];
  available: boolean;
  reason: string | null;
}

/** Charts: frozen schema `string[]` (ids); G16 proposes objects. Both read. */
export function analysisCharts(a: Analysis): ChartView[] {
  const raw = (a as Obj).charts;
  if (!Array.isArray(raw)) return [];
  return raw.map((c) => {
    if (typeof c === 'string') return { id: c, title: null, subtitle: null, footnote: null, kinds: ['png', 'svg'], available: true, reason: null };
    const o = isObj(c) ? c : {};
    return {
      id: String(o.id ?? ''),
      title: str(o.title),
      subtitle: str(o.subtitle),
      footnote: str(o.footnote),
      kinds: Array.isArray(o.kinds) ? o.kinds.map(String) : ['png', 'svg'],
      available: o.available !== false,
      reason: str(o.reason) ?? str(o.unavailable_reason),
    };
  });
}

export interface EfficiencyRow {
  label: string;
  genTokS: number | null;
  ttftS: number | null;
  peakVramGb: number | null;
  offloadLayers: number | null;
  tokensPerCorrect: number | null;
  runs: number | null;
  engineLabel: string | null;
  fitsVram: boolean | null;
  withheld: string | null;
}

/** Thinking scope `analysisEfficiency` actually reads: the mode when it has per-mode stats, else `all` (pooled). */
export function efficiencyScope(a: Analysis, mode: string | null = null): string {
  const modesStats = isObj((a as Obj).modes_stats) ? ((a as Obj).modes_stats as Obj) : null;
  return mode && modesStats && isObj(modesStats[mode]) ? mode : 'all';
}

/** File name of the efficiency CSV: study, the displayed analysis scope and the thinking scope of its numbers. */
export function efficiencyCsvName(study: string, scope: DisplayedScope, thinking: string): string {
  return `${study}-${scopeToken(scope)}-thinking-${thinking}-efficiency.csv`;
}

export function analysisEfficiency(a: Analysis, mode: string | null = null): EfficiencyRow[] {
  const modesStats = isObj((a as Obj).modes_stats) ? ((a as Obj).modes_stats as Obj) : null;
  const byMode = mode && modesStats && isObj(modesStats[mode]) ? (modesStats[mode] as Obj) : null;
  const e = byMode
    ? Object.fromEntries(
        Object.entries(byMode)
          .filter(([, mv]) => isObj(mv) && isObj((mv as Obj).efficiency))
          .map(([lbl, mv]) => [lbl, (mv as Obj).efficiency]),
      )
    : isObj(a.efficiency)
      ? a.efficiency
      : {};
  return Object.entries(e)
    .filter(([, v]) => isObj(v))
    .map(([label, v]) => {
      const r = v as Obj;
      return {
        label,
        genTokS: num(r.gen_tok_per_s) ?? num(r.mean_tok_per_s),
        ttftS: num(r.ttft_s) ?? num(r.mean_ttft_s),
        peakVramGb: num(r.peak_vram_gb),
        offloadLayers: num(r.offload_layers),
        tokensPerCorrect: num(r.tokens_per_correct),
        runs: num(r.runs),
        engineLabel: str(r.engine_label),
        fitsVram: typeof r.fits_vram === 'boolean' ? r.fits_vram : null,
        withheld: str(r.withheld_reason) ?? (r.speed_withheld === true ? 'engine drift' : null),
      };
    });
}

/** Whether the analysis is the WP1 stub (no CIs/paired statistics available yet). */
export function isStub(a: Analysis): boolean {
  return a.stub === true;
}

/* ---------- Outputs (G19) ---------- */

export type OutputDoc = Schemas['OutputDocResponse'];

export interface TraceTurn {
  role: string;
  content: string;
  toolCalls: { name: string; args: string }[];
  toolName: string | null;
}

export function traceTurns(o: OutputDoc): TraceTurn[] {
  return (o.messages ?? []).map((m) => {
    const x = m as Obj;
    const calls = Array.isArray(x.tool_calls)
      ? x.tool_calls.filter(isObj).map((c) => {
          const fn = isObj(c.function) ? c.function : c;
          const args = fn.arguments;
          return { name: String(fn.name ?? ''), args: typeof args === 'string' ? args : JSON.stringify(args ?? {}) };
        })
      : [];
    const content = typeof x.content === 'string' ? x.content : x.content === null || x.content === undefined ? '' : JSON.stringify(x.content);
    return { role: String(x.role ?? ''), content, toolCalls: calls, toolName: str(x.name) };
  });
}

export interface NeedleView {
  id: string;
  kind: string | null;
  depth: number | null;
  offset: number | null;
  expected: string;
  answer: string;
  match: boolean | null;
}

export function needles(o: OutputDoc): NeedleView[] {
  const d = isObj(o.detail) ? o.detail : {};
  const list = Array.isArray(d.needles) ? d.needles : [];
  return list.filter(isObj).map((n, i) => ({
    id: String(n.id ?? `N${i + 1}`),
    depth: num(n.depth),
    offset: num(n.token_offset) ?? num(n.offset),
    expected: String(n.expected ?? ''),
    answer: String(n.answer ?? ''),
    // match is a boolean, or the grader's match kind (exact, numeric, mismatch …).
    kind: typeof n.match === 'string' ? n.match : null,
    match: typeof n.match === 'boolean' ? n.match : typeof n.match === 'string' ? n.match !== 'mismatch' && n.match !== 'miss' : null,
  }));
}

export interface OverflowView {
  promptTokens: number | null;
  maxTokens: number | null;
  loadedCtx: number | null;
}

export function overflow(o: OutputDoc | null, rec: Schemas['Result'] | null): OverflowView | null {
  const d = o && isObj(o.detail) ? o.detail : {};
  const ov = isObj(d.overflow) ? d.overflow : d;
  const prompt = num(ov.prompt_tokens) ?? rec?.prompt_tokens ?? null;
  const maxTokens = num(ov.max_tokens) ?? num((rec?.sampling as Obj | undefined)?.max_tokens) ?? null;
  const loaded = num(ov.loaded_ctx) ?? num((rec?.env as Obj | undefined)?.loaded_ctx) ?? null;
  if (prompt === null && maxTokens === null && loaded === null) return null;
  return { promptTokens: prompt, maxTokens, loadedCtx: loaded };
}
