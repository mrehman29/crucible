import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, isValidationResult, type ValidationIssue, type ValidationResult } from '../../api/client';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Card, ErrorBanner, Field, ProblemsTable, SkeletonCard, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { ARTIFACT_FORMATS, BACKENDS, REASONING_OUTPUTS, REASONING_TOGGLES, clientModelIssues, fieldPath, issuesByField, type ModelForm } from '../../lib/validation';
import { QuickModelForm } from './QuickModelForm';
import { emptyModelForm, formFromSpec, modelYaml, payloadFromForm } from './modelForm';

type Path = string;

export function ModelFormPage() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  // Hooks below run unconditionally; the quick variant is a separate component.
  return !id && sp.get('quick') ? <QuickModelForm /> : <FullModelForm />;
}

function FullModelForm() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const from = sp.get('from');
  const isNew = !id;
  const nav = useNavigate();
  const toast = useToast();
  const shell = useShellData();
  usePageMeta([{ label: 'Models', to: '/models' }, ...(id ? [{ label: id, to: `/models/${encodeURIComponent(id)}` }, { label: 'Edit' }] : [{ label: 'Add model' }])]);

  const [form, setForm] = useState<ModelForm | null>(isNew && !from ? emptyModelForm() : null);
  const [loadErr, setLoadErr] = useState<ApiError | null>(null);
  const [server, setServer] = useState<{ result: ValidationResult; forJson: string; source: string } | null>(null);
  const [touched, setTouched] = useState<Set<Path>>(new Set());
  const [attempted, setAttempted] = useState(false);
  const [pending, setPending] = useState<null | 'validate' | 'save'>(null);
  const [reqErr, setReqErr] = useState<ApiError | null>(null);
  const summaryRef = useRef<HTMLDivElement>(null);
  const [tagDraft, setTagDraft] = useState<string | null>(null);

  useEffect(() => {
    const src = id ?? from;
    if (!src) return;
    let alive = true;
    call(client.GET('/api/models/{model_id}', { params: { path: { model_id: src } } })).then(
      (r) => {
        if (!alive) return;
        const f = formFromSpec(r.model);
        if (!id) {
          f.id = `${r.model.id}-copy`;
          f.display_name = `${r.model.display_name} (copy)`;
          f.artifact.sha256 = '';
        }
        setForm(f);
      },
      (e: ApiError) => alive && setLoadErr(e),
    );
    return () => {
      alive = false;
    };
  }, [id, from]);

  const payload = useMemo(() => (form ? payloadFromForm(form) : null), [form]);
  const payloadJson = useMemo(() => JSON.stringify(payload), [payload]);
  const yaml = useMemo(() => (form ? modelYaml(form) : ''), [form]);
  const existingIds = (shell.models ?? []).map((m) => m.id);
  const clientIssues = useMemo(() => (form ? clientModelIssues(form, { existingIds, isNew }) : []), [form, existingIds.join(','), isNew]); // eslint-disable-line react-hooks/exhaustive-deps

  const serverCurrent = server && server.forJson === payloadJson ? server.result : null;
  const serverMap = issuesByField(serverCurrent?.errors);
  const clientMap = issuesByField(clientIssues);
  const issuesAt = (p: Path): ValidationIssue[] => {
    if (serverMap[p]?.length) return serverMap[p];
    if (attempted || touched.has(p)) return clientMap[p] ?? [];
    return [];
  };
  const blocking = (serverCurrent && !serverCurrent.valid) || clientIssues.length > 0;


  if (loadErr) return <ErrorBanner error={loadErr} what={`Model ${id ?? from}`} onRetry={() => window.location.reload()} />;
  if (!form) return <SkeletonCard rows={10} />;

  const set = (fn: (f: ModelForm) => void, path?: Path) => {
    setForm((prev) => {
      const next = structuredClone(prev!);
      fn(next);
      return next;
    });
    if (path) setTouched((t) => new Set(t).add(path));
  };
  const touch = (p: Path) => setTouched((t) => (t.has(p) ? t : new Set(t).add(p)));

  const validate = async (): Promise<ValidationResult | null> => {
    setPending('validate');
    setReqErr(null);
    setAttempted(true);
    try {
      const r = await call(client.POST('/api/models', { params: { query: { dry_run: true } }, body: payload as Record<string, never> }));
      const result = isValidationResult(r) ? r : { valid: true, errors: [], warnings: [] };
      setServer({ result, forJson: payloadJson, source: 'POST /api/models?dry_run=true' });
      if (!result.valid) summaryRef.current?.focus();
      return result;
    } catch (e) {
      const err = e as ApiError;
      if (err.validation) {
        setServer({ result: err.validation, forJson: payloadJson, source: 'POST /api/models?dry_run=true' });
        return err.validation;
      }
      setReqErr(err);
      return null;
    } finally {
      setPending(null);
    }
  };

  const save = async () => {
    setAttempted(true);
    if (clientIssues.length) {
      summaryRef.current?.focus();
      return;
    }
    setPending('save');
    setReqErr(null);
    try {
      const body = payload as Record<string, never>;
      const res = isNew
        ? await call(client.POST('/api/models', { params: { query: { dry_run: false } }, body }))
        : await call(client.PUT('/api/models/{model_id}', { params: { path: { model_id: id! } }, body }));
      const mid = 'model' in res ? res.model.id : form.id;
      shell.refresh();
      let checkMsg = '';
      try {
        const c = await call(client.POST('/api/models/{model_id}/check', { params: { path: { model_id: mid } } }));
        checkMsg = c.passed ? ' · check passed' : ' · check failed (see details)';
      } catch (e) {
        checkMsg = ` · check could not run (${(e as ApiError).message})`;
      }
      toast(`Saved models/${mid}.yaml${checkMsg}`);
      nav(`/models/${encodeURIComponent(mid)}`);
    } catch (e) {
      const err = e as ApiError;
      if (err.validation) {
        setServer({ result: err.validation, forJson: payloadJson, source: isNew ? 'POST /api/models' : `PUT /api/models/${id}` });
        setTimeout(() => summaryRef.current?.focus(), 0);
      } else setReqErr(err);
    } finally {
      setPending(null);
    }
  };

  const errCount = serverCurrent ? serverCurrent.errors?.length ?? 0 : attempted ? clientIssues.length : 0;
  const unmapped = (serverCurrent?.errors ?? []).filter((i) => !KNOWN_PATHS.some((p) => fieldPath(i.path) === p || fieldPath(i.path).startsWith(`${p}.`) || fieldPath(i.path).startsWith(`${p}[`)));

  const text = (label: string, path: Path, get: (f: ModelForm) => string, put: (f: ModelForm, v: string) => void, opts: { mono?: boolean; hint?: string; list?: string; placeholder?: string; disabled?: boolean; ghost?: boolean } = {}) => (
    <Field label={label} issues={issuesAt(path)} hint={opts.hint} id={`f-${path.replace(/[.[\]]/g, '-')}`}>
      {(p) => (
        <input
          {...p}
          className={`input${opts.mono !== false ? ' mono' : ''}${opts.ghost ? ' placeholder-strong' : ''}`}
          value={get(form)}
          list={opts.list}
          placeholder={opts.placeholder}
          disabled={opts.disabled}
          name={path}
          onChange={(e) => set((f) => put(f, e.target.value))}
          onBlur={() => touch(path)}
        />
      )}
    </Field>
  );

  const choice = (label: string, path: Path, options: readonly string[], get: (f: ModelForm) => string, put: (f: ModelForm, v: string) => void) => {
    const value = get(form);
    const all = value && !options.includes(value) ? [value, ...options] : options;
    return (
      <Field label={label} issues={issuesAt(path)} hint={options.join(' | ')} id={`f-${path.replace(/[.[\]]/g, '-')}`}>
        {(p) => (
          <select {...p} className="select mono" name={path} value={value} onChange={(e) => set((f) => put(f, e.target.value), path)}>
            {value ? null : <option value="">Choose…</option>}
            {all.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        )}
      </Field>
    );
  };

  const addTag = (raw: string) => {
    const m = /^\s*([^:=\s]+)\s*[:=]\s*(.*)$/.exec(raw);
    if (!m) return false;
    const [, k, v] = m;
    set((f) => {
      const i = f.tags.findIndex((t) => t.key === k || (!t.key && !t.value));
      if (i >= 0) f.tags[i] = { key: k, value: v.trim() };
      else f.tags.push({ key: k, value: v.trim() });
    }, 'tags');
    return true;
  };
  const tags = form.tags.filter((t) => t.key.trim());

  return (
    <form
      className="model-form"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <div className="page-head">
        <div className="page-title">
          <h1 className="t-h1">{isNew ? 'Add model' : `Edit ${id}`}</h1>
          <span className="t-small t-secondary">Writes one file: models/{'<id>'}.yaml. Validated with the same pydantic schema as the CLI.</span>
        </div>
        <Link className="btn" to={id ? `/models/${encodeURIComponent(id)}` : '/models'}>
          Cancel
        </Link>
        <button type="button" className="btn" onClick={() => void validate()} disabled={pending !== null}>
          <Icon name="check" /> {pending === 'validate' ? 'Validating…' : 'Validate'}
        </button>
        <button type="submit" className="btn btn-primary" disabled={blocking || pending !== null} aria-describedby={blocking ? 'save-why' : undefined}>
          <Icon name="checkCircle" /> {pending === 'save' ? 'Saving…' : 'Save & check'}
        </button>
      </div>
      {blocking ? (
        <span id="save-why" className="sr-only">
          {serverCurrent && !serverCurrent.valid ? 'Fix the server errors to save.' : `Fix ${clientIssues.length} problem${clientIssues.length === 1 ? '' : 's'} to save.`}
        </span>
      ) : null}
      {reqErr ? <ErrorBanner error={reqErr} what="Model request" /> : null}
      <div className="detail-body">
        <div className="detail-main">
          <Card title="Identity">
            <div className="field-row">
              {text('id', 'id', (f) => f.id, (f, v) => (f.id = v), { disabled: !isNew, hint: isNew ? 'Lowercase, digits, . - _ · must equal the file name' : 'The id is the file name and cannot change' })}
              {text('display_name', 'display_name', (f) => f.display_name, (f, v) => (f.display_name = v), { hint: 'Shown in tables and charts' })}
            </div>
          </Card>
          <Card title="Tags" sub="Free-form key: value pairs. Studies and charts group by these; nothing in code branches on them.">
            <div className="tag-edit" role="group" aria-label="Tags">
              {tags.map((t) => (
                <span key={t.key} className="tag-chip-edit">
                  <Icon name="check" size={12} />
                  <span>{t.key}</span>
                  <span>{t.value}</span>
                  <button type="button" aria-label={`Remove tag ${t.key}`} onClick={() => set((f) => (f.tags = f.tags.filter((x) => x.key !== t.key)), 'tags')}>
                    <Icon name="x" size={12} />
                  </button>
                </span>
              ))}
              {tagDraft === null ? (
                <button type="button" className="btn btn-ghost" id="add-tag" onClick={() => setTagDraft('')}>
                  <Icon name="plus" /> Add tag
                </button>
              ) : (
                <input
                  className="input mono tag-input"
                  id="tag-input"
                  aria-label="New tag as key: value"
                  placeholder="key: value"
                  autoFocus
                  value={tagDraft}
                  onChange={(e) => setTagDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      if (addTag(tagDraft)) setTagDraft('');
                    } else if (e.key === 'Escape') setTagDraft(null);
                  }}
                  onBlur={() => {
                    if (tagDraft.trim()) addTag(tagDraft);
                    setTagDraft(null);
                  }}
                />
              )}
            </div>
            {issuesAt('tags').length ? <Field label="Tag problems" issues={issuesAt('tags')}>{() => null}</Field> : null}
          </Card>
          <Card title="Artifact">
            <div className="field-row">
              {choice('format', 'artifact.format', ARTIFACT_FORMATS, (f) => f.artifact.format, (f, v) => (f.artifact.format = v))}
              {text('hf_repo', 'artifact.hf_repo', (f) => f.artifact.hf_repo, (f, v) => (f.artifact.hf_repo = v), { hint: 'Hugging Face repo id' })}
            </div>
            <div className="field-row">
              {text('hf_file', 'artifact.hf_file', (f) => f.artifact.hf_file, (f, v) => (f.artifact.hf_file = v), { hint: 'File inside the repo' })}
              {text('sha256', 'artifact.sha256', (f) => f.artifact.sha256, (f, v) => (f.artifact.sha256 = v), { hint: 'Leave empty until the file is downloaded', placeholder: '(empty — filled by scripts/model_fingerprint.py)', ghost: true })}
            </div>
          </Card>
          <Card title="Serving">
            <div className="field-row">
              {choice('backend', 'serving.backend', BACKENDS, (f) => f.serving.backend, (f, v) => (f.serving.backend = v))}
              {text('engine', 'serving.engine', (f) => f.serving.engine, (f, v) => (f.serving.engine = v), { hint: 'Reported engine; used by fairness checks' })}
              {text('server_model_key', 'serving.server_model_key', (f) => f.serving.server_model_key, (f, v) => (f.serving.server_model_key = v), { hint: 'Id as GET /v1/models lists it' })}
            </div>
            <div className="field-row">
              {text('endpoint', 'serving.endpoint', (f) => f.serving.endpoint, (f, v) => (f.serving.endpoint = v), { hint: 'Env-var expansion allowed', placeholder: '${NAME_ENDPOINT:-http://127.0.0.1:1234/v1}' })}
              {text('api_key_env', 'serving.api_key_env', (f) => f.serving.api_key_env, (f, v) => (f.serving.api_key_env = v), { hint: 'Name of an env var only. Never paste a key here.' })}
              {text('ctx_len', 'serving.ctx_len', (f) => f.serving.ctx_len, (f, v) => (f.serving.ctx_len = v), { hint: 'Loaded context; must match the server' })}
            </div>
          </Card>
          <Card title="Reasoning & sampling">
            <div className="toggle-row">
              <button
                type="button"
                role="switch"
                className="switch"
                id="f-supports-thinking"
                aria-checked={form.reasoning.supports_thinking}
                aria-labelledby="f-supports-thinking-label"
                onClick={() => set((f) => (f.reasoning.supports_thinking = !f.reasoning.supports_thinking), 'reasoning.supports_thinking')}
              >
                <span className="switch-knob" />
              </button>
              <span id="f-supports-thinking-label">supports_thinking</span>
              <span className="t-strong">{form.reasoning.supports_thinking ? 'On' : 'Off'}</span>
            </div>
            <div className="field-row">
              {choice('toggle', 'reasoning.toggle', REASONING_TOGGLES, (f) => f.reasoning.toggle, (f, v) => (f.reasoning.toggle = v))}
              {(['on', 'off'] as const).map((side) => (
                <div key={side} style={{ display: 'contents' }}>
                  {text(side, `reasoning.${side}`, (f) => f.reasoning[side], (f, v) => (f.reasoning[side] = v), { hint: 'JSON merged into the request', placeholder: `{ "enable_thinking": ${side === 'on'} }` })}
                </div>
              ))}
              {choice('output', 'reasoning.output', REASONING_OUTPUTS, (f) => f.reasoning.output, (f, v) => (f.reasoning.output = v))}
            </div>
            <div className="field-row">
              {text('temperature', 'sampling.default.temperature', (f) => f.sampling.temperature, (f, v) => (f.sampling.temperature = v), { hint: '0–2' })}
              {text('top_p', 'sampling.default.top_p', (f) => f.sampling.top_p, (f, v) => (f.sampling.top_p = v), { hint: '0–1' })}
              {text('top_k', 'sampling.default.top_k', (f) => f.sampling.top_k, (f, v) => (f.sampling.top_k = v), { hint: 'integer ≥ 0' })}
              {text('min_p', 'sampling.default.min_p', (f) => f.sampling.min_p, (f, v) => (f.sampling.min_p = v), { hint: '0–1' })}
              {text('license', 'license', (f) => f.license, (f, v) => (f.license = v), { hint: 'From the model card' })}
            </div>
          </Card>
          {unmapped.length || serverCurrent?.warnings?.length ? (
            <Card title="Problems" sub="From the server validation result">
              <ProblemsTable issues={unmapped} kind="error" />
              <ProblemsTable issues={serverCurrent?.warnings ?? []} kind="warning" />
            </Card>
          ) : null}
        </div>
        <div className="form-side">
          <div ref={summaryRef} tabIndex={-1} aria-live="polite" className="form-summary">
            {errCount > 0 ? (
              <Banner tone="danger" title={`${errCount} ${errCount === 1 ? 'field needs' : 'fields need'} attention`} role="alert">
                {serverCurrent ? `${server!.source} returned ${errCount} error${errCount === 1 ? '' : 's'}. ` : 'Client checks found problems. '}Nothing was written to models/.
              </Banner>
            ) : serverCurrent?.valid ? (
              <Banner tone="success" title="Valid">
                Schema check passed ({server!.source}). Save writes the file and runs Check.
                {serverCurrent.warnings?.length ? ` ${serverCurrent.warnings.length} warning(s) below.` : ''}
              </Banner>
            ) : null}
          </div>
          <Card title="YAML preview" sub={`models/${form.id || '<id>'}.yaml`}>
            <div className="code-lines" aria-label="YAML preview" data-testid="yaml-preview" role="region">
              {yaml.split('\n').map((l, i) => {
                const indent = /^ */.exec(l)![0].length;
                return (
                  <div key={i} className="code-line">
                    <span className="ln" aria-hidden="true">
                      {i + 1}
                    </span>
                    <span className="code-text" style={indent ? { paddingLeft: `${indent}ch` } : undefined}>
                      {l.slice(indent)}
                    </span>
                  </div>
                );
              })}
            </div>
          </Card>
        </div>
      </div>
    </form>
  );
}

const KNOWN_PATHS = [
  'id',
  'display_name',
  'license',
  'tags',
  'artifact.format',
  'artifact.hf_repo',
  'artifact.hf_file',
  'artifact.sha256',
  'serving.backend',
  'serving.engine',
  'serving.server_model_key',
  'serving.endpoint',
  'serving.api_key_env',
  'serving.ctx_len',
  'serving.timeout_s',
  'reasoning.toggle',
  'reasoning.output',
  'reasoning.on',
  'reasoning.off',
  'sampling.default.temperature',
  'sampling.default.top_p',
  'sampling.default.top_k',
  'sampling.default.min_p',
  'sampling.default.max_tokens',
  'sampling.thinking_off.temperature',
  'sampling.thinking_off.top_p',
  'sampling.thinking_off.top_k',
  'sampling.thinking_off.min_p',
  'sampling.thinking_off.max_tokens',
];
