import { test as base, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

export const ROUTES = [
  '/', '/models', '/models/new', '/hosts', '/studies', '/runs', '/runs/new',
  '/results', '/comparisons', '/charts', '/inspect', '/efficiency', '/reports',
] as const;

// Fixture payloads intentionally mirror the broad additionalProperties API schemas.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Obj = Record<string, any>;
const root = join(process.cwd(), '..');
const sample = JSON.parse(readFileSync(join(root, 'design', 'sample-data.json'), 'utf8')) as Obj;
const frames = JSON.parse(readFileSync(join(root, 'design', 'console-fixtures.json'), 'utf8')) as Obj;
// Frame-drawn values (design/console-fixtures.json analysis_overrides) win over the generated sample.
function merge(base: Obj, over: Obj | undefined): Obj {
  if (!over) return base;
  for (const [k, v] of Object.entries(over)) {
    if (k.startsWith('_')) continue;
    base[k] = v && typeof v === 'object' && !Array.isArray(v) && base[k] && typeof base[k] === 'object' ? merge(base[k], v) : v;
  }
  return base;
}
merge(sample, frames.analysis_overrides?.[sample.study]);
const sampleFive = JSON.parse(readFileSync(join(root, 'design', 'sample-data-study2.json'), 'utf8')) as Obj;
merge(sampleFive, frames.analysis_overrides?.[sampleFive.study]);
export const FIVE_STUDY = String(sampleFive.study);
export const SAMPLE_STUDY = String(sample.study);
export const SAMPLE_RUN = String(sample.run_id);
export const LIVE_RUN = String(frames.runs?.find((run: Obj) => run.status === 'running')?.run_id ?? SAMPLE_RUN);
export const UI_INPUTS = (frames.ui_inputs ?? {}) as Record<string, Record<string, string> | { fill?: string; select?: string; click?: string; press?: string; focus?: string; value?: string }[]>;
// Output-inspector frames: route (with record filters) per frame key, from console-fixtures.json.
export const INSPECT_ROUTES = Object.fromEntries(Object.entries((frames.inspector ?? {}) as Obj).map(([k, v]) => [k, String((v as Obj).route)])) as Record<string, string>;
export const SAMPLE_MODEL = String(frames.model_detail.model.id);
const json = (body: unknown, status = 200) => ({ status, contentType: 'application/json', body: JSON.stringify(body) });

// The fixture/study query of the URL a page was opened with stays in force for that document,
// even after the app rewrites the hash (e.g. /results -> /results/<study>).
const sticky = new WeakMap<object, { state: string | null; five: boolean }>();

function frameContext(page: { url: () => string }): { state: string | null; study: string; five: boolean } {
  const url = new URL(page.url());
  const hash = url.hash.replace(/^#\/?/, '');
  const [path, query = ''] = hash.split('?');
  const parts = path.split('/').filter(Boolean);
  const params = new URLSearchParams(query || url.search.slice(1));
  const state = params.get('fixture') ?? (url.href.includes('fixture=st02') ? 'st02' : null);
  const five = parts[1] === sampleFive.study || params.get('study') === sampleFive.study;
  const prev = sticky.get(page) ?? { state: null, five: false };
  const cur = { state: state ?? prev.state, five: five || prev.five };
  sticky.set(page, cur);
  return { state: cur.state, study: parts[1] || sample.study, five: cur.five };
}

function modelItems(data: Obj): Obj[] {
  const models = data.modes?.on ?? data.models ?? {};
  return Object.keys(models).map((label) => ({
    id: label,
    display_name: label,
    license: 'Apache-2.0',
    tags: { family: label, quant: 'sample' },
    artifact: { format: 'gguf', hf_repo: '<VERIFY>', hf_file: 'sample.gguf', sha256: null },
    serving: { backend: 'sample', ctx_len: 8192, endpoint: 'http://127.0.0.1:8094' },
    reasoning: { supports_thinking: true, toggle: 'chat_template_kwargs', output: 'reasoning_content', on: {}, off: {} },
    sampling: { default: { temperature: 0.6, top_p: 0.95, top_k: 20, min_p: 0, max_tokens: null } },
    used_in: [data.study],
    last_check: { passed: true, checked_at: '2026-12-10T14:00:00Z', checks: [] },
    reachable: true,
  }));
}

// The analysis API records the scope it was requested for: a run when the request names one,
// else all runs pooled (whatever run supplied the data).
function scoped(payload: Obj, runId: string | null): Obj {
  return { ...payload, requested_scope: runId ? { kind: 'run', run_id: runId } : { kind: 'pooled' } };
}

function analysis(data: Obj): Obj {
  if (data.models) {
    // Single-mode study (thinking off): rows carry the registry tags and per-suite task counts.
    const byId = Object.fromEntries((frames.models ?? []).map((model: Obj) => [model.id, model]));
    const rows = Object.fromEntries(Object.entries(data.models).map(([label, value]) => {
      const v = value as Obj;
      return [label, {
        model_id: v.model_id, display_name: label, tags: byId[v.model_id]?.tags ?? { family: v.family, arch: v.arch, quant: v.quant },
        crucible: { score: v.crucible, ci: v.ci },
        suites: Object.fromEntries(Object.entries(v.suites ?? {}).map(([k, score]) => [k, { score, n: data.tasks_per_suite?.[k] ?? null }])),
      }];
    }));
    return { models: rows, modes: { off: rows }, comparisons: [], hypotheses: [], charts: ['score_by_model', 'suite_scores'], errors: {}, efficiency: {}, run_id: data.run_id };
  }
  const modelsById = Object.fromEntries((frames.models ?? []).map((model: Obj) => [model.id, model]));
  const labelsByName = Object.fromEntries(Object.entries((frames.studies ?? []).find((item: Obj) => item.name === data.study)?.models ?? {}));
  const modes = Object.fromEntries(Object.entries(data.modes ?? {}).map(([mode, values]) => {
    const rows = Object.fromEntries(Object.entries(values as Obj).map(([label, value]) => {
      const model = modelsById[(value as Obj).model_id] ?? modelsById[labelsByName[label] as string] ?? {};
      return [label, {
        model_id: (value as Obj).model_id,
        display_name: model.display_name ?? label,
        tags: model.tags ?? {},
        crucible: (value as Obj).crucible, suites: (value as Obj).suites,
      }];
    }));
    return [mode, rows];
  }));
  return { models: Object.fromEntries(Object.entries(data.modes?.on ?? {}).map(([label, value]) => {
    const model = modelsById[(value as Obj).model_id] ?? modelsById[labelsByName[label] as string] ?? {};
    return [label, { model_id: (value as Obj).model_id ?? labelsByName[label], display_name: model.display_name ?? label, tags: model.tags ?? {} }];
  })), modes, comparisons: data.comparisons ?? [], hypotheses: data.hypotheses ?? [], charts: ['score_by_model', 'suite_scores', 'speed_vs_quality', 'paired_differences', 'thinking_effect', 'peak_vram'], errors: data.errors_on ?? {}, efficiency: Object.fromEntries(Object.entries(data.efficiency_on ?? {}).map(([label, e]) => [label, { ...(e as Obj), runs: data.s6_runs, ...frames.efficiency_extra }])), run_id: data.run_id };
}

function study(data: Obj): Obj {
  const labels = Object.keys(data.modes?.on ?? data.models ?? {});
  return { name: data.study, title: data.study, models: Object.fromEntries(labels.map((label) => [label, label])), suites: ['s1_coding', 's2_tools', 's3_longctx', 's4_reasoning', 's5_ifeval', 's7_honesty', ...(data.efficiency_on ? ['s6_efficiency'] : [])], thinking_modes: data.modes ? ['on', 'off'] : ['off'], seeds: { public: [1, 2, 3] }, comparisons: Object.keys(data.comparisons ?? {}), hypotheses: Object.keys(data.hypotheses ?? {}).map((id) => ({ id, text: id, check: {} })), valid: true };
}

function run(data: Obj, status = 'done'): Obj {
  const s = study(data);
  const labels = Object.keys(s.models);
  const progress = Object.fromEntries(labels.map((label) => [label, Object.fromEntries((s.thinking_modes as string[]).map((mode: string) => [mode, Object.fromEntries((s.suites as string[]).map((suite: string) => [suite, { done: 1, total: 1, errors: 0 }]))]))]));
  return { run_id: data.run_id ?? 'sample-run', study: data.study, seed_set: 'public', status, sub_state: status === 'paused' ? 'waiting_operator' : null, prompt: status === 'paused' ? { prompt_id: 'operator-1', server_model_key: 'expected', host: 'sample-host', ctx_len: 8192 } : null, tasks_done: 12, tasks_total: 12, elapsed_s: 84, eta_s: 0, progress, errors: {}, skipped_modes: [] };
}

function results(data: Obj, masked = false): Obj {
  const label = Object.keys(data.modes?.on ?? data.models ?? {})[0] ?? 'model';
  return { items: [{ output_ref: 'sample-ref', task_id: 'sample-task', model_label: label, suite: 's1_coding', thinking: true, seed_set: masked ? 'private' : 'public', seed: masked ? '#masked' : 1, passed: true, prompt_tokens: 12, completion_tokens: 8, reasoning_tokens: 2, tok_per_s: 20, latency_s: 1 }], total: 1, next_cursor: null };
}

export const test = base.extend({
  page: async ({ page }, use) => {
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame() && frame.url() === 'about:blank') sticky.delete(page);
    });
    page.on('pageerror', (error) => console.error(`browser error: ${error.message}\n${error.stack ?? ''}`));
    page.on('console', (message) => {
      if (message.type() === 'error') console.error(`browser console: ${message.text()} (${message.location().url})`);
    });
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url());
      const path = url.pathname;
      if (!path.startsWith('/api/')) return route.continue();
      const ctx = frameContext(page);
      const data = ctx.five ? sampleFive : sample;
      if (ctx.state === 'st06') return route.fulfill(json({ detail: 'service offline' }, 503));
      // ST03: only the analysis request is slow, so the loading skeleton is what is on screen.
      if (ctx.state === 'st03' && path.includes('/analysis/')) await new Promise((resolve) => setTimeout(resolve, 10_000));
      if (path.endsWith('/health')) return route.fulfill(json(frames.health));
      if (path.endsWith('/models') && route.request().method() === 'POST' && ctx.state === 'st13') return route.fulfill(json(frames.model_validation_st13));
      if (path.endsWith('/models')) return route.fulfill(json({ items: ctx.state === 'st01' || ctx.state === 'st02' ? [] : frames.models }));
      if (path.includes('/models/')) {
        const id = decodeURIComponent(path.split('/models/')[1]?.split('/')[0] ?? '');
        if (id === frames.model_detail.model.id) return route.fulfill(json(frames.model_detail));
        const item = modelItems(data)[0] ?? {};
        return route.fulfill(json({ model: item, yaml: '', last_check: item.last_check, used_in: item.used_in ?? [] }));
      }
      if (path.endsWith('/studies')) return route.fulfill(json({ items: ctx.state === 'st02' ? frames.studies.slice(0, 1) : frames.studies }));
       if (path.includes('/studies/')) {
         const name = decodeURIComponent(path.split('/studies/')[1]?.split('/')[0] ?? '');
         const configured = (frames.studies ?? []).find((item: Obj) => item.name === name);
         const validation = ctx.state === 'st14' ? frames.study_validation_st14 : frames.study_validation;
         if (path.endsWith('/validate')) return route.fulfill(json(validation));
         const spec = configured && ctx.state === 'st14'
           ? { ...configured, comparisons: configured.comparisons.map((c: Obj) => (c.id === 'C2' ? { ...c, b: 'M4' } : c)), seeds: { ...configured.seeds, public: [1] } }
           : configured;
         return route.fulfill(json({ study: spec ?? study(data), validation: configured ? { ...frames.study_validation, ...(ctx.state === 'st14' ? { valid: true, errors: [], warnings: [] } : {}) } : undefined, suite_catalog: frames.suite_catalog }));
       }
      if (path.endsWith('/runs')) return route.fulfill(json({ items: ctx.state === 'st02' ? [] : frames.runs }));
       if (path.includes('/runs/preflight')) return route.fulfill(json(ctx.state === 'st07' ? frames.preflight_st07 : frames.preflight));
       if (path.includes('/runs/')) {
         const name = decodeURIComponent(path.split('/runs/')[1]?.split('/')[0] ?? '');
         const configured = (frames.runs ?? []).find((item: Obj) => item.run_id === name);
         if (configured?.status === 'running') {
           const suites = ['s1', 's2', 's3', 's4', 's5', 's6', 's7'];
           const totals = [120, 360, 288, 450, 360, 90, 240];
           const complete = (done: number[]) => Object.fromEntries(suites.map((suite, i) => [suite, { done: done[i], total: totals[i], errors: 0 }]));
           if (path.endsWith('/events')) {
             const last = Number(route.request().headers()['last-event-id'] ?? 0);
             const evs = ctx.state ? [] : (frames.run_events ?? []).map((ev: Obj, i: number) => ({ ...ev, id: i + 1 })).filter((ev: Obj) => ev.id > last);
             const body = evs.map((ev: Obj) => `id: ${ev.id}\nevent: ${ev.event}\ndata: ${JSON.stringify({ ...ev.data, ts: ev.ts })}\n\n`).join('');
             return route.fulfill({ status: 200, contentType: 'text/event-stream', body });
           }
           const stateRun = ctx.state ? frames.run_states?.[ctx.state] : undefined;
           if (stateRun) {
             // State frames show the run summary only: no live matrix, task or speed in the snapshot.
             const { current_task: _ct, live_tok_s: _lt, live_model: _lm, prompt: _p, ...extra } = frames.run_live_extra;
             return route.fulfill(json({ ...configured, ...extra, elapsed_s: 25920, eta_s: null, tasks_done: 6346, tasks_total: 11448, sub_state: null, prompt: null, ...stateRun }));
           }
           const needsPrompt = ctx.state === 'st10';
           return route.fulfill(json({ ...configured, elapsed_s: 25920, eta_s: 20820, errors: { parse_error: 21, timeout: 18, context_overflow: 14, tool_loop_limit: 11, api_error: 2 }, progress: {
             M1: { on: complete(totals), off: complete(totals) },
             M2: { on: complete(totals), off: complete([120, 360, 142, 0, 0, 0, 0]) },
             M3: { on: complete([0, 0, 0, 0, 0, 0, 0]), off: complete([0, 0, 0, 0, 0, 0, 0]) },
           }, ...frames.run_live_extra, status: ctx.state === 'st11' ? 'interrupted' : 'running', tasks_done: 6346, tasks_total: 11448, sub_state: needsPrompt ? 'waiting_operator' : null, prompt: needsPrompt ? frames.run_live_extra.prompt : null }));
         }
         return route.fulfill(json(configured ?? run(data, ctx.state === 'st11' ? 'interrupted' : ctx.state === 'st10' ? 'paused' : ctx.state === 'st15' ? 'running' : 'done')));
       }
      if (path.endsWith('/env')) return route.fulfill(json(ctx.state === 'st05' ? frames.env_st05 : ctx.state === 'st02' ? frames.env_st02 : frames.env));
      if (path.includes('/analysis/')) return route.fulfill(json(ctx.state === 'st04' ? { detail: 'analysis unavailable' } : scoped(analysis(data), url.searchParams.get('run_id')), ctx.state === 'st04' ? 500 : 200));
      const insp = ctx.state ? frames.inspector?.[ctx.state] : undefined;
      if (insp && path.endsWith('/results')) return route.fulfill(json(insp.results));
      if (insp && path.includes('/outputs/')) return route.fulfill(json(insp.outputs[decodeURIComponent(path.split('/outputs/')[1])] ?? { ref: 'missing', messages: [], detail: {} }));
      if (path.endsWith('/results') && ctx.state === 'st09' && frames.results_st09) return route.fulfill(json(frames.results_st09));
      if (path.endsWith('/results')) return route.fulfill(json(results(data, ctx.state === 'st09')));
      if (path.includes('/outputs/')) return route.fulfill(json(ctx.state === 'st08' ? { ref: 'sample', messages: [], detail: { overflow: { prompt_tokens: 8192, max_tokens: 2048, loaded_ctx: 8192 } } } : { ref: 'sample', content_masked: ctx.state === 'st09', messages: [], detail: {} }));
      if (path.includes('/reports/templates')) return route.fulfill(json({ items: frames.report_templates ?? [{ id: 'sample', name: 'Sample', filename: 'sample.md' }] }));
      if (path.includes('/reports/') && route.request().method() === 'POST' && frames.report_s19) return route.fulfill(json(frames.report_s19));
      return route.fulfill(json({ items: [], valid: true, errors: [], warnings: [] }));
    });
    // Playwright fixture callbacks are not React components; this is a test fixture API.
    // eslint-disable-next-line react-hooks/rules-of-hooks
    await use(page);
  },
});

export { expect };
