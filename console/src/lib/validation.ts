/**
 * Client-side validation hints mirroring `crucible/config.py`. These are advisory only:
 * the server's `ValidationResult` (G02) is authoritative and always wins.
 */
import type { ValidationIssue } from '../api/client';

export const MODEL_ID_RE = /^[a-z0-9][a-z0-9._-]*$/;
export const STUDY_NAME_RE = /^[a-z0-9_-]+$/;
export const ENV_NAME_RE = /^[A-Z_][A-Z0-9_]*$/;
export const SHA256_RE = /^[0-9a-f]{64}$/i;
export const ENV_REF_RE = /\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}/g;
export const ARTIFACT_FORMATS = ['gguf', 'awq', 'gptq', 'mlx', 'safetensors', 'api'] as const;
export const REASONING_OUTPUTS = ['auto', 'reasoning_content', 'think_tags', 'none'] as const;
/** Backends and reasoning toggles registered by crucible (crucible/README.md, crucible/reasoning.py). */
export const BACKENDS = ['lmstudio', 'llamacpp', 'vllm', 'ollama', 'openai_compat'] as const;
export const REASONING_TOGGLES = ['chat_template_kwargs', 'prompt_switch', 'none'] as const;
const SECRET_PREFIXES = ['sk-', 'hf_', 'ghp_'];
/** Variables that may never be expanded in a model file (config._PROTECTED_ENV_VARS plus seeds/keys). */
const PROTECTED_VARS = new Set(['CRUCIBLE_SEED_HMAC_KEY', 'CRUCIBLE_PRIVATE_SEEDS']);

/** Strip the `<file>.yaml:` prefix the server puts on issue paths → `serving.backend`. */
export function fieldPath(issuePath: string): string {
  const m = /\.ya?ml:(.*)$/.exec(issuePath);
  if (m) return m[1];
  const i = issuePath.lastIndexOf(':');
  return i >= 0 ? issuePath.slice(i + 1) : issuePath;
}

/** Group issues by field path. Unknown paths stay available for the summary/problems table. */
export function issuesByField(issues: readonly ValidationIssue[] | undefined): Record<string, ValidationIssue[]> {
  const out: Record<string, ValidationIssue[]> = {};
  for (const i of issues ?? []) {
    const k = fieldPath(i.path);
    (out[k] ??= []).push(i);
  }
  return out;
}

/** Issues for a control: exact path match or a nested path (`serving` matches `serving.ctx_len`?). Exact only by default. */
export function issuesFor(map: Record<string, ValidationIssue[]>, path: string, nested = false): ValidationIssue[] {
  if (!nested) return map[path] ?? [];
  return Object.entries(map)
    .filter(([k]) => k === path || k.startsWith(`${path}.`) || k.startsWith(`${path}[`))
    .flatMap(([, v]) => v);
}

const issue = (path: string, code: string, message: string): ValidationIssue => ({ path, code, message });

export interface ModelForm {
  id: string;
  display_name: string;
  license: string;
  tags: { key: string; value: string }[];
  artifact: { format: string; hf_repo: string; hf_file: string; sha256: string };
  serving: {
    backend: string;
    engine: string;
    server_model_key: string;
    endpoint: string;
    api_key_env: string;
    ctx_len: string;
    timeout_s: string;
  };
  reasoning: { supports_thinking: boolean; toggle: string; on: string; off: string; output: string };
  sampling: { temperature: string; top_p: string; top_k: string; min_p: string; max_tokens: string };
  thinking_off: null | { temperature: string; top_p: string; top_k: string; min_p: string; max_tokens: string };
}

export const RESERVED_TAG_KEYS = new Set(['id', 'display_name', 'model', 'label']);

function numIn(v: string, lo: number, hi: number): boolean {
  if (v.trim() === '') return false;
  const n = Number(v);
  return Number.isFinite(n) && n >= lo && n <= hi;
}

