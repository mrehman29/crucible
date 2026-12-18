import { describe, expect, it } from 'vitest';
import { analysisCharts, analysisComparisons, analysisEfficiency, acceptProbe, efficiencyCsvName, efficiencyScope, mergeProbedEnv, analysisErrors, analysisHypotheses, analysisModes, analysisRows, isStub, progressMatrix, toHost, toStudy, type Analysis } from '../../src/api/adapters';
import { ApiError, describeBody, isValidationResult } from '../../src/api/client';
import { rowVerdict, unpairedMeanNote, UNPAIRED_MEAN_TITLE } from '../../src/features/comparisons/Comparisons';
import { exportBlocked } from '../../src/features/reports/Reports';
import { checkStatus } from '../../src/features/models/ModelsList';

/** The WP1 stub analysis payload shape (generic labels only). */
const stub = {
  study: 'demo',
  stub: true,
  models: {
    A: { model_id: '_mock-a', n_tasks: 4, crucible_score: 75, pass_rate: 0.75, mean_tok_per_s: 40.2, mean_ttft_s: 0.12 },
    B: { model_id: '_mock-b', n_tasks: 4, crucible_score: 50, pass_rate: 0.5, mean_tok_per_s: 38.1, mean_ttft_s: 0.2 },
  },
  comparisons: [{ id: 'C1', a: 'A', b: 'B', question: 'q', diff: 25, verdict: 'stub_summary' }],
  hypotheses: [{ id: 'H1', text: 'A beats B', verdict: 'text_only' }],
  modes: [true, false],
  charts: ['score_by_model'],
  efficiency: { A: { mean_tok_per_s: 40.2, mean_ttft_s: 0.12 }, B: { mean_tok_per_s: 38.1, mean_ttft_s: 0.2 } },
} as unknown as Analysis;

describe('analysis adapters on the WP1 stub', () => {
  it('reads modes, rows, CIs absent', () => {
    expect(isStub(stub)).toBe(true);
    expect(analysisModes(stub)).toEqual(['on', 'off']);
    const rows = analysisRows(stub, 'on');
    expect(rows.map((r) => [r.label, r.crucible.score, r.crucible.ci, r.tokS])).toEqual([
      ['A', 75, null, 40.2],
      ['B', 50, null, 38.1],
    ]);
  });
  it('a stub comparison gets no significance verdict', () => {
    const [c] = analysisComparisons(stub);
    expect(c.rows).toHaveLength(1);
    expect(rowVerdict(c.rows[0], c.a, c.b)).toEqual({ status: 'unknown', text: 'no CI / p in payload' });
  });
  it('text-only hypotheses never get a computed verdict', () => {
    const [h] = analysisHypotheses(stub);
    expect(h.hasCheck).toBe(false);
  });
  it('charts as ids, efficiency means', () => {
    expect(analysisCharts(stub).map((c) => [c.id, c.available])).toEqual([['score_by_model', true]]);
    expect(analysisEfficiency(stub).map((r) => [r.label, r.genTokS, r.ttftS, r.peakVramGb])).toEqual([
      ['A', 40.2, 0.12, null],
      ['B', 38.1, 0.2, null],
    ]);
    expect(analysisErrors(stub)).toEqual({ byModel: null, totals: {} });
  });
});

