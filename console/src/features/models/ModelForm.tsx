import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, isValidationResult, type ValidationIssue, type ValidationResult } from '../../api/client';
import { modelReasoning, modelServing } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Card, ErrorBanner, Field, ProblemsTable, SkeletonCard, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { ARTIFACT_FORMATS, REASONING_OUTPUTS, clientModelIssues, fieldPath, issuesByField, type ModelForm } from '../../lib/validation';
import { toYaml } from '../../lib/yaml';
import { emptyModelForm, formFromSpec, payloadFromForm } from './modelForm';

type Path = string;

export function ModelFormPage() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const from = sp.get('from');
  const isNew = !id;
  const nav = useNavigate();
  const toast = useToast();
  const shell = useShellData();
  usePageMeta([{ label: 'Models', to: '/models' }, ...(id ? [{ label: id, to: `/models/${encodeURIComponent(id)}` }, { label: 'Edit' }] : [{ label: 'New model' }])]);

  const [form, setForm] = useState<ModelForm | null>(isNew && !from ? emptyModelForm() : null);
  const [loadErr, setLoadErr] = useState<ApiError | null>(null);
  const [server, setServer] = useState<{ result: ValidationResult; forJson: string; source: string } | null>(null);
  const [touched, setTouched] = useState<Set<Path>>(new Set());
  const [attempted, setAttempted] = useState(false);
  const [pending, setPending] = useState<null | 'validate' | 'save'>(null);
  const [reqErr, setReqErr] = useState<ApiError | null>(null);
  const summaryRef = useRef<HTMLDivElement>(null);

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
  const yaml = useMemo(() => (payload ? toYaml(payload) : ''), [payload]);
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

  const backendOptions = [...new Set((shell.models ?? []).map((m) => modelServing(m).backend).filter(Boolean) as string[])];
  const toggleOptions = [...new Set((shell.models ?? []).map((m) => modelReasoning(m).toggle).filter(Boolean) as string[])];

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

  const text = (label: string, path: Path, get: (f: ModelForm) => string, put: (f: ModelForm, v: string) => void, opts: { mono?: boolean; hint?: string; list?: string; placeholder?: string; disabled?: boolean } = {}) => (
    <Field label={label} issues={issuesAt(path)} hint={opts.hint} id={`f-${path.replace(/[.[\]]/g, '-')}`}>
      {(p) => (
        <input
          {...p}
          className={`input${opts.mono ? ' mono' : ''}`}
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

  const samplingFields = (prefix: 'sampling.default' | 'sampling.thinking_off', key: 'sampling' | 'thinking_off') => (
    <div className="form-grid-4">
      {(['temperature', 'top_p', 'top_k', 'min_p'] as const).map((k) => (
        <div key={k} style={{ display: 'contents' }}>
          {text(k, `${prefix}.${k}`, (f) => (f[key] ? f[key]![k] : ''), (f, v) => (f[key]![k] = v), { mono: true })}
        </div>
      ))}
      {text('max_tokens', `${prefix}.max_tokens`, (f) => (f[key] ? f[key]!.max_tokens : ''), (f, v) => (f[key]!.max_tokens = v), { mono: true, hint: 'Empty = unbounded' })}
    </div>
  );

  return (
    <form
      className="grid"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <h1 className="sr-only">{isNew ? 'New model' : `Edit ${id}`}</h1>
      <div ref={summaryRef} tabIndex={-1} aria-live="polite">
        {errCount > 0 ? (
          <Banner tone="danger" title={`${errCount} ${errCount === 1 ? 'field needs' : 'fields need'} attention`} role="alert">
            {serverCurrent ? `${server!.source} returned ${errCount} error${errCount === 1 ? '' : 's'}. ` : 'Client checks found problems. '}Nothing was written to models/.
          </Banner>
        ) : serverCurrent?.valid ? (
          <Banner tone="success" title="Valid">
            {server!.source} accepted this model{serverCurrent.warnings?.length ? ` with ${serverCurrent.warnings.length} warning(s)` : ''}. Save writes models/{form.id}.yaml.
          </Banner>
        ) : null}
      </div>
      {reqErr ? <ErrorBanner error={reqErr} what="Model request" /> : null}
      <div className="grid grid-main-side">
        <div className="grid">
          <Card title="Identity" sub="Writes models/<id>.yaml">
            <div className="form-grid">
              {text('ID', 'id', (f) => f.id, (f, v) => (f.id = v), { mono: true, disabled: !isNew, hint: isNew ? 'Lowercase letters, digits, dot, dash, underscore; equals the file name.' : 'The id is the file name and cannot change.' })}
              {text('Display name', 'display_name', (f) => f.display_name, (f, v) => (f.display_name = v))}
              {text('License', 'license', (f) => f.license, (f, v) => (f.license = v))}
            </div>
            <fieldset className="grid" style={{ gap: 8 }}>
              <legend className="t-strong">Tags</legend>
              {form.tags.map((t, i) => (
                <div className="row" key={i} style={{ alignItems: 'flex-start' }}>
                  <div style={{ flex: 1 }}>
                    {text(`Tag ${i + 1} key`, `tags[${i}]`, (f) => f.tags[i]?.key ?? '', (f, v) => (f.tags[i].key = v), { mono: true })}
                  </div>
                  <div style={{ flex: 1 }}>
                    {text(`Tag ${i + 1} value`, `tags.${t.key || i}`, (f) => f.tags[i]?.value ?? '', (f, v) => (f.tags[i].value = v), { mono: true })}
                  </div>
                  <button type="button" className="btn icon-btn" style={{ marginTop: 24 }} aria-label={`Remove tag ${t.key || i + 1}`} onClick={() => set((f) => f.tags.splice(i, 1))}>
                    <Icon name="x" />
                  </button>
                </div>
              ))}
              <div>
                <button type="button" className="btn btn-sm" onClick={() => set((f) => f.tags.push({ key: '', value: '' }))}>
                  <Icon name="plus" size={14} /> Add tag
                </button>
              </div>
            </fieldset>
          </Card>
          <Card title="Artifact">
            <div className="form-grid">
              <Field label="Format" issues={issuesAt('artifact.format')} id="f-artifact-format">
                {(p) => (
                  <select {...p} className="select" value={form.artifact.format} onChange={(e) => set((f) => (f.artifact.format = e.target.value), 'artifact.format')}>
                    {ARTIFACT_FORMATS.map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                )}
              </Field>
              {text('HF repo', 'artifact.hf_repo', (f) => f.artifact.hf_repo, (f, v) => (f.artifact.hf_repo = v), { mono: true, hint: 'owner/name, or <VERIFY>' })}
              {text('HF file', 'artifact.hf_file', (f) => f.artifact.hf_file, (f, v) => (f.artifact.hf_file = v), { mono: true })}
              {text('sha256', 'artifact.sha256', (f) => f.artifact.sha256, (f, v) => (f.artifact.sha256 = v), { mono: true, hint: 'Empty or 64 hex characters' })}
            </div>
          </Card>
          <Card title="Serving">
            <div className="form-grid">
              {text('Backend', 'serving.backend', (f) => f.serving.backend, (f, v) => (f.serving.backend = v), { mono: true, list: 'backend-options', hint: 'A registered backend; the server lists valid names on error.' })}
              {text('Engine', 'serving.engine', (f) => f.serving.engine, (f, v) => (f.serving.engine = v), { mono: true })}
              {text('Server model key', 'serving.server_model_key', (f) => f.serving.server_model_key, (f, v) => (f.serving.server_model_key = v), { mono: true })}
              {text('Endpoint', 'serving.endpoint', (f) => f.serving.endpoint, (f, v) => (f.serving.endpoint = v), { mono: true, hint: 'URL, or ${NAME_ENDPOINT:-http://…}', placeholder: 'http://127.0.0.1:1234/v1' })}
              {text('API key env var', 'serving.api_key_env', (f) => f.serving.api_key_env, (f, v) => (f.serving.api_key_env = v), { mono: true, hint: 'Name only. The value stays in your environment.' })}
              {text('Context length', 'serving.ctx_len', (f) => f.serving.ctx_len, (f, v) => (f.serving.ctx_len = v), { mono: true })}
              {text('Timeout (s)', 'serving.timeout_s', (f) => f.serving.timeout_s, (f, v) => (f.serving.timeout_s = v), { mono: true })}
            </div>
            <datalist id="backend-options">
              {backendOptions.map((b) => (
                <option key={b} value={b} />
              ))}
            </datalist>
          </Card>
          <Card title="Reasoning">
            <div className="form-grid">
              <label className="checkbox">
                <input type="checkbox" checked={form.reasoning.supports_thinking} onChange={(e) => set((f) => (f.reasoning.supports_thinking = e.target.checked), 'reasoning.supports_thinking')} />
                Supports thinking (on / off)
              </label>
              <span />
              {text('Toggle', 'reasoning.toggle', (f) => f.reasoning.toggle, (f, v) => (f.reasoning.toggle = v), { mono: true, list: 'toggle-options', hint: 'A registered reasoning toggle.' })}
              <Field label="Reasoning output" issues={issuesAt('reasoning.output')} id="f-reasoning-output">
                {(p) => (
                  <select {...p} className="select" value={form.reasoning.output} onChange={(e) => set((f) => (f.reasoning.output = e.target.value), 'reasoning.output')}>
                    {REASONING_OUTPUTS.map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                )}
              </Field>
              {(['on', 'off'] as const).map((side) => (
                <Field key={side} label={`Request fields when thinking ${side} (JSON)`} issues={issuesAt(`reasoning.${side}`)} id={`f-reasoning-${side}`}>
                  {(p) => (
                    <textarea
                      {...p}
                      className="textarea"
                      value={form.reasoning[side]}
                      onChange={(e) => set((f) => (f.reasoning[side] = e.target.value))}
                      onBlur={() => touch(`reasoning.${side}`)}
                      placeholder='{"chat_template_kwargs": {"enable_thinking": true}}'
                    />
                  )}
                </Field>
              ))}
            </div>
            <datalist id="toggle-options">
              {toggleOptions.map((b) => (
                <option key={b} value={b} />
              ))}
            </datalist>
          </Card>
          <Card title="Sampling" sub="Sent explicitly with every request; from the model card.">
            {samplingFields('sampling.default', 'sampling')}
            <label className="checkbox">
              <input
                type="checkbox"
                checked={form.thinking_off !== null}
                onChange={(e) => set((f) => (f.thinking_off = e.target.checked ? { ...f.sampling } : null))}
              />
              Separate sampling when thinking is off
            </label>
            {form.thinking_off ? samplingFields('sampling.thinking_off', 'thinking_off') : null}
          </Card>
          {unmapped.length || serverCurrent?.warnings?.length ? (
            <Card title="Problems" sub="From the server validation result">
              <ProblemsTable issues={unmapped} kind="error" />
              <ProblemsTable issues={serverCurrent?.warnings ?? []} kind="warning" />
            </Card>
          ) : null}
        </div>
        <div className="grid" style={{ alignContent: 'start' }}>
          <Card title="YAML preview" sub={`models/${form.id || '<id>'}.yaml · rendered from the form; the server validates it`}>
            <pre className="yaml-preview" aria-label="YAML preview" data-testid="yaml-preview">
              {yaml}
            </pre>
          </Card>
        </div>
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={blocking || pending !== null} aria-describedby={blocking ? 'save-why' : undefined}>
          <Icon name="check" /> {pending === 'save' ? 'Saving…' : 'Save & check'}
        </button>
        <button type="button" className="btn" onClick={() => void validate()} disabled={pending !== null}>
          {pending === 'validate' ? 'Validating…' : 'Validate'}
        </button>
        <Link className="btn btn-ghost" to={id ? `/models/${encodeURIComponent(id)}` : '/models'}>
          Cancel
        </Link>
        {blocking ? (
          <span id="save-why" className="t-small t-secondary">
            {serverCurrent && !serverCurrent.valid ? 'Fix the server errors to save.' : `Fix ${clientIssues.length} problem${clientIssues.length === 1 ? '' : 's'} to save.`}
          </span>
        ) : null}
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