/** Advisory checks mirroring config.py; returns issues with bare field paths. */
export function clientModelIssues(f: ModelForm, opts: { existingIds?: string[]; isNew: boolean }): ValidationIssue[] {
  const out: ValidationIssue[] = [];
  if (!MODEL_ID_RE.test(f.id)) out.push(issue('id', 'invalid_id', 'id must match ^[a-z0-9][a-z0-9._-]*$'));
  else if (opts.isNew && opts.existingIds?.includes(f.id)) out.push(issue('id', 'exists', `Model ${f.id} already exists`));
  if (!f.display_name.trim()) out.push(issue('display_name', 'missing', 'Display name is required'));
  if (!f.license.trim()) out.push(issue('license', 'missing', 'License is required'));
  const seen = new Set<string>();
  f.tags.forEach((t, i) => {
    const k = t.key.trim();
    if (!k) out.push(issue(`tags[${i}]`, 'missing', 'Tag key is required'));
    else if (RESERVED_TAG_KEYS.has(k)) out.push(issue(`tags[${i}]`, 'reserved_tag', `Tag key ${k} is reserved`));
    else if (seen.has(k)) out.push(issue(`tags[${i}]`, 'duplicate_tag', `Duplicate tag key ${k}`));
    seen.add(k);
  });
  if (!(ARTIFACT_FORMATS as readonly string[]).includes(f.artifact.format))
    out.push(issue('artifact.format', 'enum', `format must be one of ${ARTIFACT_FORMATS.join(', ')}`));
  if (f.artifact.format !== 'api' && f.artifact.hf_repo !== '<VERIFY>') {
    const parts = f.artifact.hf_repo.split('/');
    if (parts.length !== 2 || !parts[0] || !parts[1])
      out.push(issue('artifact.hf_repo', 'invalid_hf_repo', "hf_repo must be 'owner/name' or '<VERIFY>'"));
  }
  if (!f.artifact.hf_file.trim() && f.artifact.format !== 'api')
    out.push(issue('artifact.hf_file', 'missing', 'hf_file is required'));
  if (f.artifact.sha256 && !SHA256_RE.test(f.artifact.sha256))
    out.push(issue('artifact.sha256', 'invalid_sha256', 'sha256 must be empty or 64 hex characters'));
  if (!f.serving.backend.trim()) out.push(issue('serving.backend', 'missing', 'Backend is required'));
  if (!f.serving.engine.trim()) out.push(issue('serving.engine', 'missing', 'Engine is required'));
  if (!f.serving.server_model_key.trim())
    out.push(issue('serving.server_model_key', 'missing', 'Server model key is required'));
  out.push(...endpointIssues(f.serving.endpoint, f.serving.api_key_env));
  const key = f.serving.api_key_env.trim();
  if (key) {
    if (SECRET_PREFIXES.some((p) => key.startsWith(p)))
      out.push(issue('serving.api_key_env', 'secret_literal_rejected', 'api_key_env must be an env var name, never a literal secret key'));
    else if (!ENV_NAME_RE.test(key))
      out.push(issue('serving.api_key_env', 'invalid_env_name', 'api_key_env must match ^[A-Z_][A-Z0-9_]*$'));
  }
  if (!/^\d+$/.test(f.serving.ctx_len) || Number(f.serving.ctx_len) <= 0)
    out.push(issue('serving.ctx_len', 'greater_than', 'ctx_len must be an integer > 0'));
  if (f.serving.timeout_s && (!/^\d+$/.test(f.serving.timeout_s) || Number(f.serving.timeout_s) <= 0))
    out.push(issue('serving.timeout_s', 'greater_than', 'timeout_s must be an integer > 0'));
  if (!f.reasoning.toggle.trim()) out.push(issue('reasoning.toggle', 'missing', 'Reasoning toggle is required'));
  for (const side of ['on', 'off'] as const) {
    const raw = f.reasoning[side].trim();
    if (raw) {
      try {
        const v: unknown = JSON.parse(raw);
        if (!v || typeof v !== 'object' || Array.isArray(v)) throw new Error('not object');
      } catch {
        out.push(issue(`reasoning.${side}`, 'invalid_json', `reasoning.${side} must be a JSON object`));
      }
    }
  }
  const sampling = (prefix: string, s: ModelForm['sampling']) => {
    if (!numIn(s.temperature, 0, 2)) out.push(issue(`${prefix}.temperature`, 'range', 'temperature must be 0–2'));
    if (!numIn(s.top_p, 0, 1)) out.push(issue(`${prefix}.top_p`, 'range', 'top_p must be 0–1'));
    if (!/^\d+$/.test(s.top_k)) out.push(issue(`${prefix}.top_k`, 'range', 'top_k must be an integer ≥ 0'));
    if (!numIn(s.min_p, 0, 1)) out.push(issue(`${prefix}.min_p`, 'range', 'min_p must be 0–1'));
    if (s.max_tokens && (!/^\d+$/.test(s.max_tokens) || Number(s.max_tokens) <= 0))
      out.push(issue(`${prefix}.max_tokens`, 'greater_than', 'max_tokens must be empty or an integer > 0'));
  };
  sampling('sampling.default', f.sampling);
  if (f.thinking_off) sampling('sampling.thinking_off', f.thinking_off);
  return out;
}

