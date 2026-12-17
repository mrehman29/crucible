import { Link, useNavigate } from 'react-router-dom';
import { useShellData, usePageMeta } from '../../app/shellData';
import { runField, runStudy, toStudy, modelServing, modelTags, type HostView } from '../../api/adapters';
import { Banner, Card, Stat, StatusBadge, StateMessage, SkeletonCard, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtInt } from '../../lib/format';
import { useMutation } from '../../lib/useApi';

export function Home() {
  usePageMeta([{ label: 'Home' }]);
  const { models, studies, runs, env, hosts, checkHosts } = useShellData();
  const nav = useNavigate();
  const toast = useToast();
  // The same shell operation as Hosts: the POST result is applied, not just a GET refresh.
  const recheck = useMutation(async () => {
    const { latest } = await checkHosts();
    if (latest) toast('Hosts re-checked');
  });

  if (models === null || studies === null || runs === null || env === null) {
    return (
      <div aria-busy="true" className="grid">
        <span className="sr-only" role="status">Loading home</span>
        <div className="grid grid-4">
          {[0, 1, 2, 3].map((i) => (
            <SkeletonCard key={i} rows={1} />
          ))}
        </div>
        <SkeletonCard rows={3} />
      </div>
    );
  }

  const studyViews = studies.map(toStudy);
  const firstRun = models.length === 0 && runs.length === 0;
  if (firstRun) return <FirstRun hosts={hosts} studies={studyViews.filter((s) => s.name !== '_template').map((s) => s.name)} />;

  const families = new Set(models.map((m) => modelTags(m).family).filter(Boolean));
  const backends = new Set(models.map((m) => modelServing(m).backend).filter(Boolean));
  const up = hosts.filter((h) => h.state === 'up').length;
  const offline = hosts.filter((h) => h.state === 'down' || h.state === 'error');
  const unchecked = hosts.filter((h) => h.state === 'unknown');
  const running = runs.filter((r) => ['running', 'queued', 'preflight'].includes(r.status ?? '')).length;
  const done = runs.filter((r) => r.status === 'done').length;
  const recent = runs.slice(0, 10);
  const listed = studyViews.filter((s) => s.name !== '_template');

  // "Last 7 days" is measured from the newest run start, so the tile does not depend on the viewer's clock.
  const starts = runs.map((r) => Date.parse(runField<string>(r, 'started_at') ?? '')).filter((t) => !Number.isNaN(t));
  const newest = starts.length ? Math.max(...starts) : null;
  const week = newest === null ? runs : runs.filter((r) => newest - Date.parse(runField<string>(r, 'started_at') ?? '') <= 7 * 86400_000);

  // Warnings derived only from /api/env and run state; never invented.
  const drift = hosts.filter((h) => h.driftDetail || new Set(h.engineRuns.map((e) => e.engine)).size > 1);
  const waiting = runs.filter((r) => r.sub_state === 'waiting_operator');

  return (
    <>
      <h1 className="sr-only">Home</h1>
      <div className="kpi-row">
        <Stat label="Studies" value={listed.length} sub={listed.map((s) => s.name).join(' · ') || 'none yet'} />
        <Stat label="Models in registry" value={models.length} sub={`${families.size} families · ${backends.size} backends`} />
        <Stat label={newest === null ? 'Runs' : 'Runs · last 7 days'} value={week.length} sub={`${running} running · ${done} done`} />
        <Stat
          label="Serving hosts"
          value={`${up} / ${hosts.length} up`}
        sub={offline.length ? `${offline.map((h) => `${h.name} (${h.backend})`).join(', ')} offline` : unchecked.length ? `${unchecked.length} host${unchecked.length === 1 ? '' : 's'} not checked yet` : hosts.length ? 'all reachable' : 'no hosts discovered'}
        />
      </div>

      <Card title="Warnings" sub="From GET /api/env and the latest preflight. Dismissed warnings return when the condition changes.">
        {drift.length === 0 && offline.length === 0 && unchecked.length === 0 && waiting.length === 0 ? (
          <Banner tone="success" title="No warnings">
            All discovered hosts are reachable and no run is waiting for the operator.
          </Banner>
        ) : null}
        {unchecked.map((h) => (
          <Banner key={`u-${h.endpoint}`} tone="warning" title={`Host ${h.name} has not been checked`}>
            {h.serverLabel ?? h.backend} at {h.endpoint} has no current reachability result. Re-check hosts before starting a run.
          </Banner>
        ))}
        {drift.map((h) => (
          <Banner
            key={`d-${h.endpoint}`}
            tone="warning"
            title={`Engine version drift on ${h.name}`}
            action={
              <Link className="btn" to="/hosts">
                View hosts
              </Link>
            }
          >
            {h.driftDetail ?? `Results on this host were produced with more than one engine version: ${[...new Set(h.engineRuns.map((e) => e.engine))].join(' · ')}.`} Speed comparisons across these
            runs are refused (fairness.same_engine_required).
          </Banner>
        ))}
        {offline.map((h) => (
          <Banner
            key={`o-${h.endpoint}`}
            tone="danger"
            title={`Host ${h.name} is ${h.state === 'down' ? 'offline' : 'returning errors'}`}
            action={
              <button type="button" className="btn" onClick={() => void recheck.run()} disabled={recheck.pending}>
                {recheck.pending ? 'Checking…' : 'Retry'}
              </button>
            }
          >
            {h.serverLabel ?? h.backend} at {h.endpoint} {h.errorDetail ?? h.error ?? (h.httpStatus ? `returned HTTP ${h.httpStatus}` : 'did not answer')}.
            {h.configuredModels.length ? ` Used by ${h.configuredModels.join(', ')}; its runs cannot start until the host is back.` : ' Runs on this host cannot start until it is back.'}
          </Banner>
        ))}
        {waiting.map((r) => {
          const p = (r.prompt ?? {}) as Record<string, unknown>;
          const host = typeof p.host === 'string' ? p.host : 'The host';
          const loaded = typeof p.loaded_label === 'string' ? p.loaded_label : null;
          const expected = typeof p.expected_label === 'string' ? p.expected_label : typeof p.server_model_key === 'string' ? p.server_model_key : 'the expected model';
          const title = loaded ? `${host} has ${loaded} loaded; next run step expects ${expected}` : `Run ${r.run_id} is waiting for the operator`;
          const app = p.backend === 'lmstudio' ? ' in LM Studio' : '';
          return (
            <Banner
              key={`w-${r.run_id}`}
              tone="warning"
              title={title}
              action={
                <Link className="btn" to={`/runs/${encodeURIComponent(r.run_id)}`}>
                  View run
                </Link>
              }
            >
              {title} · View run ({r.run_id}). Load {expected}
              {app}, then Retry/View.
            </Banner>
          );
        })}
        {recheck.error ? <Banner tone="danger" title="Re-check failed">{recheck.error.message}</Banner> : null}
      </Card>

      <div className="home-lower">
        <Card
          className="home-runs"
          title="Recent runs"
          sub="GET /api/runs?limit=10"
          actions={
            <Link className="btn" to="/runs/new">
              <Icon name="play" /> New run
            </Link>
          }
        >
          {recent.length === 0 ? (
            <StateMessage icon="play" title="No runs yet" action={<Link className="btn btn-primary" to="/runs/new">Open run launcher</Link>}>
              Launch a run from a valid study.
            </StateMessage>
          ) : (
            <div className="table-wrap">
              <table className="data fixed">
                <caption className="sr-only">Recent runs</caption>
                <colgroup>
                  <col style={{ width: 236 }} />
                  <col style={{ width: 96 }} />
                  <col style={{ width: 84 }} />
                  <col style={{ width: 132 }} />
                  <col />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">Run</th>
                    <th scope="col">Study</th>
                    <th scope="col">Seeds</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="num">
                      Tasks
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {recent.map((r) => {
                    const limit = runField<number>(r, 'limit');
                    return (
                      <tr key={r.run_id} className="clickable" onClick={() => nav(`/runs/${encodeURIComponent(r.run_id)}`)}>
                        <td className="ellipsis">
                          <Link className="mono link-plain" to={`/runs/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()}>
                            {r.run_id}
                          </Link>
                        </td>
                        <td className="ellipsis">{runStudy(r)}</td>
                        <td className="clip">
                          {r.seed_set === 'private' ? (
                            <span className="cell-icon-text t-secondary">
                              <Icon name="lock" />
                              <span className="t-small">private</span>
                            </span>
                          ) : (
                            r.seed_set
                          )}
                        </td>
                        <td className="clip">
                          <StatusBadge status={r.status ?? ''} />
                        </td>
                        <td className="ellipsis">
                          {fmtInt(runField<number>(r, 'tasks_done'))} / {fmtInt(runField<number>(r, 'tasks_total'))}
                          {limit ? ` · limit ${limit}` : ''}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <div className="home-side">
          <Card title="Studies" sub="GET /api/studies">
            {listed.length === 0 ? (
              <StateMessage icon="flask" title="No studies" action={<Link className="btn" to="/studies">New study</Link>} />
            ) : (
              listed.map((s) => {
                const n = s.labels.length;
                const kind = s.backend === 'mock' ? `${n} mock model${n === 1 ? '' : 's'}` : `${n} model${n === 1 ? '' : 's'}`;
                return (
                  <div key={s.name} className="list-row">
                    <div>
                      <Link to={`/studies/${encodeURIComponent(s.name)}/edit`} className="t-strong link-plain">
                        {s.name}
                      </Link>
                      <span className="t-small t-secondary">
                        {kind} · {s.suites.length} suites · {s.comparisons} comparison{s.comparisons === 1 ? '' : 's'}
                      </span>
                    </div>
                    <StatusBadge status={s.error ? 'invalid' : 'valid'} />
                  </div>
                );
              })
            )}
          </Card>
          <Card title="Serving hosts" sub="GET /api/env">
            <HostList hosts={hosts} />
          </Card>
        </div>
      </div>
    </>
  );
}

function HostList({ hosts }: { hosts: HostView[] }) {
  if (!hosts.length) return <p className="t-secondary">No hosts discovered. Add a model or a hosts.yaml entry.</p>;
  return (
    <>
      {hosts.map((h) => {
        const extra = h.statusDetail
          ? h.statusDetail
          : h.loaded
            ? `loaded: ${h.loaded.modelId ?? h.loaded.model}`
            : h.apiKeyEnv
              ? `key env: ${h.apiKeyEnv}`
              : null;
        return (
          <div key={h.endpoint} className="list-row">
            <Icon name="server" />
            <div style={{ flex: 1 }}>
              <span className="t-strong">{h.name}</span>
              <span className="t-small t-secondary">
                {h.backend} · {h.remote ? 'remote' : 'local'}
                {extra ? ` · ${extra}` : ''}
              </span>
            </div>
            <StatusBadge status={h.state} />
          </div>
        );
      })}
    </>
  );
}

/** ST02: nothing has run yet → three-step checklist; each step unlocks the next. */
function FirstRun({ hosts, studies }: { hosts: HostView[]; studies: string[] }) {
  const reachable = hosts.filter((h) => h.state === 'up').length;
  const steps = [
    {
      what: 'Add a host or backend',
      detail: reachable ? `GET /api/env shows ${reachable} reachable backend${reachable === 1 ? '' : 's'}` : 'GET /api/env shows no reachable backend',
      status: reachable ? 'done' : 'todo',
      action: 'Open Hosts',
      to: '/hosts',
    },
    { what: 'Add a model and run its check', detail: '0 models in models/', status: reachable ? 'todo' : 'waiting', action: 'Add model', to: '/models/new' },
    {
      what: 'Pick a study and launch a smoke run',
      detail: studies.length ? `studies/${studies[0]}/study.yaml found` : 'No study under studies/ yet',
      status: 'waiting',
      action: 'Run launcher',
      to: '/runs/new',
    },
  ];
  return (
    <>
      <h1 className="t-h1">Welcome to Crucible</h1>
      <p className="t-secondary" style={{ margin: 0 }}>
        Nothing has run yet. Three steps get you to a first result.
      </p>
      <Card title="Get started" sub="Each step unlocks the next">
        <div className="table-wrap">
          <table className="data fixed">
            <caption className="sr-only">First-run checklist</caption>
            <colgroup>
              <col style={{ width: 60 }} />
              <col />
              <col style={{ width: 120 }} />
              <col style={{ width: 180 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Step</th>
                <th scope="col">What</th>
                <th scope="col">Status</th>
                <th scope="col">
                  <span className="sr-only">Action</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {steps.map((st, i) => (
                <tr key={st.what}>
                  <td className="t-h3">{i + 1}</td>
                  <td className="ellipsis">
                    <span className="cell-main t-strong">{st.what}</span>
                    <span className="cell-sub">{st.detail}</span>
                  </td>
                  <td className="clip">
                    <StatusBadge status={st.status} />
                  </td>
                  <td className="clip">
                    {st.status === 'waiting' ? (
                      <button type="button" className="btn" disabled>
                        <Icon name="chevronRight" /> {st.action}
                      </button>
                    ) : (
                      <Link className={`btn${st.status === 'todo' ? ' btn-primary' : ''}`} to={st.to}>
                        <Icon name="chevronRight" /> {st.action}
                      </Link>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
