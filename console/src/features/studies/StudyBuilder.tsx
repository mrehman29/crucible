import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, type ValidationIssue, type ValidationResult } from '../../api/client';
import { modelServing, modelTags, toStudy, type ModelSummary } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Dialog, ErrorBanner, Field, SkeletonCard, StatusBadge, useToast } from '../../components/ui';
import { Icon, type IconName } from '../../components/Icon';
import { clientStudyIssues, fieldPath, issuesByField, issuesFor, parseSeeds, type StudyForm } from '../../lib/validation';
import { toYaml } from '../../lib/yaml';
import { fmtInt } from '../../lib/format';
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
const EXPECTS = ['>=', '<=', '>', '<', 'ratio>=2'];
/** Sections 1–5 set the study up; 6–10 define its analysis. Each half is one page of the builder. */
type Part = 'setup' | 'analysis';
const partOf = (i: number): Part => (i < 5 ? 'setup' : 'analysis');

/** One registered suite as the server describes it (proposed: GET /api/studies/{name} → suite_catalog). */
type SuiteInfo = { what?: string; n_tasks?: number; unit?: string; extra?: string; grading?: string; measured?: boolean };
type Issue = ValidationIssue & { hint?: string; detail?: string };

const inPaths = (issue: ValidationIssue, paths: string[]) => {
  const fp = fieldPath(issue.path);
  return paths.some((p) => fp === p || fp.startsWith(`${p}.`) || fp.startsWith(`${p}[`));
};