export function endpointIssues(endpoint: string, apiKeyEnv: string): ValidationIssue[] {
  const out: ValidationIssue[] = [];
  const ep = endpoint.trim();
  if (!ep) return [issue('serving.endpoint', 'missing', 'Endpoint is required')];
  const refs = [...ep.matchAll(ENV_REF_RE)];
  for (const m of refs) {
    const v = m[1];
    if (!v.endsWith('_ENDPOINT') || PROTECTED_VARS.has(v) || v === apiKeyEnv.trim())
      out.push(issue('serving.endpoint', 'env_ref_not_allowed', `Variable ${v} is not allowed (only *_ENDPOINT variables may be expanded)`));
  }
  const literal = ep.replace(ENV_REF_RE, (_s, _v, def: string | undefined) => def ?? 'http://placeholder');
  if (!/^https?:\/\/[^\s/]+/.test(literal)) out.push(issue('serving.endpoint', 'invalid_url', 'Endpoint must be an http(s) URL or ${NAME_ENDPOINT:-default}'));
  return out;
}

/** Display what an `${VAR:-default}` endpoint resolves to without reading env (the browser can't). */
export function endpointDefault(endpoint: string): string | null {
  const m = [...endpoint.matchAll(ENV_REF_RE)];
  if (!m.length) return null;
  return endpoint.replace(ENV_REF_RE, (_s, _v, def: string | undefined) => def ?? '');
}

export interface StudyForm {
  name: string;
  title: string;
  models: { label: string; model_id: string }[];
  thinking_modes: string[];
  suites: string[];
  suite_options: Record<string, Record<string, unknown>>;
  seeds: { public: string; private_env: string };
  score_weights: 'default' | Record<string, string>;
  comparisons: { id: string; a: string; b: string; question: string }[];
  hypotheses: { id: string; text: string; hasCheck: boolean; metric: string; a: string; b: string; expect: string }[];
  fairness: { same_engine_required: boolean };
}

export const EXPECT_RE = /^(>=|<=|>|<|ratio>=\d+(\.\d+)?)$/;

export function parseSeeds(s: string): number[] | null {
  const parts = s
    .split(/[\s,]+/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.some((p) => !/^-?\d+$/.test(p))) return null;
  return parts.map(Number);
}

