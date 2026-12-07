import { describe, expect, it } from 'vitest';
import { clientModelIssues, clientStudyIssues, endpointDefault, endpointIssues, fieldPath, issuesByField, issuesFor, parseSeeds, type StudyForm } from '../../src/lib/validation';
import { emptyModelForm } from '../../src/features/models/modelForm';

describe('server issue path mapping (G02)', () => {
  it('strips the file label prefix', () => {
    expect(fieldPath('models/x.yaml:serving.backend')).toBe('serving.backend');
    expect(fieldPath('studies/s.yml:models[0].label')).toBe('models[0].label');
    expect(fieldPath('serving.ctx_len')).toBe('serving.ctx_len');
  });
  it('groups by field and matches nested paths on request', () => {
    const map = issuesByField([
      { path: 'models/x.yaml:serving.ctx_len', code: 'greater_than', message: 'm1' },
      { path: 'models/x.yaml:serving.backend', code: 'unknown_backend', message: 'm2' },
      { path: 'models/x.yaml:id', code: 'invalid_id', message: 'm3' },
    ]);
    expect(issuesFor(map, 'serving.backend').map((i) => i.code)).toEqual(['unknown_backend']);
    expect(issuesFor(map, 'serving', true)).toHaveLength(2);
    expect(issuesFor(map, 'license')).toEqual([]);
  });
});

function validModel() {
  const f = emptyModelForm();
  f.id = 'mock-x';
  f.display_name = 'Mock X';
  f.license = 'apache-2.0';
  f.artifact = { format: 'gguf', hf_repo: 'owner/name', hf_file: 'f.gguf', sha256: '' };
  f.serving = { ...f.serving, backend: 'openai_compat', engine: 'mock', server_model_key: 'k', endpoint: 'http://127.0.0.1:8094/v1', api_key_env: '', ctx_len: '4096', timeout_s: '' };
  f.reasoning = { ...f.reasoning, toggle: 'none' };
  f.sampling = { temperature: '0.6', top_p: '0.95', top_k: '20', min_p: '0', max_tokens: '' };
  return f;
}

describe('client model hints (advisory; server wins)', () => {
  it('accepts a valid model', () => {
    expect(clientModelIssues(validModel(), { isNew: true, existingIds: [] })).toEqual([]);
  });
  it('flags bad id, duplicate id, sha, ctx, sampling ranges', () => {
    const f = validModel();
    f.id = 'Bad ID';
    f.artifact.sha256 = 'abc';
    f.serving.ctx_len = '0';
    f.sampling.temperature = '3';
    const codes = clientModelIssues(f, { isNew: true }).map((i) => `${i.path}:${i.code}`);
    expect(codes).toEqual(expect.arrayContaining(['id:invalid_id', 'artifact.sha256:invalid_sha256', 'serving.ctx_len:greater_than', 'sampling.default.temperature:range']));
    const g = validModel();
    expect(clientModelIssues(g, { isNew: true, existingIds: ['mock-x'] }).map((i) => i.code)).toContain('exists');
    expect(clientModelIssues(g, { isNew: false, existingIds: ['mock-x'] })).toEqual([]);
  });
  it('never accepts a literal secret as api_key_env', () => {
    const f = validModel();
    f.serving.api_key_env = 'sk-abcdef';
    expect(clientModelIssues(f, { isNew: true }).map((i) => i.code)).toContain('secret_literal_rejected');
  });
  it('rejects reserved and duplicate tag keys', () => {
    const f = validModel();
    f.tags = [
      { key: 'family', value: 'x' },
      { key: 'family', value: 'y' },
      { key: 'id', value: 'z' },
    ];
    expect(clientModelIssues(f, { isNew: true }).map((i) => i.code)).toEqual(expect.arrayContaining(['duplicate_tag', 'reserved_tag']));
  });
});

describe('endpoint env references', () => {
  it('allows only *_ENDPOINT variables', () => {
    expect(endpointIssues('${CRUCIBLE_MOCK_ENDPOINT:-http://127.0.0.1:8091/v1}', '')).toEqual([]);
    expect(endpointIssues('${CRUCIBLE_SEED_HMAC_KEY}', '').map((i) => i.code)).toContain('env_ref_not_allowed');
    expect(endpointIssues('${HOME}/x', '').map((i) => i.code)).toContain('env_ref_not_allowed');
    expect(endpointIssues('ftp://x', '').map((i) => i.code)).toContain('invalid_url');
    expect(endpointIssues('', '').map((i) => i.code)).toEqual(['missing']);
  });
  it('shows the default without reading env', () => {
    expect(endpointDefault('${X_ENDPOINT:-http://h:1/v1}')).toBe('http://h:1/v1');
    expect(endpointDefault('http://h/v1')).toBeNull();
  });
});