describe('analysis adapters on a full (G14-style) payload', () => {
  const full = {
    models: { A: { model_id: 'a' }, B: { model_id: 'b' } },
    modes: { on: { A: { crucible: { score: 70, ci: [68, 72], pass_rate: 0.6 }, suites: { s1: { score: 60, ci: [55, 65], n: 40 } } }, B: { crucible: { score: 69.8, ci: { lo: 67, hi: 72 }, pass_rate: 0.55 } } } },
    comparisons: { C1: { a: 'A', b: 'B', rows: { crucible_score: { diff: 0.2, ci: [-2.1, 2.5], p: 0.8, p_holm: 0.9 }, s1: { diff: 5, ci: [1, 9], p: 0.01, p_holm: 0.02 } } } },
    errors: { A: { timeout: 2 }, B: { timeout: 1, parse_error: 3 } },
  } as unknown as Analysis;
  it('reads per-mode scores and CI objects', () => {
    const rows = analysisRows(full, 'on');
    expect(rows[0].crucible).toMatchObject({ score: 70, ci: [68, 72] });
    expect(rows[0].suites.s1).toMatchObject({ score: 60, ci: [55, 65], n: 40 });
    expect(rows[1].crucible.ci).toEqual([67, 72]);
    expect(rows[0].passRate).toBe(0.6);
  });
  it('verdict rules: overlapping CI → n.s.; CI excludes 0 and Holm p < 0.05 → better', () => {
    const [c] = analysisComparisons(full);
    const v = Object.fromEntries(c.rows.map((r) => [r.metric, rowVerdict(r, c.a, c.b).text]));
    expect(v).toEqual({ crucible_score: 'no significant difference', s1: 'A better' });
  });
  it('labels overall score rows with a null p as CI-only', () => {
    const [c] = analysisComparisons({
      ...full,
      comparison_summaries: { all: [{ id: 'C1', a: 'A', b: 'B', rows: [
        { metric: 'crucible_score', diff: 1, ci: [0.1, 2], p: null, p_holm: null },
      ] }] },
    } as unknown as Analysis);
    expect(rowVerdict(c.rows[0], c.a, c.b)).toEqual({ status: 'pass', text: 'A higher (CI only)' });
  });
  it('errors per model with totals', () => {
    expect(analysisErrors(full).totals).toEqual({ timeout: 3, parse_error: 3 });
  });
});

describe('host status mapping', () => {
  it('maps status values and keeps untyped extras', () => {
    const h = toHost({ name: 'h1', endpoint: 'http://127.0.0.1:8094/v1', backend: 'openai_compat', remote: false, status: 'down', latency_ms: null, models: [], engine_history: ['v1', 'v2'], http_status: 503, error: 'refused' } as never);
    expect(h.state).toBe('down');
    expect(h.httpStatus).toBe(503);
    expect(h.error).toBe('refused');
    expect(h.engineHistory).toHaveLength(2);
    expect(toHost({ name: 'x', endpoint: '', backend: '', remote: false, status: 'weird' } as never).state).toBe('unknown');
  });
});

describe('studies & runs', () => {
  it('toStudy tolerates broken study files', () => {
    const s = toStudy({ name: 'broken', title: 'Broken', error: 'yaml error' });
    expect(s.name).toBe('broken');
    expect(s.error).toBe('yaml error');
  });
  it('progressMatrix reads the nested matrix', () => {
    expect(progressMatrix({ progress: { A: { on: { s1: { done: 1, total: 2 } } } } } as never)).toEqual({ A: { on: { s1: { done: 1, total: 2, errors: 0 } } } });
    expect(progressMatrix(null)).toEqual({});
  });
  it('model check status', () => {
    expect(checkStatus({ id: 'x', last_check: null } as never)).toBe('never');
  });
});

describe('API errors', () => {
  it('recognizes the shared validation body and builds messages', () => {
    const body = { valid: false, errors: [{ path: 'models/x.yaml:id', code: 'invalid_id', message: 'bad' }], warnings: [] };
    expect(isValidationResult(body)).toBe(true);
    const e = new ApiError(422, body);
    expect(e.validation?.errors?.[0]?.code).toBe('invalid_id');
    expect(e.errorId).toMatch(/^ERR-422-/);
    expect(new ApiError(0, null).isNetwork).toBe(true);
    expect(describeBody(409, { detail: 'run is not waiting' })).toContain('run is not waiting');
  });
});

describe('report export gating', () => {
  const row = (status: string) => ({ claim: 'c', source: 's', value: 1, status }) as never;
  it('blocks on mismatch always, on wording until acknowledged', () => {
    expect(exportBlocked([row('match')], false)).toBeNull();
    expect(exportBlocked([row('mismatch')], true)).toMatch(/mismatch/);
    expect(exportBlocked([row('wording')], false)).toMatch(/wording/);
    expect(exportBlocked([row('wording')], true)).toBeNull();
  });
});