export function StudyBuilder() {
  const { name = '' } = useParams();
  const [sp, setSp] = useSearchParams();
  usePageMeta([{ label: 'Studies', to: '/studies' }, { label: name }]);
  const shell = useShellData();
  const toast = useToast();
  const [form, setForm] = useState<StudyForm | null>(null);
  const [catalog, setCatalog] = useState<Record<string, SuiteInfo>>({});
  const [savedJson, setSavedJson] = useState('');
  const [loadErr, setLoadErr] = useState<ApiError | null>(null);
  const [server, setServer] = useState<{ result: ValidationResult; forJson: string; source: string } | null>(null);
  const [pending, setPending] = useState<null | 'validate' | 'save'>(null);
  const [reqErr, setReqErr] = useState<ApiError | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [problemsView, setProblemsView] = useState(false);
  const [focus, setFocus] = useState(0);
  const [optionsFor, setOptionsFor] = useState<string | null>(null);
  const [showAllHyp, setShowAllHyp] = useState(false);
  const part: Part = sp.get('part') === 'analysis' ? 'analysis' : 'setup';
  const [visited, setVisited] = useState<Set<Part>>(new Set([part]));
  const summaryRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    call(client.GET('/api/studies/{name}', { params: { path: { name } } })).then(
      (r) => {
        if (!alive) return;
        const f = formFromStudy(r.study);
        setForm(f);
        const cat = (r as { suite_catalog?: Record<string, SuiteInfo> }).suite_catalog;
        if (cat && typeof cat === 'object') setCatalog(cat);
        setSavedJson(JSON.stringify(payloadFromStudy(f)));
        if (r.validation) setServer({ result: r.validation, forJson: JSON.stringify(payloadFromStudy(f)), source: `GET /api/studies/${name}` });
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
  const yamlLines = useMemo(() => (payload ? previewYaml(payload) : []), [payload]);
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
  const errors = (serverCurrent?.errors?.length ? serverCurrent.errors : attempted || dirty ? client_.errors : []) as Issue[];
  const warnings = (serverCurrent?.warnings?.length ? serverCurrent.warnings : client_.warnings) as Issue[];

  const set = (fn: (f: StudyForm) => void) =>
    setForm((prev) => {
      const n = structuredClone(prev!);
      fn(n);
      return n;
    });

  const labels = form.models.map((m) => m.label).filter(Boolean);
  const knownSuites = [...new Set([...Object.keys(catalog), ...(shell.studies ?? []).flatMap((s) => toStudy(s).suites), ...form.suites])].sort();
  const metrics = [...HARNESS_METRICS, ...form.suites];
  const seeds = parseSeeds(form.seeds.public) ?? [];

  const goPart = (p: Part, section?: number) => {
    setVisited((v) => new Set(v).add(p));
    if (p !== part) {
      const n = new URLSearchParams(sp);
      if (p === 'analysis') n.set('part', 'analysis');
      else n.delete('part');
      setSp(n, { replace: true });
      window.scrollTo(0, 0);
      // The first section of a page is already at the top.
      if (section !== undefined && section !== (p === 'setup' ? 0 : 5)) setTimeout(() => document.getElementById(`sec-${section + 1}`)?.scrollIntoView(), 0);
    } else if (section !== undefined) document.getElementById(`sec-${section + 1}`)?.scrollIntoView();
  };

  const validate = async () => {
    setAttempted(true);
    setPending('validate');
    setReqErr(null);
    try {
      // The validate endpoint checks the saved study.yaml. Unsaved edits are checked on Save (PUT validates).
      const r = await call(client.POST('/api/studies/{name}/validate', { params: { path: { name } } }));
      setServer({ result: r, forJson: savedJson, source: `POST /api/studies/${name}/validate` });
      if (dirty) toast('Validated the saved file. Save to have the server validate your edits.', 'warning');
      if (!r.valid) {
        setFocus(0);
        setProblemsView(true);
        setTimeout(() => summaryRef.current?.focus(), 0);
      } else if (!dirty) toast(r.warnings?.length ? `Valid · ${r.warnings.length} warning${r.warnings.length === 1 ? '' : 's'}` : 'Study is valid', 'success');
    } catch (e) {
      setReqErr(e as ApiError);
    } finally {
      setPending(null);
    }
  };

  const save = async () => {
    setAttempted(true);
    if (client_.errors.length) {
      setProblemsView(true);
      setTimeout(() => summaryRef.current?.focus(), 0);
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
        setProblemsView(true);
        setTimeout(() => summaryRef.current?.focus(), 0);
      } else setReqErr(err);
    } finally {
      setPending(null);
    }
  };

  const sectionIcon = (i: number): { icon: IconName; label: string; tone: string } => {
    if (!visited.has(partOf(i))) return { icon: 'dot', label: 'not reviewed yet', tone: 'muted' };
    if (i === 9) return blocking ? { icon: 'xCircle', label: 'has errors', tone: 'danger' } : warnings.length ? { icon: 'alert', label: 'has warnings', tone: 'warning' } : { icon: 'checkCircle', label: 'ok', tone: 'success' };
    return errors.some((e) => inPaths(e, SECTION_PATHS[i])) ? { icon: 'xCircle', label: 'has errors', tone: 'danger' } : { icon: 'checkCircle', label: 'ok', tone: 'success' };
  };
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;
  const statusLabel = blocking ? `Invalid · ${plural(errors.length, 'error')}` : warnings.length ? `Valid · ${plural(warnings.length, 'warning')}` : 'Valid';
  const allIssues: (Issue & { level: 'error' | 'warning' })[] = [...errors.map((e) => ({ ...e, level: 'error' as const })), ...warnings.map((w) => ({ ...w, level: 'warning' as const }))];

  /* ---------- Problems view (ST14): shown after Validate or Save reports errors ---------- */
  if (problemsView && errors.length) {
    const target = errors[Math.min(focus, errors.length - 1)];
    const cm = /^comparisons\[(\d+)\]/.exec(fieldPath(target.path));
    const ci = cm ? Number(cm[1]) : -1;
    const c = ci >= 0 ? form.comparisons[ci] : null;
    const sectionOf = (e: ValidationIssue) => Math.max(0, SECTION_PATHS.findIndex((ps) => ps.length && inPaths(e, ps)));
    const issueText = (list: ValidationIssue[]) => (list as Issue[]).map((x) => ({ ...x, message: x.hint ?? x.message }));
    return (
      <div className="grid">
        <div ref={summaryRef} tabIndex={-1}>
          <Banner tone="danger" title={`study.yaml has ${plural(errors.length, 'error')}${warnings.length ? ` and ${plural(warnings.length, 'warning')}` : ''}`} role="alert">
            {server?.source ?? `POST /api/studies/${name}/validate`} (proposed). Fix errors to save; warnings can be saved.
          </Banner>
        </div>
        {reqErr ? <ErrorBanner error={reqErr} what="Study request" /> : null}
        <section className="card" aria-labelledby="problems-h">
          <div className="card-head">
            <div>
              <h2 className="t-h3" id="problems-h">
                Problems
              </h2>
              <div className="t-small t-secondary">Click a row to jump to the field</div>
            </div>
            <button type="button" className="btn btn-ghost" onClick={() => setProblemsView(false)}>
              Back to builder
            </button>
          </div>
          <div className="table-wrap">
            <table className="data fixed problems-table">
              <caption className="sr-only">Validation problems</caption>
              <colgroup>
                <col style={{ width: 120 }} />
                <col style={{ width: 300 }} />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Level</th>
                  <th scope="col">Field path</th>
                  <th scope="col">Message</th>
                </tr>
              </thead>
              <tbody>
                {allIssues.map((p, i) => (
                  <tr key={i} className="clickable">
                    <td>{p.level === 'error' ? <StatusBadge status="fail" label="Error" /> : <StatusBadge status="warning" tone="warning" icon="alert" label="Warning" />}</td>
                    <td className="mono">
                      <button
                        type="button"
                        className="link-button mono"
                        onClick={() => {
                          if (p.level === 'error' && /^comparisons\[/.test(fieldPath(p.path))) setFocus(errors.indexOf(p as Issue) >= 0 ? i : 0);
                          else {
                            setProblemsView(false);
                            goPart(partOf(sectionOf(p)), sectionOf(p));
                          }
                        }}
                      >
                        {fieldPath(p.path)}
                      </button>
                    </td>
                    <td>{p.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        {c ? (
          <section className="card" aria-labelledby="focus-h">
            <div className="card-head">
              <div>
                <h2 className="t-h3" id="focus-h">
                  Comparisons
                </h2>
                <div className="t-small t-secondary">A – B pairs</div>
              </div>
            </div>
            <div className="form-grid">
              <Field label={`${c.id} · A`} id={`fc-${ci}-a`} issues={issueText(at(`comparisons[${ci}].a`))}>
                {(p) => <LabelSelect {...p} labels={labels} value={c.a} onChange={(v) => set((f) => (f.comparisons[ci].a = v))} />}
              </Field>
              <Field label={`${c.id} · B`} id={`fc-${ci}-b`} issues={issueText(at(`comparisons[${ci}].b`))}>
                {(p) => <LabelSelect {...p} labels={labels} value={c.b} onChange={(v) => set((f) => (f.comparisons[ci].b = v))} />}
              </Field>
            </div>
          </section>
        ) : null}
      </div>
    );
  }

  /* ---------- Section bodies ---------- */
  const totals = (() => {
    let graded = 0;
    let measured = 0;
    for (const s of form.suites) {
      const info = catalog[s];
      const n = Number(form.suite_options[s]?.n_tasks ?? info?.n_tasks);
      if (!Number.isFinite(n)) return null;
      if (info?.measured) measured += n * seeds.length;
      else graded += n * seeds.length;
    }
    return { graded, measured, total: graded + measured, study: (graded + measured) * form.models.length * Math.max(1, form.thinking_modes.length) };
  })();

  const setup = (
    <>
      <Section n={1}>
        <div className="basics-row">
          <Field label="name" issues={at('name')} hint="Folder name; rename by duplicating" id="s-name">
            {(p) => <input {...p} className="input mono" value={form.name} disabled />}
          </Field>
          <Field label="title" issues={at('title')} hint="Shown in reports and charts" id="s-title">
            {(p) => <input {...p} className="input mono" value={form.title} onChange={(e) => set((f) => (f.title = e.target.value))} />}
          </Field>
        </div>
      </Section>

      <Section n={2} sub="Pick 2–8 model ids from the registry and give each a short label. Labels are free text (M1, A, base…) and are used by comparisons and hypotheses.">
        {at('models').length ? <FieldErrors issues={at('models')} /> : null}
        <div className="table-wrap">
          <table className="data fixed builder-models">
            <caption className="sr-only">Models and labels</caption>
            <colgroup>
              <col style={{ width: 90 }} />
              <col style={{ width: 340 }} />
              <col />
              <col style={{ width: 150 }} />
              <col style={{ width: 56 }} />
            </colgroup>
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
                const tags = ms ? modelTags(ms) : {};
                return (
                  <tr key={i}>
                    <td>
                      <input
                        className="input mono label-input"
                        aria-label={`Label for model ${i + 1}`}
                        aria-invalid={labelIssues.length > 0}
                        value={m.label}
                        style={{ width: `calc(${Math.max(2, m.label.length)}ch + 18px)` }}
                        onChange={(e) => set((f) => (f.models[i].label = e.target.value))}
                      />
                      <FieldErrors issues={labelIssues} />
                    </td>
                    <td>
                      {ms ? (
                        <>
                          <span className="model-name">{ms.display_name}</span>
                          <span className="mono t-secondary model-id">{ms.id}</span>
                        </>
                      ) : (
                        <select
                          className="select"
                          aria-label={`Model for label ${m.label || i + 1}`}
                          aria-invalid={modelIssues.length > 0}
                          value={m.model_id}
                          onChange={(e) => set((f) => (f.models[i].model_id = e.target.value))}
                        >
                          <option value={m.model_id}>{m.model_id ? `${m.model_id} (not in registry)` : '(pick a model)'}</option>
                          {models.map((x) => (
                            <option key={x.id} value={x.id}>
                              {x.display_name} · {x.id}
                            </option>
                          ))}
                        </select>
                      )}
                      <FieldErrors issues={modelIssues} />
                    </td>
                    <td>
                      <span className="tag-row">
                        {[tags.family, tags.arch, tags.quant].filter(Boolean).map((v) => (
                          <span key={v} className="tag">
                            {v}
                          </span>
                        ))}
                      </span>
                    </td>
                    <td>{ms ? <StatusBadge status={checkStatus(ms)} label={checkStatus(ms) === 'passed' ? 'Check passed' : undefined} /> : <StatusBadge status="fail" label="Missing" />}</td>
                    <td>
                      <button type="button" className="icon-plain" aria-label={`Remove ${m.label || `model ${i + 1}`}`} onClick={() => set((f) => f.models.splice(i, 1))}>
                        <Icon name="trash" />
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
                f.models.push({ label: `M${k}`, model_id: '' });
              })
            }
          >
            <Icon name="plus" /> Add model
          </button>
          <span className="t-small t-secondary">
            {form.models.length} of 8 slots used · series colors follow label order{form.models[0]?.label ? ` (${form.models[0].label} → series 1)` : ''}
          </span>
        </div>
      </Section>

      <Section n={3} sub="Tasks per seed. Totals per model × thinking mode = tasks × public seeds.">
        <FieldErrors issues={at('suites', true)} />
        <div className="table-wrap">
          <table className="data fixed builder-suites">
            <caption className="sr-only">Suites and options</caption>
            <colgroup>
              <col style={{ width: 170 }} />
              <col style={{ width: 230 }} />
              <col style={{ width: 206 }} />
              <col />
              <col style={{ width: 100 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Suite</th>
                <th scope="col">What it tests</th>
                <th scope="col">Options</th>
                <th scope="col">Grading</th>
                <th scope="col">
                  <span className="sr-only">Edit options</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {knownSuites.map((s) => {
                const on = form.suites.includes(s);
                const info = catalog[s] ?? {};
                const opts = form.suite_options[s] ?? {};
                const n = opts.n_tasks ?? info.n_tasks;
                const lengths = Array.isArray(opts.lengths) ? opts.lengths.map((x) => `${Math.round(Number(x) / 1024)}k`).join(' ') : info.extra;
                const optIssues = at(`suite_options.${s}`, true).length + at(`suites.${s}`, true).length;
                return (
                  <tr key={s}>
                    <td>
                      <label className="checkbox">
                        <input
                          type="checkbox"
                          checked={on}
                          onChange={(e) => set((f) => (f.suites = e.target.checked ? [...f.suites, s] : f.suites.filter((x) => x !== s)))}
                        />
                        {s}
                      </label>
                    </td>
                    <td className="ellipsis">{info.what ?? '—'}</td>
                    <td className="ellipsis">{n !== undefined ? `${String(n)} ${info.unit ? `${info.unit} ` : ''}/ seed${lengths ? ` · ${lengths}` : ''}` : 'suite default'}</td>
                    <td className="ellipsis">{info.grading ?? '—'}</td>
                    <td>
                      <button type="button" className="btn btn-ghost btn-options" disabled={!on} onClick={() => setOptionsFor(s)} aria-label={`Options for ${s}`}>
                        <Icon name="edit" /> Options
                        {optIssues ? <span className="sr-only"> (has problems)</span> : null}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {totals ? (
          <p className="t-small t-secondary" style={{ margin: 0 }}>
            Total per model × mode: {fmtInt(totals.total)} tasks ({fmtInt(totals.graded)} graded{totals.measured ? ` + ${fmtInt(totals.measured)} S6 measurements` : ''}) · whole study: {fmtInt(totals.study)}
          </p>
        ) : null}
        <p className="t-small t-secondary" style={{ margin: 0 }}>
          S3 validation: max(lengths) + max_tokens &lt;= min(ctx_len)
        </p>
      </Section>

      <div className="builder-pair">
        <Section n={4} sub="Modes a model does not support are skipped and logged (ModelSpec.reasoning.supports_thinking).">
          <FieldErrors issues={at('thinking_modes', true)} />
          <div className="row modes-row" role="group" aria-label="Thinking modes">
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
          <p className="t-small t-secondary" style={{ margin: 0 }} aria-label="Modes per model">
            {form.models
              .map((m) => {
                const ms = models.find((x) => x.id === m.model_id) as (ModelSummary & { reasoning?: { supports_thinking?: boolean } }) | undefined;
                const runs = form.thinking_modes.filter((mode) => !(mode === 'on' && ms?.reasoning?.supports_thinking === false));
                const skipped = form.thinking_modes.filter((mode) => !runs.includes(mode));
                return `${m.label} ${skipped.length ? `✗ ${skipped.join('/')} skipped` : `✓ ${runs.join('/') || 'no modes'}`}`;
              })
              .join(' · ')}
          </p>
        </Section>
        <Section n={5}>
          <div className="seeds-row" role="group" aria-labelledby="seeds-public">
            <span id="seeds-public">public</span>
            {seeds.map((s) => (
              <button
                key={s}
                type="button"
                className="chip"
                aria-pressed="true"
                aria-label={`Remove public seed ${s}`}
                onClick={() => set((f) => (f.seeds.public = seeds.filter((x) => x !== s).join(', ')))}
              >
                <Icon name="check" size={12} />
                <span>{s}</span>
                <Icon name="x" size={12} />
              </button>
            ))}
            <button type="button" className="btn btn-ghost" onClick={() => set((f) => (f.seeds.public = [...seeds, Math.max(0, ...seeds) + 1].join(', ')))}>
              <Icon name="plus" /> Add seed
            </button>
          </div>
          <FieldErrors issues={at('seeds.public', true)} />
          <div className="private-row">
            <Field label="private_env" issues={at('seeds.private_env')} hint="Env var name. Values are never shown, logged or committed." id="s-private">
              {(p) => <input {...p} className="input mono" value={form.seeds.private_env} placeholder="(none)" onChange={(e) => set((f) => (f.seeds.private_env = e.target.value))} />}
            </Field>
            {form.seeds.private_env ? <PrivateEnvStatus name={form.seeds.private_env} /> : null}
          </div>
        </Section>
      </div>
    </>
  );

  const withCheck = form.hypotheses.map((h, i) => ({ h, i })).filter(({ h }) => h.hasCheck);
  const textOnly = form.hypotheses.map((h, i) => ({ h, i })).filter(({ h }) => !h.hasCheck);
  const shownHyp = showAllHyp ? form.hypotheses.map((h, i) => ({ h, i })) : [...withCheck, ...textOnly.slice(0, 1)].sort((a, b) => a.i - b.i);
  const collapsed = showAllHyp ? [] : textOnly.slice(1);
  const quality = form.suites.filter((s) => !catalog[s]?.measured && !/efficiency/.test(s));
  const costAxis = form.suites.filter((s) => !quality.includes(s));

  const analysis = (
    <>
      <Section n={6} sub="Each comparison is a pair of labels and the question it answers. One Comparisons view is generated per row.">
        <div className="table-wrap">
          <table className="data fixed builder-compare">
            <caption className="sr-only">Comparisons</caption>
            <colgroup>
              <col style={{ width: 70 }} />
              <col style={{ width: 150 }} />
              <col style={{ width: 150 }} />
              <col />
              <col style={{ width: 56 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">A</th>
                <th scope="col">B</th>
                <th scope="col">Question</th>
                <th scope="col">
                  <span className="sr-only">Remove</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {form.comparisons.map((c, i) => (
                <tr key={i}>
                  <td className="mono">{c.id}</td>
                  <td>
                    <LabelSelect id={`c-${i}-a`} aria-label={`${c.id} A`} aria-invalid={at(`comparisons[${i}].a`).length > 0} labels={labels} value={c.a} onChange={(v) => set((f) => (f.comparisons[i].a = v))} />
                    <FieldErrors issues={at(`comparisons[${i}].a`)} />
                  </td>
                  <td>
                    <LabelSelect id={`c-${i}-b`} aria-label={`${c.id} B`} aria-invalid={at(`comparisons[${i}].b`).length > 0} labels={labels} value={c.b} onChange={(v) => set((f) => (f.comparisons[i].b = v))} />
                    <FieldErrors issues={at(`comparisons[${i}].b`)} />
                  </td>
                  <td>
                    <input className="input-plain" aria-label={`${c.id} question`} value={c.question} placeholder="Question this comparison answers" onChange={(e) => set((f) => (f.comparisons[i].question = e.target.value))} />
                  </td>
                  <td>
                    <button type="button" className="icon-plain" aria-label={`Remove comparison ${c.id}`} onClick={() => set((f) => f.comparisons.splice(i, 1))}>
                      <Icon name="trash" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div>
          <button type="button" className="btn" onClick={() => set((f) => f.comparisons.push({ id: `C${f.comparisons.length + 1}`, a: labels[0] ?? '', b: labels[1] ?? '', question: '' }))}>
            <Icon name="plus" /> Add comparison
          </button>
        </div>
      </Section>

      <Section n={7} sub="Stated up front and reported either way. Add a check to evaluate it automatically from the analysis output.">
        {shownHyp.map(({ h, i }) => (
          <div key={i} className="hyp-box">
            <div className="hyp-head">
              <span className="mono">{h.id}</span>
              <input className="input-plain" aria-label={`${h.id} text`} value={h.text} placeholder="Hypothesis" onChange={(e) => set((f) => (f.hypotheses[i].text = e.target.value))} />
              {h.hasCheck ? <StatusBadge status="info" tone="info" icon="info" label="Auto check" /> : <StatusBadge status="text_only" tone="neutral" icon="clock" label="Text only" />}
            </div>
            <FieldErrors issues={at(`hypotheses[${i}].text`)} />
            {h.hasCheck ? (
              <>
                <div className="hyp-check">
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
                  <Field label="A" id={`h-${i}-a`} issues={at(`hypotheses[${i}].check.compare[0]`)}>
                    {(p) => <LabelSelect {...p} labels={labels} value={h.a} onChange={(v) => set((f) => (f.hypotheses[i].a = v))} />}
                  </Field>
                  <Field label="expect" id={`h-${i}-expect`} issues={at(`hypotheses[${i}].check.expect`)}>
                    {(p) => (
                      <select {...p} className="select mono" value={h.expect} onChange={(e) => set((f) => (f.hypotheses[i].expect = e.target.value))}>
                        {!EXPECTS.includes(h.expect) ? <option value={h.expect}>{h.expect}</option> : null}
                        {EXPECTS.map((x) => (
                          <option key={x}>{x}</option>
                        ))}
                      </select>
                    )}
                  </Field>
                  <Field label="B" id={`h-${i}-b`} issues={at(`hypotheses[${i}].check.compare[1]`)}>
                    {(p) => <LabelSelect {...p} labels={labels} value={h.b} onChange={(v) => set((f) => (f.hypotheses[i].b = v))} />}
                  </Field>
                </div>
                <p className="mono t-secondary hyp-writes">
                  Writes check: {'{'} metric: {h.metric}, compare: [{h.a}, {h.b}], expect: &quot;{h.expect}&quot; {'}'}
                </p>
              </>
            ) : (
              <div>
                <button type="button" className="btn btn-ghost" onClick={() => set((f) => (f.hypotheses[i].hasCheck = true))}>
                  <Icon name="plus" /> Add check
                </button>
              </div>
            )}
          </div>
        ))}
        {collapsed.length ? (
          <button type="button" className="link-button t-small t-secondary hyp-more" aria-expanded={false} onClick={() => setShowAllHyp(true)}>
            + {collapsed.map(({ h }) => h.id).join(', ')} (text only) — collapsed
          </button>
        ) : null}
        <div>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setShowAllHyp(true);
              set((f) => f.hypotheses.push({ id: `H${f.hypotheses.length + 1}`, text: '', hasCheck: false, metric: 'crucible_score', a: labels[0] ?? '', b: labels[1] ?? '', expect: '>=' }));
            }}
          >
            <Icon name="plus" /> Add hypothesis
          </button>
        </div>
      </Section>

      <div className="builder-pair">
        <Section n={8} sub="Crucible Score = weighted mean of normalized quality suites (0–100). S6 is always reported separately as the cost axis.">
          <FieldErrors issues={at('score_weights', true).filter((x) => fieldPath(x.path) === 'score_weights')} />
          <div className="segment" role="group" aria-label="Score weights">
            <button type="button" aria-pressed={form.score_weights === 'default'} onClick={() => set((f) => (f.score_weights = 'default'))}>
              default (equal)
            </button>
            <button
              type="button"
              aria-pressed={form.score_weights !== 'default'}
              onClick={() => set((f) => (f.score_weights = f.score_weights === 'default' ? Object.fromEntries(quality.map((s) => [s, '1'])) : f.score_weights))}
            >
              custom
            </button>
          </div>
          <div className="table-wrap">
            <table className="data fixed builder-weights">
              <caption className="sr-only">Score weights</caption>
              <colgroup>
                <col />
                <col style={{ width: 90 }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Suite</th>
                  <th scope="col" className="num">
                    Weight
                  </th>
                </tr>
              </thead>
              <tbody>
                {quality.map((s) => {
                  const w = form.score_weights === 'default' ? null : (form.score_weights[s] ?? '');
                  return (
                    <tr key={s}>
                      <td>{s}</td>
                      <td className="num mono">
                        {w === null ? (
                          '1.0'
                        ) : (
                          <input
                            className="input-plain mono num"
                            aria-label={`Weight for ${s}`}
                            aria-invalid={at(`score_weights.${s}`).length > 0}
                            value={w}
                            onChange={(e) =>
                              set((f) => {
                                (f.score_weights as Record<string, string>)[s] = e.target.value;
                              })
                            }
                          />
                        )}
                      </td>
                    </tr>
                  );
                })}
                {costAxis.map((s) => (
                  <tr key={s}>
                    <td>{s}</td>
                    <td className="num mono">— cost axis</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
        <Section n={9}>
          <div className="row" style={{ gap: 8 }}>
            <button
              type="button"
              role="switch"
              className="switch"
              aria-checked={form.fairness.same_engine_required}
              aria-labelledby="same-engine-label"
              onClick={() => set((f) => (f.fairness.same_engine_required = !f.fairness.same_engine_required))}
            >
              <span className="switch-knob" />
            </button>
            <span id="same-engine-label">same_engine_required</span>
            <span className="t-strong">{form.fairness.same_engine_required ? 'On' : 'Off'}</span>
          </div>
          <p className="t-small t-secondary" style={{ margin: 0 }}>
            {form.fairness.same_engine_required
              ? 'Speed comparisons are refused when engines or engine versions differ between the compared results. Quality comparisons are still shown, with an engine label.'
              : 'Speed comparisons are shown across engines and engine versions, each with an engine label.'}
          </p>
        </Section>
      </div>

      <Section n={10} sub={`${server?.source ?? 'Client checks'} → ${plural(errors.length, 'error')} · ${plural(warnings.length, 'warning')}`}>
        {errors.map((e, i) => (
          <Banner key={`e${i}`} tone="danger" title={e.message}>
            {fieldPath(e.path)}
            {e.detail ? ` · ${e.detail}` : ''}
          </Banner>
        ))}
        {warnings.map((w, i) => (
          <Banner key={`w${i}`} tone="warning" title={w.message}>
            {w.detail ?? fieldPath(w.path)}
          </Banner>
        ))}
        <div className="code-lines yaml-box" role="region" aria-label="Study YAML preview" data-testid="yaml-preview" tabIndex={0}>
          {yamlLines.map((l, i) => (
            <div key={i} className="code-line">
              <span className="ln">{i + 1}</span>
              <span className="code-text">{l}</span>
            </div>
          ))}
        </div>
        <div className="row">
          <Link className="btn" to={`/runs/new?study=${encodeURIComponent(name)}`} aria-disabled={blocking || dirty} onClick={(e) => (blocking || dirty) && e.preventDefault()}>
            <Icon name="play" /> Launch a run
          </Link>
          {dirty ? <span className="t-small t-secondary">Save first to launch.</span> : null}
        </div>
      </Section>
    </>
  );

  const opts = optionsFor ? (form.suite_options[optionsFor] ?? {}) : {};
  const { n_tasks: optN, ...optRest } = opts as { n_tasks?: unknown } & Record<string, unknown>;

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
            {part === 'setup'
              ? `studies/${name}/study.yaml · sections 1–5 (setup). Saving runs PUT /api/studies/${name}, which validates first.`
              : 'Sections 6–10 (analysis). Comparisons and hypotheses refer to labels from section 2.'}
            {dirty ? ' · unsaved changes' : ''}
          </span>
        </div>
        <div className="row">
          {blocking ? <StatusBadge status="invalid" label={statusLabel} /> : warnings.length ? <StatusBadge status="warning" tone="warning" icon="alert" label={statusLabel} /> : <StatusBadge status="valid" label={statusLabel} />}
          <button type="button" className="btn" onClick={() => void validate()} disabled={pending !== null}>
            <Icon name="check" /> {pending === 'validate' ? 'Validating…' : 'Validate'}
          </button>
          <button type="submit" className="btn btn-primary" disabled={pending !== null} aria-describedby="save-why">
            <Icon name="circle" /> {pending === 'save' ? 'Saving…' : 'Save study.yaml'}
          </button>
        </div>
      </div>
      <span id="save-why" className="sr-only">
        {blocking ? 'Save lists the problems to fix first.' : !dirty ? 'No unsaved changes.' : ''}
      </span>
      <div ref={summaryRef} tabIndex={-1} className="sr-only" />
      {reqErr ? <ErrorBanner error={reqErr} what="Study request" /> : null}
      <div className="builder-grid">
        <nav className="card builder-steps" aria-label="Study builder sections">
          <div className="t-caption">Study builder</div>
          <ol className="plain-list">
            {SECTIONS.map((s, i) => {
              const st = sectionIcon(i);
              return (
                <li key={s}>
                  <a
                    href={`#sec-${i + 1}`}
                    className={`step step-${st.tone}${partOf(i) === part ? ' step-current' : ''}`}
                    aria-current={partOf(i) === part ? 'step' : undefined}
                    onClick={(e) => {
                      e.preventDefault();
                      goPart(partOf(i), i);
                    }}
                  >
                    <Icon name={st.icon} size={16} />
                    <span>
                      {i + 1}. {s}
                    </span>
                    <span className="sr-only">({st.label})</span>
                  </a>
                </li>
              );
            })}
          </ol>
        </nav>
        <div className="builder-sections">{part === 'setup' ? setup : analysis}</div>
      </div>
      {optionsFor ? (
        <Dialog title={`Options · ${optionsFor}`} onClose={() => setOptionsFor(null)} actions={<button type="button" className="btn" onClick={() => setOptionsFor(null)}>Done</button>}>
          <Field label="Tasks per seed (n_tasks)" id="opt-n" hint={catalog[optionsFor]?.n_tasks !== undefined ? `Suite default: ${catalog[optionsFor]!.n_tasks}` : 'Empty uses the suite default'}>
            {(p) => (
              <input
                {...p}
                className="input mono"
                value={optN === undefined ? '' : String(optN)}
                placeholder="suite default"
                onChange={(e) =>
                  set((f) => {
                    const o = { ...(f.suite_options[optionsFor] ?? {}) };
                    if (e.target.value === '') delete o.n_tasks;
                    else o.n_tasks = /^\d+$/.test(e.target.value) ? Number(e.target.value) : e.target.value;
                    f.suite_options[optionsFor] = o;
                  })
                }
              />
            )}
          </Field>
          <JsonInput
            label={`Other options for ${optionsFor} (JSON)`}
            value={optRest}
            issues={at(`suite_options.${optionsFor}`, true)}
            onChange={(v) =>
              set((f) => {
                f.suite_options[optionsFor] = { ...(optN !== undefined ? { n_tasks: optN } : {}), ...v };
              })
            }
          />
        </Dialog>
      ) : null}
    </form>
  );
}

/** YAML preview in the order a reader checks a study: identity, models, suites, then the analysis. */
function previewYaml(payload: Record<string, unknown>): string[] {
  const order = ['name', 'title', 'models', 'thinking_modes', 'suites', 'comparisons', 'hypotheses', 'seeds', 'suite_options', 'score_weights', 'fairness'];
  const keys = [...order.filter((k) => k in payload), ...Object.keys(payload).filter((k) => !order.includes(k))];
  const ordered = Object.fromEntries(
    keys
      .map((k) => [k, payload[k]] as const)
      .filter(([, v]) => !(v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length === 0)),
  );
  return toYaml(ordered).trimEnd().split('\n');
}

function Section({ n, sub, children }: { n: number; sub?: string; children: ReactNode }) {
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

function LabelSelect({ labels, value, onChange, ...p }: { labels: string[]; value: string; onChange: (v: string) => void; id: string; 'aria-invalid': boolean; 'aria-describedby'?: string; 'aria-label'?: string }) {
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
      <label>
        {label}
        <input
          className="input mono"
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
      </label>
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
