import type { Schemas } from '../../api/client';
import type { ModelForm } from '../../lib/validation';

type Sampling = Schemas['SamplingParams'];

const s = (v: unknown) => (v === null || v === undefined ? '' : String(v));

function samplingForm(p: Sampling | null | undefined): ModelForm['sampling'] {
  return {
    temperature: s(p?.temperature ?? 0.6),
    top_p: s(p?.top_p ?? 0.95),
    top_k: s(p?.top_k ?? 20),
    min_p: s(p?.min_p ?? 0),
    max_tokens: s(p?.max_tokens ?? ''),
  };
}

export function emptyModelForm(): ModelForm {
  return {
    id: '',
    display_name: '',
    license: '',
    tags: [{ key: 'family', value: '' }],
    artifact: { format: 'gguf', hf_repo: '', hf_file: '', sha256: '' },
    serving: { backend: '', engine: '', server_model_key: '', endpoint: '', api_key_env: '', ctx_len: '', timeout_s: '600' },
    reasoning: { supports_thinking: false, toggle: '', on: '', off: '', output: 'auto' },
    sampling: samplingForm(null),
    thinking_off: null,
  };
}

export function formFromSpec(m: Schemas['ModelSpec']): ModelForm {
  return {
    id: m.id,
    display_name: m.display_name,
    license: m.license,
    tags: Object.entries(m.tags ?? {}).map(([key, value]) => ({ key, value: String(value) })),
    artifact: { format: m.artifact.format, hf_repo: m.artifact.hf_repo, hf_file: m.artifact.hf_file, sha256: m.artifact.sha256 ?? '' },
    serving: {
      backend: m.serving.backend,
      engine: m.serving.engine,
      server_model_key: m.serving.server_model_key,
      endpoint: m.serving.endpoint,
      api_key_env: m.serving.api_key_env ?? '',
      ctx_len: String(m.serving.ctx_len),
      timeout_s: s(m.serving.timeout_s ?? 600),
    },
    reasoning: {
      supports_thinking: m.reasoning.supports_thinking,
      toggle: m.reasoning.toggle,
      on: m.reasoning.on && Object.keys(m.reasoning.on).length ? JSON.stringify(m.reasoning.on) : '',
      off: m.reasoning.off && Object.keys(m.reasoning.off).length ? JSON.stringify(m.reasoning.off) : '',
      output: m.reasoning.output ?? 'auto',
    },
    sampling: samplingForm(m.sampling.default),
    thinking_off: m.sampling.thinking_off ? samplingForm(m.sampling.thinking_off) : null,
  };
}

function tagValue(v: string): string | number | boolean {
  if (/^-?\d+$/.test(v)) return Number(v);
  if (/^-?\d+\.\d+$/.test(v)) return Number(v);
  if (v === 'true') return true;
  if (v === 'false') return false;
  return v;
}

function numOr(v: string): number | string {
  if (v.trim() === '') return v;
  const n = Number(v);
  return Number.isFinite(n) ? n : v;
}

function jsonOr(v: string): unknown {
  if (!v.trim()) return {};
  try {
    return JSON.parse(v);
  } catch {
    return v;
  }
}

function samplingPayload(p: ModelForm['sampling']): Record<string, unknown> {
  return {
    temperature: numOr(p.temperature),
    top_p: numOr(p.top_p),
    top_k: numOr(p.top_k),
    min_p: numOr(p.min_p),
    max_tokens: p.max_tokens.trim() === '' ? null : numOr(p.max_tokens),
  };
}

/**
 * Serialize the form to the ModelSpec-shaped request body (A5.1 key order). Invalid
 * values are passed through unchanged so the server reports them on the right path.
 */
export function payloadFromForm(f: ModelForm): Record<string, unknown> {
  const tags: Record<string, unknown> = {};
  for (const t of f.tags) if (t.key.trim()) tags[t.key.trim()] = tagValue(t.value);
  const reasoning: Record<string, unknown> = {
    supports_thinking: f.reasoning.supports_thinking,
    toggle: f.reasoning.toggle,
  };
  const on = jsonOr(f.reasoning.on);
  const off = jsonOr(f.reasoning.off);
  if (!(typeof on === 'object' && on && Object.keys(on).length === 0)) reasoning.on = on;
  if (!(typeof off === 'object' && off && Object.keys(off).length === 0)) reasoning.off = off;
  reasoning.output = f.reasoning.output;
  const sampling: Record<string, unknown> = { default: samplingPayload(f.sampling) };
  if (f.thinking_off) sampling.thinking_off = samplingPayload(f.thinking_off);
  return {
    id: f.id,
    display_name: f.display_name,
    tags,
    artifact: {
      format: f.artifact.format,
      hf_repo: f.artifact.hf_repo,
      hf_file: f.artifact.hf_file,
      sha256: f.artifact.sha256,
    },
    serving: {
      backend: f.serving.backend,
      engine: f.serving.engine,
      server_model_key: f.serving.server_model_key,
      endpoint: f.serving.endpoint,
      api_key_env: f.serving.api_key_env.trim() === '' ? null : f.serving.api_key_env.trim(),
      ctx_len: numOr(f.serving.ctx_len),
      timeout_s: f.serving.timeout_s.trim() === '' ? 600 : numOr(f.serving.timeout_s),
    },
    reasoning,
    sampling,
    license: f.license,
  };
}
