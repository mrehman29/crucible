import type { Schemas } from '../../api/client';
import { parseSeeds, type StudyForm } from '../../lib/validation';

type Obj = Record<string, unknown>;

export function formFromStudy(s: Schemas['StudySpec'] | Obj): StudyForm {
  const x = s as Obj;
  const models = (x.models && typeof x.models === 'object' ? x.models : {}) as Record<string, string>;
  const seeds = (x.seeds && typeof x.seeds === 'object' ? x.seeds : {}) as Obj;
  const sw = x.score_weights;
  return {
    name: String(x.name ?? ''),
    title: String(x.title ?? ''),
    models: Object.entries(models).map(([label, model_id]) => ({ label, model_id: String(model_id) })),
    thinking_modes: Array.isArray(x.thinking_modes) ? x.thinking_modes.map(String) : [],
    suites: Array.isArray(x.suites) ? x.suites.map(String) : [],
    suite_options: (x.suite_options && typeof x.suite_options === 'object' ? structuredClone(x.suite_options) : {}) as Record<string, Obj>,
    seeds: {
      public: Array.isArray(seeds.public) ? seeds.public.join(', ') : '',
      private_env: typeof seeds.private_env === 'string' ? seeds.private_env : '',
    },
    score_weights: sw && typeof sw === 'object' ? Object.fromEntries(Object.entries(sw as Obj).map(([k, v]) => [k, String(v)])) : 'default',
    comparisons: Array.isArray(x.comparisons)
      ? (x.comparisons as Obj[]).map((c) => ({ id: String(c.id ?? ''), a: String(c.a ?? ''), b: String(c.b ?? ''), question: String(c.question ?? '') }))
      : [],
    hypotheses: Array.isArray(x.hypotheses)
      ? (x.hypotheses as Obj[]).map((h) => {
          const c = (h.check && typeof h.check === 'object' ? h.check : null) as Obj | null;
          const cmp = Array.isArray(c?.compare) ? (c!.compare as unknown[]).map(String) : ['', ''];
          return {
            id: String(h.id ?? ''),
            text: String(h.text ?? ''),
            hasCheck: c !== null,
            metric: String(c?.metric ?? 'crucible_score'),
            a: cmp[0] ?? '',
            b: cmp[1] ?? '',
            expect: String(c?.expect ?? '>='),
          };
        })
      : [],
    fairness: { same_engine_required: (x.fairness as Obj | undefined)?.same_engine_required !== false },
  };
}

/** StudySpec-shaped body for PUT /api/studies/{name}. Invalid input is passed through for the server to report. */
export function payloadFromStudy(f: StudyForm): Obj {
  const seeds = parseSeeds(f.seeds.public);
  const opts: Record<string, Obj> = {};
  for (const s of f.suites) if (f.suite_options[s] && Object.keys(f.suite_options[s]).length) opts[s] = f.suite_options[s];
  return {
    name: f.name,
    title: f.title,
    models: Object.fromEntries(f.models.map((m) => [m.label, m.model_id])),
    thinking_modes: f.thinking_modes,
    suites: f.suites,
    suite_options: opts,
    seeds: { public: seeds ?? f.seeds.public, private_env: f.seeds.private_env.trim() || null },
    score_weights:
      f.score_weights === 'default'
        ? 'default'
        : Object.fromEntries(Object.entries(f.score_weights).map(([k, v]) => [k, v.trim() === '' || Number.isNaN(Number(v)) ? v : Number(v)])),
    comparisons: f.comparisons.map((c) => ({ id: c.id, a: c.a, b: c.b, question: c.question })),
    hypotheses: f.hypotheses.map((h) =>
      h.hasCheck ? { id: h.id, text: h.text, check: { metric: h.metric, compare: [h.a, h.b], expect: h.expect } } : { id: h.id, text: h.text },
    ),
    fairness: { same_engine_required: f.fairness.same_engine_required },
  };
}

/** Hypothesis metrics the analysis engine evaluates (crucible/metrics.py); suite ids are added per study. */
export const HARNESS_METRICS = ['crucible_score', 'gen_tok_per_s'];
