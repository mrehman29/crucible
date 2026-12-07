import { Link, useNavigate } from 'react-router-dom';
import { useShellData, usePageMeta } from '../../app/shellData';
import { call, client } from '../../api/client';
import { runField, runStudy, toStudy, modelServing, modelTags, type HostView } from '../../api/adapters';
import { Banner, Card, Stat, StatusBadge, StateMessage, SkeletonCard, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtInt } from '../../lib/format';
import { useMutation } from '../../lib/useApi';

export function Home() {
  usePageMeta([{ label: 'Home' }]);
  const { models, studies, runs, env, hosts, refresh } = useShellData();
  const nav = useNavigate();
  const toast = useToast();
  const recheck = useMutation(async () => {
    await call(client.POST('/api/env/check'));
    refresh();
    toast('Hosts re-checked');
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
  const firstRun = hosts.length === 0 && models.length === 0 && runs.length === 0;
  if (firstRun) return <FirstRun />;

  const families = new Set(models.map((m) => modelTags(m).family).filter(Boolean));
  const backends = new Set(models.map((m) => modelServing(m).backend).filter(Boolean));
  const up = hosts.filter((h) => h.state === 'up').length;
  const offline = hosts.filter((h) => h.state === 'down' || h.state === 'error');
  const running = runs.filter((r) => ['running', 'queued', 'preflight'].includes(r.status ?? '')).length;
  const done = runs.filter((r) => r.status === 'done').length;
  const recent = runs.slice(0, 10);

  // Warnings derived only from /api/env and run state; never invented.
  const drift = hosts.filter((h) => h.engineHistory.length > 1);
  const waiting = runs.filter((r) => r.sub_state === 'waiting_operator');

  return (
    <>
      <h1 className="sr-only">Home</h1>
      <div className="grid grid-4">
        <Stat label="Studies" value={studyViews.length} sub={studyViews.map((s) => s.name).join(' · ') || 'none yet'} />
        <Stat label="Models in registry" value={models.length} sub={`${families.size} families · ${backends.size} backends`} />
        <Stat label="Runs" value={runs.length} sub={`${running} running · ${done} done`} />
        <Stat
          label="Serving hosts"
          value={`${up} / ${hosts.length} up`}
          sub={offline.length ? `${offline.map((h) => `${h.name} (${h.backend})`).join(', ')} offline` : hosts.some((h) => h.state === 'unknown') ? 'some hosts not checked yet' : 'all reachable'}
        />
      </div>

      <Card title="Warnings" sub="From GET /api/env and run state. Warnings return while the condition holds.">
        {drift.length === 0 && offline.length === 0 && waiting.length === 0 ? (
          <Banner tone="success" title="No warnings">
            All checked hosts are reachable and no run is waiting for the operator.
          </Banner>
        ) : null}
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
            Results on this host were produced with more than one engine version: {h.engineHistory.join(' · ')}. Speed comparisons across these runs are refused when
            fairness.same_engine_required is set.
          </Banner>
        ))}
        {offline.map((h) => (
          <Banner
            key={`o-${h.endpoint}`}
            tone="danger"
            title={`Host ${h.name} is ${h.state === 'down' ? 'offline' : 'returning errors'}`}
            action={
              <button type="button" className="btn" onClick={() => void recheck.run()} disabled={recheck.pending}>
                <Icon name="refresh" className={recheck.pending ? 'spin' : undefined} /> Retry
              </button>
            }
          >
            {h.backend} at {h.endpoint}
            {h.error ? ` · ${h.error}` : h.httpStatus ? ` · HTTP ${h.httpStatus}` : ''}
            {h.configuredModels.length ? ` · used by ${h.configuredModels.join(', ')}` : ''}. Runs on this host cannot start until it is back.
          </Banner>
        ))}
        {waiting.map((r) => {
          const p = r.prompt as Record<string, unknown> | null;
          return (
            <Banner
              key={`w-${r.run_id}`}
              tone="warning"
              title={`Run ${r.run_id} is waiting for the operator`}
              action={
                <Link className="btn" to={`/runs/${encodeURIComponent(r.run_id)}`}>
                  View run
                </Link>
              }
            >
              {p?.server_model_key ? `Expected model ${String(p.server_model_key)} at ${String(p.host ?? '')}. ` : ''}
              {p?.reason ? `Found: ${String(p.reason)}. ` : ''}Load the expected model, then Continue from the run monitor.
            </Banner>
          );
        })}
        {recheck.error ? <Banner tone="danger" title="Re-check failed">{recheck.error.message}</Banner> : null}
      </Card>

      <div className="grid grid-main-side">
        <Card
          title="Recent runs"
          sub="GET /api/runs"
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
              <table className="data">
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
                  {recent.map((r) => (
                    <tr key={r.run_id} className="clickable" onClick={() => nav(`/runs/${encodeURIComponent(r.run_id)}`)}>
                      <td>
                        <Link className="mono" to={`/runs/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()}>
                          {r.run_id}
                        </Link>
                      </td>
                      <td>{runStudy(r)}</td>
                      <td>
                        {r.seed_set === 'private' ? (
                          <span className="row t-secondary">
                            <Icon name="lock" size={14} /> private
                          </span>
                        ) : (
                          r.seed_set
                        )}
                      </td>
                      <td>
                        <StatusBadge status={r.sub_state === 'waiting_operator' ? 'waiting_operator' : (r.status ?? '')} />
                      </td>
                      <td className="num">
                        {fmtInt(runField<number>(r, 'tasks_done'))} / {fmtInt(runField<number>(r, 'tasks_total'))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <div className="grid">
          <Card title="Studies" sub="GET /api/studies">
            {studyViews.length === 0 ? (
              <StateMessage icon="flask" title="No studies" action={<Link className="btn" to="/studies">New study</Link>} />
            ) : (
              <ul className="plain-list">
                {studyViews.map((s) => (
                  <li key={s.name} className="list-row">
                    <div>
                      <Link to={`/studies/${encodeURIComponent(s.name)}/edit`} className="t-strong">
                        {s.name}
                      </Link>
                      <span className="t-small t-secondary">
                        {s.labels.length} models · {s.suites.length} suites · {s.comparisons} comparisons
                      </span>
                    </div>
                    <StatusBadge status={s.error ? 'invalid' : 'valid'} />
                  </li>
                ))}
              </ul>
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
    <ul className="plain-list">
      {hosts.map((h) => (
        <li key={h.endpoint} className="list-row">
          <Icon name="server" />
          <div style={{ flex: 1 }}>
            <span className="t-strong">{h.name}</span>
            <span className="t-small t-secondary">
              {h.backend} · {h.remote ? 'remote' : 'local'}
              {h.loadedModels.length ? ` · loaded: ${h.loadedModels.join(', ')}` : ''}
              {h.apiKeyEnv ? ` · key env: ${h.apiKeyEnv}` : ''}
            </span>
          </div>
          <StatusBadge status={h.state} />
        </li>
      ))}
    </ul>
  );
}

/** ST02: no hosts, no models, no runs → three-step checklist; later steps disabled. */
function FirstRun() {
  return (
    <section className="card" aria-labelledby="first-run" style={{ maxWidth: 760 }}>
      <h1 className="t-h1" id="first-run">
        Welcome to Crucible
      </h1>
      <p className="t-secondary" style={{ margin: 0 }}>
        Nothing is configured yet. Do these three steps in order; each step unlocks the next.
      </p>
      <ol className="checklist" aria-label="First-run checklist">
        <li>
          <span className="step-num">1</span>
          <div style={{ flex: 1 }}>
            <div className="t-strong">Add a model</div>
            <div className="t-small t-secondary">One form writes models/&lt;id&gt;.yaml; its endpoint becomes a serving host.</div>
          </div>
          <Link className="btn btn-primary" to="/models/new">
            <Icon name="plus" /> Add model
          </Link>
        </li>
        <li aria-disabled="true">
          <span className="step-num">2</span>
          <div style={{ flex: 1 }}>
            <div className="t-strong">Build a study</div>
            <div className="t-small t-secondary">Available after a model exists.</div>
          </div>
          <button type="button" className="btn" disabled>
            New study
          </button>
        </li>
        <li aria-disabled="true">
          <span className="step-num">3</span>
          <div style={{ flex: 1 }}>
            <div className="t-strong">Launch a run</div>
            <div className="t-small t-secondary">Available after a valid study exists.</div>
          </div>
          <button type="button" className="btn" disabled>
            Run launcher
          </button>
        </li>
      </ol>
    </section>
  );
}