describe('analysis adapters on stats.py modes_stats and comparison_summaries', () => {
  const real = {
    models: { A: { model_id: 'a' }, B: { model_id: 'b' } },
    modes: [false, true],
    modes_stats: {
      on: {
        A: { crucible: { score: 92, ci: [90, 94], n: 50 }, suites: { s1: { score: 95, ci: [91, 99], n: 50 } }, efficiency: { gen_tok_per_s: 70, runs: 8 } },
        B: { crucible: { score: 91, ci: [89, 93], n: 50 }, suites: { s1: { score: 94, ci: [90, 98], n: 50 } }, efficiency: { gen_tok_per_s: 30, runs: 8 } },
      },
      off: {
        A: { crucible: { score: 85, ci: [83, 87], n: 50 }, suites: { s1: { score: 80, ci: [75, 85], n: 50 } }, efficiency: { gen_tok_per_s: 74, runs: 8 } },
        B: { crucible: { score: 90, ci: [88, 92], n: 50 }, suites: { s1: { score: 90, ci: [86, 94], n: 50 } }, efficiency: { gen_tok_per_s: 28, runs: 8 } },
      },
    },
    comparison_summaries: {
      on: [{ id: 'C1', a: 'A', b: 'B', question: 'q', rows: [{ metric: 'crucible_score', diff: 1, ci: [-1, 3], p: 0.4, p_holm: 0.4 }] }],
      off: [{ id: 'C1', a: 'A', b: 'B', question: 'q', rows: [{ metric: 'crucible_score', diff: -5, ci: [-7, -3], p: 0.001, p_holm: 0.005 }] }],
    },
  } as unknown as Analysis;
  it('switches rows, efficiency, and grouped comparisons by thinking mode', () => {
    expect(analysisRows(real, 'on')[0].crucible).toMatchObject({ score: 92, ci: [90, 94], n: 50 });
    expect(analysisRows(real, 'off')[0].crucible).toMatchObject({ score: 85, ci: [83, 87], n: 50 });
    expect(analysisEfficiency(real, 'off')[0]).toMatchObject({ label: 'A', genTokS: 74, runs: 8 });
    expect(rowVerdict(analysisComparisons(real, 'on')[0].rows[0], 'A', 'B').text).toBe('no significant difference');
    expect(rowVerdict(analysisComparisons(real, 'off')[0].rows[0], 'A', 'B').text).toBe('B better');
  });
  it('keeps an absent mode-specific speed null instead of falling back to the pooled mean', () => {
    const payload = {
      models: { A: { model_id: 'a', mean_tok_per_s: 55 }, B: { model_id: 'b', mean_tok_per_s: 25 } },
      modes_stats: {
        off: {
          A: { crucible: { score: 85, ci: [83, 87], n: 50 }, efficiency: { gen_tok_per_s: null, runs: null } },
          B: { crucible: { score: 90, ci: [88, 92], n: 50 }, efficiency: { gen_tok_per_s: 28, runs: 8 } },
        },
      },
    } as unknown as Analysis;
    const off = analysisRows(payload, 'off');
    expect(off.find((r) => r.label === 'A')?.tokS).toBeNull();
    expect(off.find((r) => r.label === 'B')?.tokS).toBe(28);
    // Without a mode-specific efficiency block the pooled fallback still applies.
    expect(analysisRows(payload, null).find((r) => r.label === 'A')?.tokS).toBe(55);
  });
  it('reads the pooled pass rate from modes_stats.all, falling back to the model block only there', () => {
    const payload = {
      models: { A: { model_id: 'a', pass_rate: 0.5 }, B: { model_id: 'b', pass_rate: 0.25 } },
      modes_stats: {
        all: {
          A: { crucible: { score: 90, ci: [88, 92], n: 100, pass_rate: 0.8 } },
          // Older analyses omit pass_rate in the pooled block.
          B: { crucible: { score: 80, ci: [78, 82], n: 100 } },
        },
        off: {
          A: { crucible: { score: 85, ci: [83, 87], n: 50, pass_rate: 0.7 } },
          B: { crucible: { score: 75, ci: [73, 77], n: 50 } },
        },
      },
    } as unknown as Analysis;
    const pooled = analysisRows(payload, null);
    expect(pooled.find((r) => r.label === 'A')?.passRate).toBe(0.8);
    expect(pooled.find((r) => r.label === 'B')?.passRate).toBe(0.25);
    expect(analysisRows(payload, 'all').find((r) => r.label === 'A')?.passRate).toBe(0.8);
    const off = analysisRows(payload, 'off');
    expect(off.find((r) => r.label === 'A')?.passRate).toBe(0.7);
    // A mode-specific block never borrows the pooled pass rate.
    expect(off.find((r) => r.label === 'B')?.passRate).toBeNull();
  });
});