export function clientStudyIssues(
  f: StudyForm,
  ctx: { modelIds: string[]; ctxLen: Record<string, number>; maxTokens: Record<string, number | null> },
): { errors: ValidationIssue[]; warnings: ValidationIssue[] } {
  const errors: ValidationIssue[] = [];
  const warnings: ValidationIssue[] = [];
  if (!STUDY_NAME_RE.test(f.name)) errors.push(issue('name', 'invalid_name', 'name must match ^[a-z0-9_-]+$'));
  if (f.models.length < 2) errors.push(issue('models', 'too_few_models', 'A study needs at least 2 models'));
  if (f.models.length > 8) errors.push(issue('models', 'too_many_models', 'A study takes at most 8 models'));
  const labels = new Set<string>();
  f.models.forEach((m, i) => {
    const l = m.label.trim();
    if (!l) errors.push(issue(`models[${i}].label`, 'empty_label', 'Label is required'));
    else if (labels.has(l)) errors.push(issue(`models[${i}].label`, 'duplicate_label', `Label ${l} is used twice`));
    labels.add(l);
    if (!ctx.modelIds.includes(m.model_id))
      errors.push(issue(`models.${l || i}`, 'unknown_model', `Model ${m.model_id || '(none)'} does not exist`));
  });
  if (!f.suites.length) errors.push(issue('suites', 'missing', 'Pick at least one suite'));
  if (!f.thinking_modes.length) errors.push(issue('thinking_modes', 'missing', 'Pick at least one thinking mode'));
  const seeds = parseSeeds(f.seeds.public);
  if (seeds === null) errors.push(issue('seeds.public', 'invalid_seed', 'Public seeds must be integers'));
  else if (seeds.length === 0) errors.push(issue('seeds.public', 'no_public_seeds', 'At least one public seed is required'));
  else if (seeds.length < 3) warnings.push(issue('seeds.public', 'few_seeds', 'Fewer than 3 public seeds; CIs will be wide'));
  if (f.seeds.private_env && !ENV_NAME_RE.test(f.seeds.private_env))
    errors.push(issue('seeds.private_env', 'invalid_env_name', 'private_env must be an env var name'));
  f.comparisons.forEach((c, i) => {
    if (!labels.has(c.a)) errors.push(issue(`comparisons[${i}].a`, 'unknown_model_label', `Unknown label ${c.a}`));
    if (!labels.has(c.b)) errors.push(issue(`comparisons[${i}].b`, 'unknown_model_label', `Unknown label ${c.b}`));
    if (c.a && c.a === c.b) errors.push(issue(`comparisons[${i}]`, 'self_comparison', 'A comparison needs two different labels'));
  });
  f.hypotheses.forEach((h, i) => {
    if (!h.text.trim()) errors.push(issue(`hypotheses[${i}].text`, 'missing', 'Hypothesis text is required'));
    if (h.hasCheck) {
      if (!h.metric.trim()) errors.push(issue(`hypotheses[${i}].check.metric`, 'unknown_metric', 'Pick a metric'));
      if (!labels.has(h.a)) errors.push(issue(`hypotheses[${i}].check.compare[0]`, 'unknown_model_label', `Unknown label ${h.a}`));
      if (!labels.has(h.b)) errors.push(issue(`hypotheses[${i}].check.compare[1]`, 'unknown_model_label', `Unknown label ${h.b}`));
      if (!EXPECT_RE.test(h.expect)) errors.push(issue(`hypotheses[${i}].check.expect`, 'invalid_expect', 'expect must be >=, <=, >, < or ratio>=N'));
    }
  });
  if (f.score_weights !== 'default') {
    const vals = Object.entries(f.score_weights);
    let allZero = vals.length > 0;
    for (const [k, v] of vals) {
      const n = Number(v);
      if (v.trim() === '' || !Number.isFinite(n) || n < 0)
        errors.push(issue(`score_weights.${k}`, 'invalid_score_weights', 'Weights must be numbers ≥ 0'));
      if (n !== 0) allZero = false;
    }
    if (allZero) errors.push(issue('score_weights', 'invalid_score_weights', 'Weights cannot all be 0'));
  }
  // S3 context check: max(lengths) + max_tokens_budget <= min(ctx_len)
  const s3 = Object.entries(f.suite_options).find(([k]) => k.startsWith('s3'))?.[1];
  const lengths = Array.isArray(s3?.lengths) ? (s3!.lengths as unknown[]).map(Number).filter(Number.isFinite) : [];
  if (lengths.length) {
    const ids = f.models.map((m) => m.model_id).filter((id) => id in ctx.ctxLen);
    if (ids.length) {
      const minCtx = Math.min(...ids.map((id) => ctx.ctxLen[id]));
      const maxLen = Math.max(...lengths);
      const budgetRaw = s3?.max_tokens_budget;
      const allowOverflow = s3?.allow_overflow === true;
      const budget = typeof budgetRaw === 'number' ? budgetRaw : null;
      const unbounded = budget === null && ids.some((id) => ctx.maxTokens[id] === null || ctx.maxTokens[id] === undefined);
      const fits = budget !== null ? maxLen + budget <= minCtx : !unbounded && maxLen + Math.max(...ids.map((id) => ctx.maxTokens[id] ?? 0)) <= minCtx;
      if (!fits) {
        const msg = `max(lengths)=${maxLen}${budget !== null ? ` + max_tokens_budget=${budget}` : ' with unbounded max_tokens'} exceeds min ctx_len=${minCtx}`;
        (allowOverflow ? warnings : errors).push(issue('suite_options.s3_longctx.lengths', 's3_exceeds_ctx', msg));
      }
    }
  }
  return { errors, warnings };
}