function study(): StudyForm {
  return {
    name: 'demo',
    title: 'Demo',
    models: [
      { label: 'A', model_id: 'a' },
      { label: 'B', model_id: 'b' },
    ],
    thinking_modes: ['on', 'off'],
    suites: ['s1'],
    suite_options: {},
    seeds: { public: '1, 2, 3', private_env: '' },
    score_weights: 'default',
    comparisons: [{ id: 'C1', a: 'A', b: 'B', question: 'q' }],
    hypotheses: [{ id: 'H1', text: 't', hasCheck: false, metric: '', a: '', b: '', expect: '' }],
    fairness: { same_engine_required: true },
  };
}
const ctx = { modelIds: ['a', 'b'], ctxLen: { a: 8192, b: 4096 }, maxTokens: { a: 1024, b: 1024 } };

describe('client study hints', () => {
  it('accepts a valid study; text-only hypothesis needs no check', () => {
    expect(clientStudyIssues(study(), ctx)).toEqual({ errors: [], warnings: [] });
  });
  it('2–8 models, unique labels, known ids', () => {
    const s = study();
    s.models = [{ label: 'A', model_id: 'zzz' }];
    const codes = clientStudyIssues(s, ctx).errors.map((i) => i.code);
    expect(codes).toEqual(expect.arrayContaining(['too_few_models', 'unknown_model']));
    s.models = Array.from({ length: 9 }, (_, i) => ({ label: `M${i}`, model_id: 'a' }));
    expect(clientStudyIssues(s, ctx).errors.map((i) => i.code)).toContain('too_many_models');
    s.models = [
      { label: 'A', model_id: 'a' },
      { label: 'A', model_id: 'b' },
    ];
    expect(clientStudyIssues(s, ctx).errors.map((i) => i.code)).toContain('duplicate_label');
  });
  it('warns on fewer than 3 seeds and rejects non-integers', () => {
    const s = study();
    s.seeds.public = '1 2';
    expect(clientStudyIssues(s, ctx).warnings.map((i) => i.code)).toEqual(['few_seeds']);
    s.seeds.public = '1 x';
    expect(clientStudyIssues(s, ctx).errors.map((i) => i.code)).toContain('invalid_seed');
    expect(parseSeeds('1, 2  3')).toEqual([1, 2, 3]);
  });
  it('checked hypotheses need metric, labels and a valid expect', () => {
    const s = study();
    s.hypotheses = [{ id: 'H1', text: 't', hasCheck: true, metric: '', a: 'A', b: 'Q', expect: '=>' }];
    const codes = clientStudyIssues(s, ctx).errors.map((i) => i.code);
    expect(codes).toEqual(expect.arrayContaining(['unknown_metric', 'unknown_model_label', 'invalid_expect']));
    s.hypotheses[0] = { ...s.hypotheses[0], metric: 'crucible_score', b: 'B', expect: 'ratio>=1.5' };
    expect(clientStudyIssues(s, ctx).errors).toEqual([]);
  });
  it('S3 context check uses the smallest ctx_len', () => {
    const s = study();
    s.suite_options = { s3_longctx: { lengths: [2048, 4000], max_tokens_budget: 512 } };
    expect(clientStudyIssues(s, ctx).errors.map((i) => i.code)).toContain('s3_exceeds_ctx');
    s.suite_options.s3_longctx.allow_overflow = true;
    const r = clientStudyIssues(s, ctx);
    expect(r.errors).toEqual([]);
    expect(r.warnings.map((i) => i.code)).toContain('s3_exceeds_ctx');
  });
  it('weights must be ≥ 0 and not all zero', () => {
    const s = study();
    s.score_weights = { s1: '0' };
    expect(clientStudyIssues(s, ctx).errors.map((i) => i.code)).toContain('invalid_score_weights');
    s.score_weights = { s1: '-1' };
    expect(clientStudyIssues(s, ctx).errors.map((i) => i.code)).toContain('invalid_score_weights');
  });
});