describe('efficiency CSV scope', () => {
  const withModes = { modes_stats: { all: {}, off: { A: { efficiency: { gen_tok_per_s: 10 } } } }, efficiency: {} } as unknown as Analysis;
  it('names the thinking mode the numbers came from, or all when pooled', () => {
    expect(efficiencyScope(withModes, 'off')).toBe('off');
    // A mode without per-mode stats falls back to the pooled numbers, labelled all.
    expect(efficiencyScope(withModes, 'on')).toBe('all');
    expect(efficiencyScope(withModes, null)).toBe('all');
    expect(efficiencyScope({ efficiency: {} } as unknown as Analysis, 'off')).toBe('all');
  });
  it('names the CSV after the displayed payload scope and its thinking scope', () => {
    const run = { kind: 'run', runId: 'r1' } as const;
    expect(efficiencyCsvName('demo', run, 'off')).toBe('demo-r1-thinking-off-efficiency.csv');
    expect(efficiencyCsvName('demo', run, 'on')).not.toBe(efficiencyCsvName('demo', run, 'off'));
    expect(efficiencyCsvName('demo', { kind: 'pooled' }, 'all')).toBe('demo-pooled-thinking-all-efficiency.csv');
    expect(efficiencyCsvName('demo', { kind: 'unrecorded' }, 'all')).toBe('demo-scope-not-recorded-thinking-all-efficiency.csv');
  });
});

describe('host probe retention', () => {
  const host = (name: string, status: string) => ({ name, endpoint: `http://${name}:8080`, backend: 'engine', remote: false, status });
  const env = (...hosts: ReturnType<typeof host>[]) => ({ hosts }) as never;
  it('keeps a successful explicit check through an unprobed refresh', () => {
    const fresh = env(host('gpu', 'unknown'), host('other', 'unknown'));
    const probe = env(host('gpu', 'up'));
    const merged = mergeProbedEnv(fresh, probe)!;
    const hosts = (merged.hosts ?? []).map(toHost);
    // The checked host clears its warning; a host the check never covered stays unchecked.
    expect(hosts.map((h) => [h.name, h.state])).toEqual([
      ['gpu', 'up'],
      ['other', 'unknown'],
    ]);
    expect(hosts.filter((h) => h.state === 'unknown')).toHaveLength(1);
  });
  it('keeps fresh configuration and overlays only measured fields', () => {
    const fresh = env({ ...host('gpu', 'unknown'), configured_models: ['m1', 'm2'], engine_history: ['engine 2'], latency_ms: null, models: [] } as never);
    const probe = env({ ...host('gpu', 'up'), configured_models: ['m1'], engine_history: ['engine 1'], latency_ms: 12, models: ['loaded'] } as never);
    const [h] = (mergeProbedEnv(fresh, probe)!.hosts ?? []).map(toHost);
    expect(h.state).toBe('up');
    expect(h.latencyMs).toBe(12);
    expect(h.loadedModels).toEqual(['loaded']);
    // Saved after the check: the fresh row's configuration wins.
    expect(h.configuredModels).toEqual(['m1', 'm2']);
    expect(h.engineHistory).toEqual(['engine 2']);
  });
  it('drops a retained measurement when the authentication configuration changed', () => {
    const withKey = (name: string, status: string, key: string | null) => ({ ...host(name, status), api_key_env: key });
    // Checked with KEY_A; the host was then saved with KEY_B (unset) at the same endpoint.
    const changed = mergeProbedEnv(env(withKey('gpu', 'unknown', 'KEY_B') as never), env(withKey('gpu', 'up', 'KEY_A') as never))!;
    expect(toHost(changed.hosts![0]).state).toBe('unknown');
    // Key added or removed also invalidates it.
    expect(toHost(mergeProbedEnv(env(withKey('gpu', 'unknown', null) as never), env(withKey('gpu', 'up', 'KEY_A') as never))!.hosts![0]).state).toBe('unknown');
    expect(toHost(mergeProbedEnv(env(withKey('gpu', 'unknown', 'KEY_A') as never), env(withKey('gpu', 'up', null) as never))!.hosts![0]).state).toBe('unknown');
    // Unchanged configuration keeps the measurement.
    const same = mergeProbedEnv(env(withKey('gpu', 'unknown', 'KEY_A') as never), env(withKey('gpu', 'up', 'KEY_A') as never))!;
    expect(toHost(same.hosts![0]).state).toBe('up');
  });
  it('ignores a host-check completion older than the result already applied', () => {
    const up = env(host('gpu', 'up'));
    const down = env(host('gpu', 'down'));
    const newer = acceptProbe(null, 2, up);
    // Check 1 started first but finished last: it must not overwrite check 2.
    expect(acceptProbe(newer, 1, down)).toBe(newer);
    expect(acceptProbe(newer, 3, down)).toEqual({ seq: 3, result: down });
  });
  it('prefers checked fresh data and never invents hosts', () => {
    const merged = mergeProbedEnv(env(host('gpu', 'down')), env(host('gpu', 'up'), host('gone', 'up')))!;
    expect((merged.hosts ?? []).map((h) => [h.name, h.status])).toEqual([['gpu', 'down']]);
    expect(mergeProbedEnv(env(host('gpu', 'unknown')), null)).toEqual(env(host('gpu', 'unknown')));
    // A probe that itself found nothing does not mark the host checked.
    expect(mergeProbedEnv(env(host('gpu', 'unknown')), env(host('gpu', 'unknown')))!.hosts![0].status).toBe('unknown');
  });
});

