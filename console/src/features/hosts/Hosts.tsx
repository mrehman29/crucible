import { useState } from 'react';
import { call, client } from '../../api/client';
import { toHost, type HostView } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi, useMutation } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtFixed } from '../../lib/format';

export function Hosts() {
  usePageMeta([{ label: 'Hosts & backends' }]);
  const shell = useShellData();
  const toast = useToast();
  const q = useApi((signal) => call(client.GET('/api/env', { signal })), []);
  const [selected, setSelected] = useState<string | null>(null);
  const recheck = useMutation(async () => {
    const r = await call(client.POST('/api/env/check'));
    q.setData(r);
    shell.refresh();
    const hosts = (r.hosts ?? []).map(toHost);
    const bad = hosts.filter((h) => h.state === 'down' || h.state === 'error').length;
    toast(bad ? `${bad} of ${hosts.length} hosts offline` : `All ${hosts.length} hosts up`, bad ? 'warning' : 'success');
  });

  if (q.error && !q.data) return <ErrorBanner error={q.error} onRetry={q.reload} what="Hosts" />;
  if (!q.data) return q.slow ? <Busy busy label="hosts"><SkeletonCard rows={4} /></Busy> : <div aria-busy="true" />;

  const env = q.data;
  const hosts = (env.hosts ?? []).map(toHost);
  const offline = hosts.filter((h) => h.state === 'down' || h.state === 'error');
  const allOffline = hosts.length > 0 && offline.length === hosts.length;
  const sel = hosts.find((h) => h.endpoint === selected) ?? offline[0] ?? hosts[0];

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="t-h1">Hosts & backends</h1>
          <span className="t-small t-secondary">
            GET /api/env · hosts from hosts.yaml and model endpoints. Status is “Not checked” until a re-check probes each endpoint.
          </span>
        </div>
        <button type="button" className="btn" onClick={() => void recheck.run()} disabled={recheck.pending}>
          <Icon name="refresh" className={recheck.pending ? 'spin' : undefined} /> {recheck.pending ? 'Checking…' : 'Re-check all'}
        </button>
      </div>
      {recheck.error ? <ErrorBanner error={recheck.error} onRetry={() => void recheck.run()} what="Re-check" /> : null}
      {q.error ? <ErrorBanner error={q.error} onRetry={q.reload} what="Hosts" /> : null}
      {allOffline ? (
        <Banner tone="danger" title="All serving hosts are offline">
          No configured endpoint answered. The Crucible service itself is running; start the model servers, then Re-check all.
        </Banner>
      ) : (
        offline.map((h) => (
          <Banner key={h.endpoint} tone="danger" title={`Host ${h.name} is ${h.state === 'down' ? 'offline' : 'returning errors'}`}>
            {h.backend} at {h.endpoint}
            {h.error ? ` · ${h.error}` : h.httpStatus ? ` · HTTP ${h.httpStatus}` : ''}. Runs that use it cannot start until it is back.
          </Banner>
        ))
      )}
      {hosts.length === 0 ? (
        <section className="card">
          <StateMessage icon="server" title="No serving hosts">
            Hosts come from model endpoints and the optional hosts.yaml. Add a model to discover its host.
          </StateMessage>
        </section>
      ) : (
        <div className="table-wrap">
          <table className="data">
            <caption className="sr-only">Serving hosts</caption>
            <thead>
              <tr>
                <th scope="col">Host</th>
                <th scope="col">Endpoint</th>
                <th scope="col">Backend</th>
                <th scope="col">Mode</th>
                <th scope="col">Reachability</th>
                <th scope="col" className="num">
                  Latency
                </th>
                <th scope="col">Loaded model</th>
                <th scope="col">API key env</th>
              </tr>
            </thead>
            <tbody>
              {hosts.map((h) => (
                <tr
                  key={h.endpoint}
                  className={`clickable${sel?.endpoint === h.endpoint ? ' selected' : ''}`}
                  onClick={() => setSelected(h.endpoint)}
                  aria-selected={sel?.endpoint === h.endpoint}
                >
                  <td>
                    <button type="button" className="btn btn-ghost" style={{ padding: 0, height: 'auto', color: 'var(--color-text-primary)' }} onClick={() => setSelected(h.endpoint)}>
                      {h.name}
                    </button>
                  </td>
                  <td className="mono">{h.endpoint}</td>
                  <td>{h.backend}</td>
                  <td>
                    {h.remote ? 'remote' : 'local'}
                    {h.mode ? ` · ${h.mode}` : ''}
                  </td>
                  <td>
                    <StatusBadge status={h.state} />
                  </td>
                  <td className="num mono">{h.latencyMs !== null ? `${fmtFixed(h.latencyMs, 0)} ms` : '—'}</td>
                  <td className="mono">{h.loadedModels.join(', ') || '—'}</td>
                  <td className="mono">{h.apiKeyEnv ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="grid grid-2 stack-md">
        {sel ? <HostDetail h={sel} /> : <div />}
        <div className="grid">
          <Card title="API keys and secrets" sub="Env-var names only; values are never sent to the browser.">
            {env.env_vars && env.env_vars.length ? (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Variable</th>
                      <th scope="col">Used by</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {env.env_vars.map((v) => (
                      <tr key={v.name}>
                        <td className="mono">{v.name}</td>
                        <td className="t-small">{(v.used_by ?? []).join(', ') || '—'}</td>
                        <td>
                          <StatusBadge status={v.is_set ? 'set' : 'notset'} label={v.is_set ? (v.count != null ? `Set · ${v.count} values` : 'Set') : 'Not set'} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="t-secondary" style={{ margin: 0 }}>
                No env vars referenced.
              </p>
            )}
          </Card>
          <Card title="GPU lock">
            <div className="list-row">
              <div>
                <span className="t-strong">CRUCIBLE_GPU_LOCK</span>
                <span className="t-small t-secondary">{env.gpu_lock.configured ? 'Configured (path not shown)' : 'Not configured: runs do not take a GPU lock'}</span>
              </div>
              <StatusBadge
                status={!env.gpu_lock.configured ? 'unknown' : env.gpu_lock.locked ? 'warn' : 'pass'}
                label={!env.gpu_lock.configured ? 'n/a' : env.gpu_lock.locked ? 'Held' : 'Free'}
              />
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}

function HostDetail({ h }: { h: HostView }) {
  return (
    <Card title={`Host detail · ${h.name}`} sub={h.endpoint}>
      <dl className="kv">
        <dt>backend</dt>
        <dd>{h.backend}</dd>
        <dt>mode</dt>
        <dd>{h.mode ?? `${h.remote ? 'remote' : 'local'} (managed/verify-only mode not reported by API)`}</dd>
        <dt>status</dt>
        <dd>
          <StatusBadge status={h.state} />
        </dd>
        <dt>versions</dt>
        <dd>{h.versions ?? 'not reported by API'}</dd>
        <dt>GPU</dt>
        <dd>{h.gpu ?? 'not reported by API'}</dd>
        <dt>models on server</dt>
        <dd>{h.loadedModels.join(', ') || (h.state === 'unknown' ? 'not checked' : 'none')}</dd>
        <dt>configured models</dt>
        <dd>{h.configuredModels.join(', ') || '—'}</dd>
        <dt>engine history</dt>
        <dd>{h.engineHistory.length ? h.engineHistory.join(' → ') : 'no results recorded on this host yet'}</dd>
        {h.engineHistory.length > 1 ? (
          <>
            <dt>drift</dt>
            <dd>
              <StatusBadge status="warn" label="Engine version drift" />
            </dd>
          </>
        ) : null}
      </dl>
    </Card>
  );
}
