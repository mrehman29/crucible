import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, type Schemas } from '../../api/client';
import { isObj, toStudy } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, Field, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtDuration, fmtInt } from '../../lib/format';

type Preflight = Schemas['PreflightResponse'];

export const CHECK_NAMES: Record<string, string> = {
  config_valid: 'Config valid',
  private_seeds: 'Private seeds',
  gpu_lock_free: 'GPU lock free',
  endpoint_up: 'Endpoint up',
  host_lock: 'Serving host lock',
  model_loaded: 'Right model loaded',
  engine_matches: 'Engine matches',
  context_fits: 'Context fits',
};

export function RunLauncher() {
  usePageMeta([{ label: 'Run launcher' }]);
  const [showConfig, setShowConfig] = useState(false);
  const shell = useShellData();
  const nav = useNavigate();
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const studies = (shell.studies ?? []).map(toStudy).filter((s) => !s.error);
  const study = sp.get('study') ?? studies[0]?.name ?? '';
  const detail = useApi((signal) => call(client.GET('/api/studies/{name}', { params: { path: { name: study } }, signal })), [study], Boolean(study));

  const [models, setModels] = useState<string[]>([]);
  const [suites, setSuites] = useState<string[]>([]);
  const [seedSet, setSeedSet] = useState<'public' | 'private'>('public');
  const [limit, setLimit] = useState('');
  const [runId, setRunId] = useState('');
  const [pf, setPf] = useState<Preflight | null>(null);
  const [pfErr, setPfErr] = useState<ApiError | null>(null);
  const [pfPending, setPfPending] = useState(false);
  const [launching, setLaunching] = useState(false);
  const [launchErr, setLaunchErr] = useState<ApiError | null>(null);

  const spec = detail.data ? toStudy(detail.data.study as Schemas['StudySpec']) : null;

  useEffect(() => {
    if (!spec) return;
    setModels(spec.labels);
    setSuites(spec.suites);
    setSeedSet('public');
    setPf(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.data]);

  const limitIssue = limit && (!/^\d+$/.test(limit) || Number(limit) < 1) ? 'Limit must be empty or an integer ≥ 1' : null;
  const configIssues = [
    models.length < 1 ? 'Pick at least one model' : null,
    suites.length < 1 ? 'Pick at least one suite' : null,
    spec && spec.modes.length < 1 ? 'The study has no thinking modes' : null,
    limitIssue,
    seedSet === 'private' && !spec?.privateEnv ? 'This study has no private_env; private seeds are unavailable' : null,
  ].filter((x): x is string => x !== null);

  const body: Schemas['RunRequest'] = useMemo(
    () => ({
      study,
      models: spec && models.length === spec.labels.length ? null : models,
      suites: spec && suites.length === spec.suites.length ? null : suites,
      limit: limit && !limitIssue ? Number(limit) : null,
      seed_set: seedSet,
      run_id: runId.trim() || null,
    }),
    [study, models, suites, limit, limitIssue, seedSet, runId, spec],
  );
  const bodyKey = JSON.stringify({ ...body, run_id: null });

  const preflight = async () => {
    if (!study || configIssues.length) return;
    setPfPending(true);
    setPfErr(null);
    try {
      setPf(await call(client.POST('/api/runs/preflight', { body: { ...body, run_id: null } })));
    } catch (e) {
      setPfErr(e as ApiError);
      setPf(null);
    } finally {
      setPfPending(false);
    }
  };

  useEffect(() => {
    if (!spec || configIssues.length) return;
    const t = setTimeout(() => void preflight(), 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bodyKey, spec?.name]);

  const launch = async () => {
    setLaunching(true);
    setLaunchErr(null);
    try {
      const r = await call(client.POST('/api/runs', { body }));
      shell.refresh();
      toast(`Run ${r.run_id} started`);
      nav(`/runs/${encodeURIComponent(r.run_id)}`);
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 409 && isObj(err.body) && 'checks' in err.body && 'ok' in err.body) setPf(err.body as unknown as Preflight);
      setLaunchErr(err);
    } finally {
      setLaunching(false);
    }
  };

  if (shell.studies === null) return <SkeletonCard rows={6} />;
  if (!studies.length)
    return (
      <StateMessage icon="flask" title="No valid study to run" action={<Link className="btn btn-primary" to="/studies">Open studies</Link>}>
        Create a study and make it valid first.
      </StateMessage>
    );

  type Check = NonNullable<Preflight['checks']>[number] & { summary?: string; title?: string; note?: string };
  const pfx = pf as (Preflight & { run_id?: string; operator_summary?: string | null; estimate: Preflight['estimate'] & { basis_run?: string } }) | null;
  const checks = (pf?.checks ?? []) as Check[];
  const failing = checks.filter((c) => c.status === 'fail');
  // Host-side failures (wrong model, endpoint, lock) are fixed on the host, not in this form (ST07).
  const hostFail = failing.find((c) => ['model_loaded', 'endpoint_up', 'gpu_lock_free', 'host_lock'].includes(c.name));
  const privateFail = checks.find((c) => c.name === 'private_seeds' && c.status === 'fail');
  const drift = checks.find((c) => c.name === 'engine_matches' && c.status === 'warn');
  const stale = pf !== null && pfPending;
  const canLaunch = Boolean(pf?.ok) && !configIssues.length && !pfPending && !launching;
  const cli = [
    'crucible run',
    `--study studies/${study}`,
    body.models ? `--models ${models.join(',')}` : '',
    suites.length === 1 && body.suites ? `--suite ${suites[0]}` : '',
    body.limit ? `--limit ${body.limit}` : '',
    seedSet === 'private' ? '--seed-set private' : '',
    runId.trim() ? `--run-id ${runId.trim()}` : '',
  ]
    .filter(Boolean)
    .join(' ');
  const time = pf ? pf.checked_at.slice(11, 19) : '';
  const passed = checks.filter((c) => c.status === 'pass').length;
  const counts = [`${passed} passed`, failing.length ? `${failing.length} failed` : '', drift ? '1 drift (allowed)' : ''].filter(Boolean).join(' · ');
  const nModes = spec?.modes.length ?? 0;
  const perModelMode = pf && models.length && nModes ? Math.round(pf.estimate.tasks_total / (models.length * nModes)) : null;
  const switches = models.slice(1);
  const resultBadge = (c: Check) =>
    c.status === 'pass' ? <StatusBadge status="pass" /> : c.status === 'warn' ? <StatusBadge status="warn" label="Drift" /> : c.status === 'skipped' ? <StatusBadge status="skipped" icon="clock" /> : <StatusBadge status={c.status} />;
  const relaunch = (
    <>
      <button type="button" className="btn" onClick={() => void preflight()} disabled={pfPending || configIssues.length > 0}>
        <Icon name="refresh" className={pfPending ? 'spin' : undefined} /> Re-check
      </button>
      <button type="button" className="btn btn-primary" onClick={() => void launch()} disabled={!canLaunch} aria-describedby="launch-why">
        <Icon name="playOutline" /> {launching ? 'Starting…' : 'Launch run'}
      </button>
    </>
  );
  const why = (
    <span id="launch-why" className="sr-only">
      {canLaunch ? '' : failing.length ? `Launch disabled: ${failing.length} preflight check(s) failed.` : configIssues[0] ?? 'Waiting for preflight.'}
    </span>
  );

  /* ---------- Blocked by the host (ST07) ---------- */
  if (hostFail && !showConfig) {
    return (
      <>
        <h1 className="sr-only">Run launcher</h1>
        {why}
        <Banner
          tone="warning"
          title={hostFail.title ?? CHECK_NAMES[hostFail.name] ?? hostFail.name}
          role="alert"
          action={
            <button type="button" className="btn" onClick={() => void preflight()} disabled={pfPending}>
              {pfPending ? 'Checking…' : 'Check again'}
            </button>
          }
        >
          {hostFail.detail}
        </Banner>
        {launchErr ? <ErrorBanner error={launchErr} what="Launch" /> : null}
        <Card title={`Preflight${pfx?.run_id ? ` · ${pfx.run_id}` : ''}`} sub="POST /api/runs/preflight (proposed)">
          <div className="table-wrap">
            <table className="data fixed preflight-table">
              <caption className="sr-only">Preflight checks</caption>
              <colgroup>
                <col />
                <col style={{ width: 130 }} />
                <col style={{ width: 408 }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Check</th>
                  <th scope="col">Result</th>
                  <th scope="col">Detail</th>
                </tr>
              </thead>
              <tbody>
                {checks.map((c) => (
                  <tr key={c.name}>
                    <td>{c.name}</td>
                    <td>{resultBadge(c)}</td>
                    <td className="ellipsis" title={c.detail}>
                      {c.summary ?? c.detail}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <div className="row launch-row">
          <button type="button" className="btn btn-primary" disabled aria-describedby="launch-why">
            <Icon name="playOutline" /> Launch run
          </button>
          <span className="t-small t-secondary">Launch is disabled until no check fails</span>
          <button type="button" className="link-button t-small launch-edit" onClick={() => setShowConfig(true)}>
            Edit configuration
          </button>
        </div>
      </>
    );
  }

  return (
    <>
      <h1 className="sr-only">Run launcher</h1>
      {why}
      {privateFail ? (
        <Banner tone="danger" title="Private seeds unavailable">
          {privateFail.detail}. Set the study&apos;s private_env and CRUCIBLE_SEED_HMAC_KEY in the service environment, then Re-check.
        </Banner>
      ) : null}
      {hostFail ? (
        <Banner tone="warning" title={hostFail.title ?? CHECK_NAMES[hostFail.name] ?? hostFail.name} role="alert">
          {hostFail.detail}
        </Banner>
      ) : null}
      {launchErr ? <ErrorBanner error={launchErr} what="Launch" /> : null}
      <div className="launcher-grid">
        <Card title="Run configuration" sub="Same options as crucible run. Nothing starts until you press Launch run.">
          <div className="launcher-row">
            <Field label="Study" id="rl-study" hint={spec ? `${plural(spec.labels.length, 'model')} · ${plural(spec.suites.length, 'suite')} · valid` : undefined}>
              {(p) => (
                <select {...p} className="select mono" value={study} onChange={(e) => setSp({ study: e.target.value }, { replace: true })}>
                  {studies.map((s) => (
                    <option key={s.name}>{s.name}</option>
                  ))}
                </select>
              )}
            </Field>
            <div className="field">
              <span className="field-label" id="rl-seed-label">
                Seed set
              </span>
              <div className="segment" role="group" aria-label="Seed set">
                <button type="button" aria-pressed={seedSet === 'public'} onClick={() => setSeedSet('public')}>
                  public
                </button>
                <button type="button" aria-pressed={seedSet === 'private'} disabled={!spec?.privateEnv} onClick={() => setSeedSet('private')}>
                  private
                </button>
              </div>
              <div className="hint">
                {seedSet === 'private'
                  ? `private → ${spec?.privateEnv ?? 'private_env'} + CRUCIBLE_SEED_HMAC_KEY; shown as keyed hashes`
                  : `public seeds ${spec?.publicSeeds.join(', ') ?? '—'}`}
              </div>
            </div>
          </div>
          {detail.error ? <ErrorBanner error={detail.error} onRetry={detail.reload} what="Study" /> : null}
          {!spec ? (
            <Busy busy={detail.loading} label="study">
              <SkeletonCard rows={3} title={false} />
            </Busy>
          ) : (
            <>
              <fieldset className="launcher-set">
                <legend>Models (--models)</legend>
                <div className="launcher-opts">
                  {spec.labels.map((l) => (
                    <label key={l} className="checkbox">
                      <input type="checkbox" checked={models.includes(l)} onChange={(e) => setModels((m) => (e.target.checked ? spec.labels.filter((x) => m.includes(x) || x === l) : m.filter((x) => x !== l)))} />
                      {l} · {modelName(spec.models[l])}
                    </label>
                  ))}
                </div>
              </fieldset>
              <fieldset className="launcher-set">
                <legend>Suites (--suite)</legend>
                <div className="launcher-opts">
                  {spec.suites.map((s) => (
                    <label key={s} className="checkbox">
                      <input type="checkbox" checked={suites.includes(s)} onChange={(e) => setSuites((m) => (e.target.checked ? spec.suites.filter((x) => m.includes(x) || x === s) : m.filter((x) => x !== s)))} />
                      {s}
                    </label>
                  ))}
                </div>
              </fieldset>
              <fieldset className="launcher-set" aria-describedby="rl-modes-note">
                <legend>Thinking modes</legend>
                <div className="launcher-opts">
                  {(['on', 'off'] as const).map((m) => (
                    <label key={m} className="checkbox">
                      <input type="checkbox" checked={spec.modes.includes(m)} aria-disabled="true" readOnly onClick={(e) => e.preventDefault()} />
                      {m}
                    </label>
                  ))}
                </div>
                <span id="rl-modes-note" className="sr-only">
                  Set in the study; unsupported modes are skipped and logged.
                </span>
              </fieldset>
              <div className="launcher-row">
                <Field label="Limit per suite (--limit)" id="rl-limit" issues={limitIssue ? [{ path: 'limit', code: 'invalid', message: limitIssue }] : []} hint="Leave empty for a full run; e.g. 5 for a smoke run">
                  {(p) => <input {...p} className="input mono" value={limit} onChange={(e) => setLimit(e.target.value)} placeholder="e.g. 5" />}
                </Field>
                <Field label="Run id" id="rl-runid" hint="Generated from start time + seed set">
                  {(p) => <input {...p} className="input mono runid-input" value={runId} onChange={(e) => setRunId(e.target.value)} placeholder={pfx?.run_id ?? 'auto'} />}
                </Field>
              </div>
              {configIssues.filter((c) => c !== limitIssue).map((c) => (
                <Banner key={c} tone="warning" title={c} />
              ))}
              <div className="launcher-stats">
                <div className="stat-tile">
                  <div className="t-caption">Tasks</div>
                  <div className="t-kpi">{pf ? fmtInt(pf.estimate.tasks_total) : '—'}</div>
                  <div className="t-small t-secondary">{perModelMode ? `${plural(models.length, 'model')} × ${plural(nModes, 'mode')} × ${fmtInt(perModelMode)}` : 'models × modes × tasks × seeds'}</div>
                </div>
                <div className="stat-tile">
                  <div className="t-caption">Estimated time</div>
                  <div className="t-kpi">{pf ? `≈ ${fmtDuration(pf.estimate.estimated_minutes * 60).replace(/ 0 m$/, '')}` : '—'}</div>
                  <div className="t-small t-secondary">{pfx?.estimate.basis_run ? `from run ${nbRun(pfx.estimate.basis_run)}` : 'service estimate'}</div>
                </div>
                <div className="stat-tile">
                  <div className="t-caption">Operator steps</div>
                  <div className="t-kpi">{switches.length}</div>
                  <div className="t-small t-secondary">{switches.length ? `mid-run model switches (${switches.join(', ')})` : 'no model switches'}</div>
                </div>
              </div>
              <p className="cli-bar">
                <Icon name="terminal" />
                <code className="mono" aria-label="CLI equivalent">
                  {cli}
                </code>
              </p>
              {body.suites && suites.length > 1 ? (
                <span className="t-small t-secondary">The CLI takes a single --suite; this multi-suite subset is available through the Console/API only.</span>
              ) : null}
            </>
          )}
        </Card>
        <div className="launcher-side">
          <Card title="Preflight" sub={pf ? `POST /api/runs/preflight · ${time} · ${counts}${stale ? ' · re-checking…' : ''}` : pfPending ? 'Checking…' : 'Runs when the configuration is complete'}>
            {pfErr ? <ErrorBanner error={pfErr} onRetry={() => void preflight()} what="Preflight" /> : null}
            {!pf && pfPending ? <SkeletonCard rows={5} title={false} /> : null}
            {checks.length ? (
              <ul className="plain-list preflight-list" aria-label="Preflight checks" aria-busy={pfPending}>
                {checks.map((c) => (
                  <li key={c.name} className={`pf-${c.status}`}>
                    <Icon name={c.status === 'pass' ? 'checkCircle' : c.status === 'warn' ? 'alert' : c.status === 'fail' ? 'xCircle' : 'clock'} />
                    <div>
                      <span className="pf-name">{c.name}</span>
                      <span className="t-small t-secondary">{nbRun(c.detail)}</span>
                    </div>
                    {c.status === 'pass' ? <StatusBadge status="pass" label="Passed" /> : resultBadge(c)}
                  </li>
                ))}
              </ul>
            ) : null}
          </Card>
          <Card title="Operator steps" sub={pfx?.operator_summary ?? 'What you will do by hand during the run. Mid-run steps are prompts in the monitor; they never block launch.'}>
            {pf && (pf.operator_steps ?? []).length ? (
              <ol className="operator-steps">
                {(pf.operator_steps ?? []).map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ol>
            ) : (
              <p className="t-secondary" style={{ margin: 0 }}>
                {pf ? 'No manual steps for this configuration.' : '—'}
              </p>
            )}
          </Card>
          {drift ? (
            <Banner tone="info" title="Drift is allowed">
              {nbRun(drift.note ?? `${drift.detail}. Speed comparisons across engines are withheld when the study requires the same engine.`)}
            </Banner>
          ) : null}
          <div className="row launcher-actions">{relaunch}</div>
        </div>
      </div>
    </>
  );

  function modelName(id: string | undefined) {
    const m = (shell.models ?? []).find((x) => x.id === id) as { display_name?: string; tags?: Record<string, string> } | undefined;
    if (!m) return id ?? '';
    const base = (m.display_name ?? id ?? '').split(' · ')[0];
    return m.tags?.quant ? `${base} ${m.tags.quant}` : m.display_name ?? id ?? '';
  }
}

/** Run ids wrap as one word, like the design tool sets them (non-breaking hyphens). */
const nbRun = (s: string) => s.replace(/\d{4}-\d\d-\d\dT[\w-]+/g, (m) => m.replace(/-/g, '\u2011'));
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;