const OVERALL = { kind: 'overall', suite: null, key: 'overall' } as const;
const suiteId = (suite: string) => ({ kind: 'suite', suite, key: `suite:${suite}` }) as const;

describe('single-task overall rows', () => {
  it('shows insufficient data instead of a winner when no CI exists', () => {
    const v = rowVerdict({ ...OVERALL, metric: 'crucible_score', diff: 50, ci: null, p: null, pHolm: null, verdict: 'insufficient_data', reason: null }, 'A', 'B');
    expect(v.status).toBe('unknown');
    expect(v.text).toBe('insufficient data: no CI');
  });
  it('never names a suite winner without a CI, however low the Holm p', () => {
    // Ten discordant repeats of one task: the engine withholds the CI and marks it insufficient.
    const row = { ...suiteId('quality'), metric: 'quality', diff: 100, ci: null, p: 0.002, pHolm: 0.004, verdict: 'insufficient_data', reason: null };
    expect(rowVerdict(row, 'A', 'B')).toEqual({ status: 'unknown', text: 'insufficient data: no CI' });
  });
  it('treats a non-finite CI endpoint as no CI, for every metric', () => {
    for (const metric of ['quality', 'crucible_score']) {
      for (const ci of [[NaN, 5], [1, Infinity], [-Infinity, 2]] as [number, number][]) {
        const v = rowVerdict({ ...(metric === 'crucible_score' ? OVERALL : suiteId(metric)), metric, diff: 10, ci, p: 0.001, pHolm: 0.001, verdict: 'a_higher', reason: null }, 'A', 'B');
        expect(v.status).toBe('unknown');
      }
    }
  });
  it('still needs Holm p < 0.05 for a suite winner when the CI excludes 0', () => {
    const base = { ...suiteId('quality'), metric: 'quality', diff: 10, ci: [2, 18] as [number, number], p: 0.01, verdict: 'a_higher', reason: null };
    expect(rowVerdict({ ...base, pHolm: 0.2 }, 'A', 'B').text).toBe('no significant difference');
    expect(rowVerdict({ ...base, pHolm: null }, 'A', 'B').text).toBe('no Holm-adjusted p in payload');
    expect(rowVerdict({ ...base, pHolm: 0.01 }, 'A', 'B')).toEqual({ status: 'pass', text: 'A better' });
  });
});

describe('comparison table labels', () => {
  it('labels the model columns as unpaired means beside the paired delta', () => {
    expect(unpairedMeanNote('M1', 'M3')).toBe('M1, M3 columns: unpaired means · Δ, CI: matched pairs');
    expect(UNPAIRED_MEAN_TITLE).toContain('need not equal');
  });
});
