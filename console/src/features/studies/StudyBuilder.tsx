import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ApiError, call, client, type ValidationIssue, type ValidationResult } from '../../api/client';
import { modelServing, modelTags, toStudy, type ModelSummary } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, ErrorBanner, Field, ProblemsTable, SeriesSwatch, SkeletonCard, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { clientStudyIssues, fieldPath, issuesByField, issuesFor, type StudyForm } from '../../lib/validation';
import { toYaml } from '../../lib/yaml';
import { checkStatus } from '../models/ModelsList';
import { HARNESS_METRICS, formFromStudy, payloadFromStudy } from './studyForm';

const SECTIONS = ['Basics', 'Models & labels', 'Suites & options', 'Thinking modes', 'Seeds', 'Comparisons', 'Hypotheses', 'Score weights', 'Fairness', 'Review & validate'];
const SECTION_PATHS: string[][] = [
  ['name', 'title'],
  ['models'],
  ['suites', 'suite_options'],
  ['thinking_modes'],
  ['seeds'],
  ['comparisons'],
  ['hypotheses'],
  ['score_weights'],
  ['fairness'],
  [],
];

export function StudyBuilder() {
  const { name = '' } = useParams();
  usePageMeta([{ label: 'Studies', to: '/studies' }, { label: name }, { label: 'Builder' }]);
  const shell = useShellData();
  const toast = useToast();
  const [form, setForm] = useState<StudyForm | null>(null);
  const [savedJson, setSavedJson] = useState('');
  const [loadErr, setLoadErr] = useState<ApiError | null>(null);
  const [server, setServer] = useState<{ result: ValidationResult; forJson: string; source: string } | null>(null);
  const [pending, setPending] = useState<null | 'validate' | 'save'>(null);
  const [reqErr, setReqErr] = useState<ApiError | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [newSuite, setNewSuite] = useState('');
  const summaryRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    call(client.GET('/api/studies/{name}', { params: { path: { name } } })).then(
      (r) => {
        if (!alive) return;
        const f = formFromStudy(r.study);
        setForm(f);
        setSavedJson(JSON.stringify(payloadFromStudy(f)));
        setServer({ result: r.validation, forJson: JSON.stringify(payloadFromStudy(f)), source: `GET /api/studies/${name}` });
      },
      (e: ApiError) => alive && setLoadErr(e),
    );
    return () => {
      alive = false;
    };
  }, [name]);

  const models = useMemo(() => (shell.models ?? []) as ModelSummary[], [shell.models]);
  const payload = useMemo(() => (form ? payloadFromStudy(form) : null), [form]);
  const payloadJson = JSON.stringify(payload);
  const dirty = payloadJson !== savedJson;
  const yaml = useMemo(() => (payload ? toYaml(payload) : ''), [payload]);
  const client_ = useMemo(() => {
    if (!form) return { errors: [], warnings: [] };
    const ctxLen: Record<string, number> = {};
    const maxTokens: Record<string, number | null> = {};
    for (const m of models) {
      const s = modelServing(m);
      if (typeof s.ctx_len === 'number') ctxLen[m.id] = s.ctx_len;
      const samp = (m as { sampling?: { default?: { max_tokens?: number | null } } }).sampling;
      maxTokens[m.id] = samp?.default?.max_tokens ?? null;
    }
    return clientStudyIssues(form, { modelIds: models.map((m) => m.id), ctxLen, maxTokens });
  }, [form, models]);

  if (loadErr) return <ErrorBanner error={loadErr} onRetry={() => window.location.reload()} what={`Study ${name}`} />;
  if (!form) return <SkeletonCard rows={10} />;

  const serverCurrent = server && server.forJson === payloadJson ? server.result : null;
  const sMap = issuesByField(serverCurrent?.errors);
  const cMap = issuesByField(client_.errors);
  const at = (p: string, nested = false): ValidationIssue[] => {
    const s = issuesFor(sMap, p, nested);
    if (s.length) return s;
    return attempted || dirty ? issuesFor(cMap, p, nested) : [];
  };
  const blocking = (serverCurrent && !serverCurrent.valid) || client_.errors.length > 0;
  const errors = serverCurrent?.errors?.length ? serverCurrent.errors : attempted || dirty ? client_.errors : [];
  const warnings = serverCurrent?.warnings?.length ? serverCurrent.warnings : client_.warnings;

  const set = (fn: (f: StudyForm) => void) =>
    setForm((prev) => {
      const n = structuredClone(prev!);
      fn(n);
      return n;
    });

  const labels = form.models.map((m) => m.label).filter(Boolean);
  const knownSuites = [...new Set([...(shell.studies ?? []).flatMap((s) => toStudy(s).suites), ...form.suites])].sort();
  const metrics = [...HARNESS_METRICS, ...form.suites];

  const validate = async () => {
    setAttempted(true);
    setPending('validate');
    setReqErr(null);
    try {
      // The validate endpoint checks the saved study.yaml. Unsaved edits are checked on Save (PUT validates).
      const r = await call(client.POST('/api/studies/{name}/validate', { params: { path: { name } } }));
      setServer({ result: r, forJson: savedJson, source: `POST /api/studies/${name}/validate (saved file)` });
      if (dirty) toast('Validated the saved file. Save to have the server validate your edits.', 'warning');
      else toast(r.valid ? 'Study is valid' : `${r.errors?.length ?? 0} errors`, r.valid ? 'success' : 'danger');
      if (!r.valid) summaryRef.current?.focus();
    } catch (e) {
      setReqErr(e as ApiError);
    } finally {
      setPending(null);
    }
  };

  const save = async () => {
    setAttempted(true);
    if (client_.errors.length) {
      summaryRef.current?.focus();
      return;
    }
    setPending('save');
    setReqErr(null);
    try {
      const r = await call(client.PUT('/api/studies/{name}', { params: { path: { name } }, body: payload as Record<string, never> }));
      setSavedJson(payloadJson);
      setServer({ result: r.validation, forJson: payloadJson, source: `PUT /api/studies/${name}` });
      shell.refresh();
      toast(`Saved studies/${name}/study.yaml`);
    } catch (e) {
      const err = e as ApiError;
      if (err.validation) {
        setServer({ result: err.validation, forJson: payloadJson, source: `PUT /api/studies/${name}` });
        setTimeout(() => summaryRef.current?.focus(), 0);
      } else setReqErr(err);
    } finally {
      setPending(null);
    }
  };

  const sectionState = (i: number) => {
    const paths = SECTION_PATHS[i];
    if (!paths.length) return blocking ? 'fail' : 'pass';
    const bad = errors.some((e) => paths.some((p) => fieldPath(e.path) === p || fieldPath(e.path).startsWith(`${p}.`) || fieldPath(e.path).startsWith(`${p}[`)));
    return bad ? 'fail' : 'pass';
  };
  const statusLabel = blocking ? `Invalid · ${errors.length} error${errors.length === 1 ? '' : 's'}` : warnings.length ? `Valid · ${warnings.length} warning${warnings.length === 1 ? '' : 's'}` : 'Valid';

  return (
    <form
      className="grid"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <div className="page-head">
        <div>
          <h1 className="t-h1">{name}</h1>
          <span className="t-small t-secondary">
            studies/{name}/study.yaml · Save writes it through PUT /api/studies/{name}, which validates first{dirty ? ' · unsaved changes' : ''}
          </span>
        </div>
        <div className="row">
          <StatusBadge status={blocking ? 'invalid' : warnings.length ? 'warn' : 'valid'} label={statusLabel} />
          <button type="button" className="btn" onClick={() => void validate()} disabled={pending !== null}>
            <Icon name="check" /> {pending === 'validate' ? 'Validating…' : 'Validate'}
          </button>
          <button type="submit" className="btn btn-primary" disabled={blocking || pending !== null || !dirty} aria-describedby="save-why">
            <Icon name="download" /> {pending === 'save' ? 'Saving…' : 'Save study.yaml'}
          </button>
        </div>
      </div>
      <span id="save-why" className="sr-only">
        {blocking ? 'Save is disabled until validation errors are fixed.' : !dirty ? 'No unsaved changes.' : ''}
      </span>
      <div ref={summaryRef} tabIndex={-1}>
        {errors.length ? (
          <Banner tone="danger" title={`${errors.length} problem${errors.length === 1 ? '' : 's'} block saving`} role="alert">
            {serverCurrent ? `${server!.source} returned errors.` : 'Client checks found problems.'} Fix the fields marked below; see section 10 for the full list. Nothing was written.
          </Banner>
        ) : null}
      </div>
      {reqErr ? <ErrorBanner error={reqErr} what="Study request" /> : null}
      <div className="grid grid-side-main" style={{ gridTemplateColumns: '232px minmax(0, 1fr)' }}>
        <nav className="card" aria-label="Study builder sections" style={{ alignSelf: 'start', position: 'sticky', top: 72 }}>
          <div className="t-caption">Study builder</div>
          <ol className="plain-list" style={{ gap: 4 }}>
            {SECTIONS.map((s, i) => (
              <li key={s}>
                <a href={`#sec-${i + 1}`} className="nav-item" onClick={(e) => { e.preventDefault(); document.getElementById(`sec-${i + 1}`)?.scrollIntoView(); }}>
                  <Icon name={sectionState(i) === 'fail' ? 'xCircle' : 'checkCircle'} size={16} />
                  <span>
                    {i + 1}. {s}
                  </span>
                  <span className="sr-only">{sectionState(i) === 'fail' ? '(has errors)' : '(ok)'}</span>
                </a>
              </li>
            ))}
          </ol>
        </nav>
        <div className="grid">
          <Section n={1}>
            <div className="form-grid">
              <Field label="name" issues={at('name')} hint="Folder name; rename by duplicating" id="s-name">
                {(p) => <input {...p} className="input mono" value={form.name} disabled />}
              </Field>
              <Field label="title" issues={at('title')} hint="Shown in reports and charts" id="s-title">
                {(p) => <input {...p} className="input" value={form.title} onChange={(e) => set((f) => (f.title = e.target.value))} />}
              </Field>
            </div>
          </Section>

          <Section n={2} sub="Pick 2–8 model ids from the registry and give each a short label. Labels are free text and are used by comparisons and hypotheses.">
            {at('models').length ? <FieldErrors issues={at('models')} /> : null}
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Label</th>
                    <th scope="col">Model</th>
                    <th scope="col">Tags</th>
                    <th scope="col">Model check</th>
                    <th scope="col">
                      <span className="sr-only">Remove</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {form.models.map((m, i) => {
                    const ms = models.find((x) => x.id === m.model_id);
                    const labelIssues = [...at(`models[${i}].label`), ...at(`models[${i}]`)];
                    const modelIssues = at(`models.${m.label}`);
                    return (
                      <tr key={i}>
                        <td style={{ width: 120 }}>
                          <span className="row" style={{ flexWrap: 'nowrap' }}>
                            <SeriesSwatch index={i} />
                            <input
                              className="input mono"
                              aria-label={`Label for model ${i + 1}`}
                              aria-invalid={labelIssues.length > 0}
                              value={m.label}
                              onChange={(e) => set((f) => (f.models[i].label = e.target.value))}
                              style={{ width: 80 }}
                            />
                          </span>
                          <FieldErrors issues={labelIssues} />
                        </td>
                        <td>
                          <select
                            className="select"
                            aria-label={`Model for label ${m.label || i + 1}`}
                            aria-invalid={modelIssues.length > 0}
                            value={m.model_id}
                            onChange={(e) => set((f) => (f.models[i].model_id = e.target.value))}
                          >
                            {!ms ? <option value={m.model_id}>{m.model_id || '(pick a model)'} (not in registry)</option> : null}
                            {models.map((x) => (
                              <option key={x.id} value={x.id}>
                                {x.display_name} · {x.id}
                              </option>
                            ))}
                          </select>
                          <FieldErrors issues={modelIssues} />
                        </td>
                        <td>
                          <span className="row" style={{ gap: 4 }}>
                            {ms
                              ? Object.values(modelTags(ms))
                                  .slice(0, 3)
                                  .map((v) => (
                                    <span key={v} className="tag">
                                      {v}
                                    </span>
                                  ))
                              : null}
                          </span>
                        </td>
                        <td>{ms ? <StatusBadge status={checkStatus(ms)} /> : <StatusBadge status="fail" label="Missing" />}</td>
                        <td>
                          <button type="button" className="btn icon-btn" aria-label={`Remove ${m.label || `model ${i + 1}`}`} onClick={() => set((f) => f.models.splice(i, 1))}>
                            <Icon name="x" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="row">
              <button
                type="button"
                className="btn"
                disabled={form.models.length >= 8 || models.length === 0}
                onClick={() =>
                  set((f) => {
                    const used = new Set(f.models.map((m) => m.label));
                    let k = f.models.length + 1;
                    while (used.has(`M${k}`)) k++;
                    f.models.push({ label: `M${k}`, model_id: models.find((x) => !f.models.some((m) => m.model_id === x.id))?.id ?? models[0]?.id ?? '' });
                  })
                }
              >
                <Icon name="plus" /> Add model
              </button>
              <span className="t-small t-secondary">
                {form.models.length} of 8 slots used · series colors follow label order
              </span>
            </div>
          </Section>

          <Section n={3} sub="Tasks per seed and suite options. Totals per model × mode = tasks × public seeds.">
            <FieldErrors issues={at('suites', true)} />
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Suite</th>
                    <th scope="col">Tasks per seed (n_tasks)</th>
                    <th scope="col">Other options (JSON)</th>
                  </tr>
                </thead>
                <tbody>
                  {knownSuites.map((s) => {
                    const on = form.suites.includes(s);
                    const opts = form.suite_options[s] ?? {};
                    const { n_tasks, ...rest } = opts as { n_tasks?: unknown } & Record<string, unknown>;
                    return (
                      <tr key={s}>
                        <td>
                          <label className="checkbox">
                            <input
                              type="checkbox"
                              checked={on}
                              onChange={(e) => set((f) => (f.suites = e.target.checked ? [...f.suites, s] : f.suites.filter((x) => x !== s)))}
                            />
                            <code>{s}</code>
                          </label>
                        </td>
                        <td>
                          <input
                            className="input mono"
                            style={{ width: 120 }}
                            aria-label={`Tasks per seed for ${s}`}
                            disabled={!on}
                            value={n_tasks === undefined ? '' : String(n_tasks)}
                            placeholder="suite default"
                            onChange={(e) =>
                              set((f) => {
                                const o = { ...(f.suite_options[s] ?? {}) };
                                if (e.target.value === '') delete o.n_tasks;
                                else o.n_tasks = /^\d+$/.test(e.target.value) ? Number(e.target.value) : e.target.value;
                                f.suite_options[s] = o;
                              })
                            }
                          />
                        </td>
                        <td>
                          <JsonInput
                            label={`Options for ${s}`}
                            disabled={!on}
                            value={rest}
                            issues={at(`suite_options.${s}`, true)}
                            onChange={(v) =>
                              set((f) => {
                                f.suite_options[s] = { ...(n_tasks !== undefined ? { n_tasks } : {}), ...v };
                              })
                            }
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="row">
              <input className="input mono" style={{ width: 220 }} aria-label="Add a suite by name" placeholder="registered suite name" value={newSuite} onChange={(e) => setNewSuite(e.target.value)} />
              <button
                type="button"
                className="btn"
                disabled={!newSuite.trim()}
                onClick={() => {
                  set((f) => {
                    if (!f.suites.includes(newSuite.trim())) f.suites.push(newSuite.trim());
                  });
                  setNewSuite('');
                }}
              >
                <Icon name="plus" /> Add suite
              </button>
              <span className="t-small t-secondary">The server rejects suites that are not registered (unknown_suite).</span>
            </div>
            <p className="t-small t-secondary" style={{ margin: 0 }}>
              S3 validation: max(lengths) + max_tokens_budget ≤ min(ctx_len) of the study's models, unless allow_overflow: true (warning).
            </p>
          </Section>

          <div className="grid grid-2 stack-md">
            <Section n={4} sub="Modes a model does not support are skipped and logged (reasoning.supports_thinking).">
              <FieldErrors issues={at('thinking_modes', true)} />
              <div className="row" role="group" aria-label="Thinking modes">
                {(['on', 'off'] as const).map((m) => (
                  <label key={m} className="checkbox">
                    <input
                      type="checkbox"
                      checked={form.thinking_modes.includes(m)}
                      onChange={(e) => set((f) => (f.thinking_modes = e.target.checked ? [...f.thinking_modes, m] : f.thinking_modes.filter((x) => x !== m)))}
                    />
                    {m}
                  </label>
                ))}
              </div>
              <ul className="plain-list t-small" aria-label="Skipped modes">
                {form.models.map((m) => {
                  const ms = models.find((x) => x.id === m.model_id) as (ModelSummary & { reasoning?: { supports_thinking?: boolean } }) | undefined;
                  const skipOn = form.thinking_modes.includes('on') && ms?.reasoning?.supports_thinking === false;
                  return (
                    <li key={m.label}>
                      <code>{m.label}</code> {skipOn ? <StatusBadge status="skipped" label="thinking on skipped (not supported)" /> : <span className="t-secondary">runs {form.thinking_modes.join('/') || 'no modes'}</span>}
                    </li>
                  );
                })}
              </ul>
            </Section>
            <Section n={5}>
              <Field label="public seeds" issues={at('seeds.public', true)} hint="Comma-separated integers. At least 1; 3 or more recommended." id="s-seeds">
                {(p) => <input {...p} className="input mono" value={form.seeds.public} onChange={(e) => set((f) => (f.seeds.public = e.target.value))} />}
              </Field>
              <Field label="private_env" issues={at('seeds.private_env')} hint="Env var name. Values are never shown, logged or committed." id="s-private">
                {(p) => <input {...p} className="input mono" value={form.seeds.private_env} placeholder="(none)" onChange={(e) => set((f) => (f.seeds.private_env = e.target.value))} />}
              </Field>
              {form.seeds.private_env ? <PrivateEnvStatus name={form.seeds.private_env} /> : null}
            </Section>
          </div>

          <Section n={6} sub="Each comparison is one view on the Comparisons page: paired differences with CIs.">
            {form.comparisons.map((c, i) => {
              const iss = at(`comparisons[${i}]`, true);
              return (
                <div key={i} className="form-grid-4" style={{ alignItems: 'end' }}>
                  <Field label="id" id={`c-${i}-id`}>
                    {(p) => <input {...p} className="input mono" value={c.id} onChange={(e) => set((f) => (f.comparisons[i].id = e.target.value))} />}
                  </Field>
                  <Field label="a" id={`c-${i}-a`} issues={at(`comparisons[${i}].a`)}>
                    {(p) => <LabelSelect {...p} labels={labels} value={c.a} onChange={(v) => set((f) => (f.comparisons[i].a = v))} />}
                  </Field>
                  <Field label="b" id={`c-${i}-b`} issues={at(`comparisons[${i}].b`)}>
                    {(p) => <LabelSelect {...p} labels={labels} value={c.b} onChange={(v) => set((f) => (f.comparisons[i].b = v))} />}
                  </Field>
                  <div className="row" style={{ flexWrap: 'nowrap' }}>
                    <Field label="question" id={`c-${i}-q`}>
                      {(p) => <input {...p} className="input" value={c.question} onChange={(e) => set((f) => (f.comparisons[i].question = e.target.value))} />}
                    </Field>
                    <button type="button" className="btn icon-btn" style={{ marginTop: 24 }} aria-label={`Remove comparison ${c.id}`} onClick={() => set((f) => f.comparisons.splice(i, 1))}>
                      <Icon name="x" />
                    </button>
                  </div>
                  {iss.filter((x) => fieldPath(x.path) === `comparisons[${i}]`).length ? (
                    <div style={{ gridColumn: '1 / -1' }}>
                      <FieldErrors issues={iss.filter((x) => fieldPath(x.path) === `comparisons[${i}]`)} />
                    </div>
                  ) : null}
                </div>
              );
            })}
            <div>
              <button
                type="button"
                className="btn"
                onClick={() => set((f) => f.comparisons.push({ id: `C${f.comparisons.length + 1}`, a: labels[0] ?? '', b: labels[1] ?? '', question: '' }))}
              >
                <Icon name="plus" /> Add comparison
              </button>
            </div>
          </Section>

          <Section n={7} sub="Text, plus an optional check: metric, compare [a, b], expect >= | <= | > | < | ratio>=N. Without a check the hypothesis is reported as text only.">
            {form.hypotheses.map((h, i) => (
              <div key={i} className="card" style={{ background: 'var(--color-bg-surface)' }}>
                <div className="row" style={{ flexWrap: 'nowrap', alignItems: 'end' }}>
                  <Field label="id" id={`h-${i}-id`}>
                    {(p) => <input {...p} className="input mono" style={{ width: 80 }} value={h.id} onChange={(e) => set((f) => (f.hypotheses[i].id = e.target.value))} />}
                  </Field>
                  <div style={{ flex: 1 }}>
                    <Field label="text" id={`h-${i}-text`} issues={at(`hypotheses[${i}].text`)}>
                      {(p) => <input {...p} className="input" value={h.text} onChange={(e) => set((f) => (f.hypotheses[i].text = e.target.value))} />}
                    </Field>
                  </div>
                  <button type="button" className="btn icon-btn" aria-label={`Remove hypothesis ${h.id}`} onClick={() => set((f) => f.hypotheses.splice(i, 1))}>
                    <Icon name="x" />
                  </button>
                </div>
                <label className="checkbox">
                  <input type="checkbox" checked={h.hasCheck} onChange={(e) => set((f) => (f.hypotheses[i].hasCheck = e.target.checked))} />
                  Automatic check
                </label>
                {h.hasCheck ? (
                  <div className="form-grid-4">
                    <Field label="metric" id={`h-${i}-metric`} issues={at(`hypotheses[${i}].check.metric`)}>
                      {(p) => (
                        <select {...p} className="select mono" value={h.metric} onChange={(e) => set((f) => (f.hypotheses[i].metric = e.target.value))}>
                          {!metrics.includes(h.metric) ? <option value={h.metric}>{h.metric}</option> : null}
                          {metrics.map((m) => (
                            <option key={m}>{m}</option>
                          ))}
                        </select>
                      )}
                    </Field>
                    <Field label="compare a" id={`h-${i}-a`} issues={at(`hypotheses[${i}].check.compare[0]`)}>
                      {(p) => <LabelSelect {...p} labels={labels} value={h.a} onChange={(v) => set((f) => (f.hypotheses[i].a = v))} />}
                    </Field>
                    <Field label="compare b" id={`h-${i}-b`} issues={at(`hypotheses[${i}].check.compare[1]`)}>
                      {(p) => <LabelSelect {...p} labels={labels} value={h.b} onChange={(v) => set((f) => (f.hypotheses[i].b = v))} />}
                    </Field>
                    <Field label="expect" id={`h-${i}-expect`} issues={at(`hypotheses[${i}].check.expect`)} hint=">=, <=, >, < or ratio>=N">
                      {(p) => <input {...p} className="input mono" value={h.expect} onChange={(e) => set((f) => (f.hypotheses[i].expect = e.target.value))} />}
                    </Field>
                  </div>
                ) : (
                  <StatusBadge status="text_only" />
                )}
              </div>
            ))}
            <div>
              <button
                type="button"
                className="btn"
                onClick={() => set((f) => f.hypotheses.push({ id: `H${f.hypotheses.length + 1}`, text: '', hasCheck: false, metric: 'crucible_score', a: labels[0] ?? '', b: labels[1] ?? '', expect: '>=' }))}
              >
                <Icon name="plus" /> Add hypothesis
              </button>
            </div>
          </Section>

          <div className="grid grid-2 stack-md">
            <Section n={8} sub="Crucible Score = weighted mean of quality-suite scores. Efficiency suites are always reported separately.">
              <FieldErrors issues={at('score_weights', true).filter((x) => fieldPath(x.path) === 'score_weights')} />
              <div className="row" role="radiogroup" aria-label="Score weights">
                <label className="checkbox">
                  <input type="radio" name="sw" checked={form.score_weights === 'default'} onChange={() => set((f) => (f.score_weights = 'default'))} />
                  default (equal)
                </label>
                <label className="checkbox">
                  <input
                    type="radio"
                    name="sw"
                    checked={form.score_weights !== 'default'}
                    onChange={() => set((f) => (f.score_weights = Object.fromEntries(f.suites.filter((s) => !s.startsWith('s6')).map((s) => [s, '1']))))}
                  />
                  custom
                </label>
              </div>
              {form.score_weights !== 'default'
                ? Object.entries(form.score_weights).map(([k, v]) => (
                    <Field key={k} label={k} id={`w-${k}`} issues={at(`score_weights.${k}`)}>
                      {(p) => (
                        <input
                          {...p}
                          className="input mono"
                          value={v}
                          onChange={(e) =>
                            set((f) => {
                              (f.score_weights as Record<string, string>)[k] = e.target.value;
                            })
                          }
                        />
                      )}
                    </Field>
                  ))
                : null}
            </Section>
            <Section n={9} sub="Speed comparisons are refused across engine versions when required.">
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={form.fairness.same_engine_required}
                  onChange={(e) => set((f) => (f.fairness.same_engine_required = e.target.checked))}
                />
                same_engine_required
              </label>
            </Section>
          </div>

          <Section n={10} sub="YAML rendered from the form (sent as the PUT body) and the problems list from the last server validation.">
            <div className="grid grid-2 stack-md">
              <pre className="yaml-preview" aria-label="Study YAML preview" data-testid="yaml-preview">
                {yaml}
              </pre>
              <div className="grid" style={{ alignContent: 'start' }}>
                {errors.length === 0 && warnings.length === 0 ? (
                  <Banner tone="success" title="No problems">
                    {serverCurrent ? `${server!.source}: valid.` : 'Client checks pass; Save validates on the server.'}
                  </Banner>
                ) : null}
                <ProblemsTable issues={errors} kind="error" />
                <ProblemsTable issues={warnings} kind="warning" />
              </div>
            </div>
            <div className="row">
              <Link className="btn" to={`/runs/new?study=${encodeURIComponent(name)}`} aria-disabled={blocking || dirty} onClick={(e) => (blocking || dirty) && e.preventDefault()}>
                <Icon name="play" /> Launch a run
              </Link>
              {dirty ? <span className="t-small t-secondary">Save first to launch.</span> : null}
            </div>
          </Section>
        </div>
      </div>
    </form>
  );
}

function Section({ n, sub, children }: { n: number; sub?: string; children: React.ReactNode }) {
  return (
    <section className="card" id={`sec-${n}`} aria-labelledby={`sec-${n}-h`}>
      <div className="card-head">
        <div>
          <h2 className="t-h3" id={`sec-${n}-h`}>
            {n}. {SECTIONS[n - 1]}
          </h2>
          {sub ? <div className="t-small t-secondary">{sub}</div> : null}
        </div>
      </div>
      {children}
    </section>
  );
}

function FieldErrors({ issues }: { issues: ValidationIssue[] }) {
  if (!issues.length) return null;
  return (
    <div className="field">
      <div className="error">
        <Icon name="xCircle" size={14} />
        <span>{issues.map((i) => i.message).join('; ')}</span>
      </div>
    </div>
  );
}

function LabelSelect({ labels, value, onChange, ...p }: { labels: string[]; value: string; onChange: (v: string) => void; id: string; 'aria-invalid': boolean; 'aria-describedby'?: string }) {
  return (
    <select {...p} className="select mono" value={value} onChange={(e) => onChange(e.target.value)}>
      {!labels.includes(value) ? <option value={value}>{value || '(pick)'}</option> : null}
      {labels.map((l) => (
        <option key={l}>{l}</option>
      ))}
    </select>
  );
}

function JsonInput({ label, value, onChange, disabled, issues }: { label: string; value: Record<string, unknown>; onChange: (v: Record<string, unknown>) => void; disabled?: boolean; issues: ValidationIssue[] }) {
  const [text, setText] = useState(Object.keys(value).length ? JSON.stringify(value) : '');
  const [bad, setBad] = useState(false);
  return (
    <div className="field">
      <input
        className="input mono"
        aria-label={label}
        aria-invalid={bad || issues.length > 0}
        disabled={disabled}
        value={text}
        placeholder="{}"
        onChange={(e) => {
          setText(e.target.value);
          try {
            const v: unknown = e.target.value.trim() ? JSON.parse(e.target.value) : {};
            if (!v || typeof v !== 'object' || Array.isArray(v)) throw new Error('obj');
            setBad(false);
            onChange(v as Record<string, unknown>);
          } catch {
            setBad(true);
          }
        }}
      />
      {bad ? <div className="error">Must be a JSON object</div> : null}
      <FieldErrors issues={issues} />
    </div>
  );
}

function PrivateEnvStatus({ name }: { name: string }) {
  const { env } = useShellData();
  const v = env?.env_vars?.find((e) => e.name === name);
  if (!v) return <span className="t-small t-secondary">Status appears after saving (from GET /api/env).</span>;
  return <StatusBadge status={v.is_set ? 'set' : 'notset'} label={v.is_set ? 'Set · values hidden' : 'Not set'} />;
}
