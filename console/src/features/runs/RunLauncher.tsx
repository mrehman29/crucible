import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError, call, client, type Schemas } from '../../api/client';
import { isObj, toStudy } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, CopyButton, ErrorBanner, Field, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtDuration, fmtInt, fmtShortTime } from '../../lib/format';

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
  const studyRaw = detail.data?.study as Record<string, unknown> | undefined;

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

  const checks = pf?.checks ?? [];
  const failing = checks.filter((c) => c.status === 'fail');
  const wrongModel = checks.find((c) => c.name === 'model_loaded' && c.status === 'fail');
  const privateFail = checks.find((c) => c.name === 'private_seeds' && c.status === 'fail');
  const drift = checks.find((c) => c.name === 'engine_matches' && c.status === 'warn');
  const stale = pf !== null && pfPending;
  const canLaunch = Boolean(pf?.ok) && !configIssues.length && !pfPending && !launching;
  const suiteOpts = (s: string) => (isObj(studyRaw?.suite_options) && isObj((studyRaw!.suite_options as Record<string, unknown>)[s]) ? ((studyRaw!.suite_options as Record<string, Record<string, unknown>>)[s]) : {});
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

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="t-h1">Run launcher</h1>
          <span className="t-small t-secondary">Configure a run like crucible run, prove it can start (POST /api/runs/preflight), then launch.</span>
        </div>
        <div className="row">
          <button type="button" className="btn" onClick={() => void preflight()} disabled={pfPending || configIssues.length > 0}>
            <Icon name="refresh" className={pfPending ? 'spin' : undefined} /> Re-check
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void launch()} disabled={!canLaunch} aria-describedby="launch-why">
            <Icon name="play" /> {launching ? 'Starting…' : 'Launch run'}
          </button>
        </div>
      </div>
      <span id="launch-why" className="sr-only">
        {canLaunch ? '' : failing.length ? `Launch disabled: ${failing.length} preflight check(s) failed.` : configIssues[0] ?? 'Waiting for preflight.'}
      </span>
      {wrongModel ? (
        <Banner tone="warning" title="Wrong model loaded" role="alert">
          {wrongModel.detail}. Load the expected model on the host, then Re-check. Launch is disabled until this passes.
        </Banner>
      ) : null}
      {privateFail ? (
        <Banner tone="danger" title="Private seeds unavailable">
          {privateFail.detail}. Set the study's private_env and CRUCIBLE_SEED_HMAC_KEY in the service environment, then Re-check.
        </Banner>
      ) : null}
      {drift ? (
        <Banner tone="warning" title="Engine drift (allowed)">
          {drift.detail}. The run can start; speed comparisons across engines will be withheld when the study requires the same engine.
        </Banner>
      ) : null}
      {launchErr ? <ErrorBanner error={launchErr} what="Launch" /> : null}
      <div className="grid grid-main-side">
        <Card title="Run configuration" sub="Same options as the CLI">
          <div className="form-grid">
            <Field label="Study" id="rl-study">
              {(p) => (
                <select {...p} className="select" value={study} onChange={(e) => setSp({ study: e.target.value }, { replace: true })}>
                  {studies.map((s) => (
                    <option key={s.name}>{s.name}</option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Run id (optional)" id="rl-runid" hint="Empty = generated by the service">
              {(p) => <input {...p} className="input mono" value={runId} onChange={(e) => setRunId(e.target.value)} placeholder="auto" />}
            </Field>
          </div>
          {detail.error ? <ErrorBanner error={detail.error} onRetry={detail.reload} what="Study" /> : null}
          {!spec ? (
            <Busy busy={detail.loading} label="study">
              <SkeletonCard rows={3} title={false} />
            </Busy>
          ) : (
            <>
              <fieldset>
                <legend className="t-strong">Models ({models.length} of {spec.labels.length})</legend>
                <div className="row">
                  {spec.labels.map((l) => (
                    <label key={l} className="checkbox">
                      <input type="checkbox" checked={models.includes(l)} onChange={(e) => setModels((m) => (e.target.checked ? spec.labels.filter((x) => m.includes(x) || x === l) : m.filter((x) => x !== l)))} />
                      <code>{l}</code> <span className="t-small t-secondary">{spec.models[l]}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
              <fieldset>
                <legend className="t-strong">Suites</legend>
                <div className="row">
                  {spec.suites.map((s) => (
                    <label key={s} className="checkbox">
                      <input type="checkbox" checked={suites.includes(s)} onChange={(e) => setSuites((m) => (e.target.checked ? spec.suites.filter((x) => m.includes(x) || x === s) : m.filter((x) => x !== s)))} />
                      <code>{s}</code>
                      {typeof suiteOpts(s).n_tasks === 'number' ? <span className="t-small t-secondary">{String(suiteOpts(s).n_tasks)}/seed</span> : null}
                    </label>
                  ))}
                </div>
              </fieldset>
              <div className="form-grid">
                <div className="field">
                  <span className="field-label">Thinking modes</span>
                  <span className="t-small">
                    {spec.modes.join(' / ')} <span className="t-secondary">(from the study; unsupported modes are skipped and logged)</span>
                  </span>
                </div>
                <fieldset>
                  <legend className="t-strong">Seed set</legend>
                  <div className="row">
                    <label className="checkbox">
                      <input type="radio" name="seedset" checked={seedSet === 'public'} onChange={() => setSeedSet('public')} /> public ({spec.publicSeeds.join(', ')})
                    </label>
                    <label className="checkbox">
                      <input type="radio" name="seedset" checked={seedSet === 'private'} disabled={!spec.privateEnv} onChange={() => setSeedSet('private')} /> private
                      {spec.privateEnv ? <code className="t-small">{spec.privateEnv}</code> : <span className="t-small t-secondary">(no private_env)</span>}
                    </label>
                  </div>
                </fieldset>
                <Field label="Limit (max tasks per seed)" id="rl-limit" issues={limitIssue ? [{ path: 'limit', code: 'invalid', message: limitIssue }] : []} hint="Empty = all tasks">
                  {(p) => <input {...p} className="input mono" value={limit} onChange={(e) => setLimit(e.target.value)} placeholder="all" />}
                </Field>
              </div>
              {configIssues.filter((c) => c !== limitIssue).map((c) => (
                <Banner key={c} tone="warning" title={c} />
              ))}
              <div className="grid grid-3">
                <div>
                  <div className="t-caption">Tasks</div>
                  <div className="t-kpi">{pf ? fmtInt(pf.estimate.tasks_total) : '—'}</div>
                  <div className="t-small t-secondary">models × modes × tasks × seeds</div>
                </div>
                <div>
                  <div className="t-caption">Estimate</div>
                  <div className="t-kpi">{pf ? fmtDuration(pf.estimate.estimated_minutes * 60) : '—'}</div>
                  <div className="t-small t-secondary">service estimate</div>
                </div>
                <div>
                  <div className="t-caption">Seed set</div>
                  <div className="t-kpi">{seedSet}</div>
                </div>
              </div>
              <div className="grid" style={{ gap: 4 }}>
                <div className="row-between">
                  <span className="t-caption">CLI equivalent</span>
                  <CopyButton text={cli} />
                </div>
                <code className="code" style={{ maxHeight: 80 }}>
                  {cli}
                </code>
                {body.suites && suites.length > 1 ? (
                  <span className="t-small t-secondary">The CLI takes a single --suite; this multi-suite subset is available through the Console/API only.</span>
                ) : null}
              </div>
            </>
          )}
        </Card>
        <div className="grid" style={{ alignContent: 'start' }}>
          <Card
            title="Preflight"
            sub={pf ? `Checked ${fmtShortTime(pf.checked_at)}${stale ? ' · re-checking…' : ''}` : pfPending ? 'Checking…' : 'Runs when the configuration is complete'}
            actions={pf ? <StatusBadge status={pfPending ? 'checking' : pf.ok ? 'pass' : 'fail'} label={pfPending ? 'Checking' : pf.ok ? 'Ready' : `${failing.length} failing`} /> : undefined}
          >
            {pfErr ? <ErrorBanner error={pfErr} onRetry={() => void preflight()} what="Preflight" /> : null}
            {!pf && pfPending ? <SkeletonCard rows={5} title={false} /> : null}
            {checks.length ? (
              <ul className="plain-list" aria-label="Preflight checks" aria-busy={pfPending}>
                {checks.map((c) => (
                  <li key={c.name} className="list-row">
                    <div>
                      <span className="t-strong">{CHECK_NAMES[c.name] ?? c.name}</span>
                      <span className="t-small t-secondary">{c.detail}</span>
                    </div>
                    <StatusBadge status={c.status} />
                  </li>
                ))}
              </ul>
            ) : null}
          </Card>
          <Card title="Operator steps" sub="What you will do by hand during the run. Mid-run steps are prompts in the monitor; they never block launch.">
            {pf && (pf.operator_steps ?? []).length ? (
              <ol className="plain-list" style={{ listStyle: 'decimal', paddingLeft: 20 }}>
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
        </div>
      </div>
    </>
  );
}
