import { useState } from 'react';
import { call, client, type Schemas } from '../../api/client';
import { mergeProbedEnv, toHost, type HostView } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi, useMutation } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtClock, fmtFixed } from '../../lib/format';

type Env = Schemas['EnvStatusResponse'];

const isDown = (h: HostView) => h.state === 'down' || h.state === 'error';
const modeText = (h: HostView) => `${h.remote ? 'remote' : 'local'}${h.mode ? ` · ${h.mode}` : ''}`;

export function Hosts() {
  usePageMeta([{ label: 'Hosts & backends' }]);
  const shell = useShellData();
  const toast = useToast();
  const q = useApi((signal) => call(client.GET('/api/env', { signal })), []);
  const [selected, setSelected] = useState<string | null>(null);
  const recheck = useMutation(async () => {
    const { result: r, latest } = await shell.checkHosts();
    if (!latest) return; // a newer check already applied its result
    q.setData(r);
    const hosts = (r.hosts ?? []).map(toHost);
    const bad = hosts.filter(isDown).length;
    toast(bad ? `${bad} of ${hosts.length} hosts offline` : `All ${hosts.length} hosts up`, bad ? 'warning' : 'success');
  });

  if (q.error && !q.data) return <ErrorBanner error={q.error} onRetry={q.reload} what="Hosts" />;
  if (!q.data) return q.slow ? <Busy busy label="hosts"><SkeletonCard rows={4} /></Busy> : <div aria-busy="true" />;

  // A later unprobed reload keeps the hosts the last explicit check already verified.
  const env = mergeProbedEnv(q.data, shell.probe) ?? q.data;
  const hosts = (env.hosts ?? []).map(toHost);
  const errors = (
    <>
      {recheck.error ? <ErrorBanner error={recheck.error} onRetry={() => void recheck.run()} what="Re-check" /> : null}
      {q.error ? <ErrorBanner error={q.error} onRetry={q.reload} what="Hosts" /> : null}
    </>
  );

  if (hosts.length === 0) {
    return (
      <>
        <h1 className="sr-only">Hosts & backends</h1>
        {errors}
        <section className="card">
          <StateMessage icon="server" title="No serving hosts">
            Hosts come from model endpoints and the optional hosts.yaml. Add a model to discover its host.
          </StateMessage>
        </section>
      </>
    );
  }

  // ST05: the default serving host (hosts[0]) is offline. Lead with the failure and keep the
  // host list to what is needed to recover.
  if (isDown(hosts[0])) {
    const h = hosts[0];
    return (
      <>
        <h1 className="sr-only">Hosts & backends</h1>
        {errors}
        <Banner
          tone="danger"
          title={`${h.name} is not reachable`}
          action={
            <button type="button" className="btn" onClick={() => void recheck.run()} disabled={recheck.pending}>
              {recheck.pending ? 'Checking…' : 'Check again'}
            </button>
          }
        >
          {h.endpoint} {h.errorDetail ?? h.error ?? (h.httpStatus ? `returned HTTP ${h.httpStatus}` : 'did not answer')}. Runs that need {h.name} wait until it is back.
        </Banner>
        <Card title="Hosts" sub={`GET /api/env${h.checkedAt ? ` · checked ${fmtClock(h.checkedAt)}` : ''}`}>
          <div className="table-wrap">
            <table className="data fixed">
              <caption className="sr-only">Serving hosts</caption>
              <colgroup>
                <col style={{ width: 140 }} />
                <col />
                <col style={{ width: 120 }} />
                <col style={{ width: 260 }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Host</th>
                  <th scope="col">Backend · URL</th>
                  <th scope="col">Status</th>
                  <th scope="col">Detail</th>
                </tr>
              </thead>
              <tbody>
                {hosts.map((x) => (
                  <tr key={x.endpoint}>
                    <td className="t-strong">{x.name}</td>
                    <td className="ellipsis mono">
                      {x.backend} · {x.endpoint}
                    </td>
                    <td>
                      <StatusBadge status={x.state} />
                    </td>
                    <td className="ellipsis">{hostDetail(x, env)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </>
    );
  }

  const sel = hosts.find((h) => h.endpoint === selected) ?? hosts[0];
  const selIndex = hosts.indexOf(sel);

  return (
    <>
      <h1 className="sr-only">Hosts & backends</h1>
      <div className="page-head">
        <p className="page-lede">Endpoints come from model serving blocks. Crucible manages local llama.cpp / vLLM / LM Studio servers and only verifies remote ones.</p>
        <button type="button" className="btn" onClick={() => void recheck.run()} disabled={recheck.pending}>
          <Icon name="refresh" className={recheck.pending ? 'spin' : undefined} /> {recheck.pending ? 'Checking…' : 'Re-check all'}
        </button>
      </div>
      {errors}
      <div className="table-wrap">
        <table className="data fixed">
          <caption className="sr-only">Serving hosts</caption>
          <colgroup>
            <col style={{ width: 130 }} />
            <col style={{ width: 120 }} />
            <col />
            <col style={{ width: 170 }} />
            <col style={{ width: 130 }} />
            <col style={{ width: 210 }} />
            <col style={{ width: 220 }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Host</th>
              <th scope="col">Backend</th>
              <th scope="col">Endpoint</th>
              <th scope="col">Mode</th>
              <th scope="col">Reachability</th>
              <th scope="col">Loaded model</th>
              <th scope="col">API key env var</th>
            </tr>
          </thead>
          <tbody>
            {hosts.map((h) => (
              <tr
                key={h.endpoint}
                className={`clickable${sel.endpoint === h.endpoint ? ' selected' : ''}`}
                onClick={() => setSelected(h.endpoint)}
                aria-selected={sel.endpoint === h.endpoint}
              >
                <td className="clip">
                  <button type="button" className="cell-icon-text t-strong" onClick={() => setSelected(h.endpoint)}>
                    <Icon name="server" />
                    {h.name}
                  </button>
                </td>
                <td className="mono">{h.backend}</td>
                <td className="ellipsis mono">{h.endpoint}</td>
                <td className="ellipsis">{modeText(h)}</td>
                <td className="clip">
                  <StatusBadge status={h.state} label={h.state === 'up' && h.latencyMs !== null ? `Up · ${fmtFixed(h.latencyMs, 0)} ms` : undefined} />
                </td>
                <td className="ellipsis mono">{h.loaded?.model ?? (h.loadedModels.length ? `${h.loadedModels.length} models listed` : '—')}</td>
                <td className="clip">
                  {h.apiKeyEnv ? (
                    <span className="cell-icon-text mono">
                      <Icon name="key" />
                      {h.apiKeyEnv}
                    </span>
                  ) : (
                    <span className="t-secondary">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="hosts-detail">
        <HostDetail h={sel} index={selIndex} env={env} />
        <EngineHistory h={sel} />
        <ApiKeys env={env} />
      </div>
    </>
  );
}

function hostDetail(h: HostView, env: Env): string {
  if (isDown(h)) return h.error ?? (h.httpStatus ? `HTTP ${h.httpStatus}` : 'no answer');
  if (h.apiKeyEnv) {
    const v = (env.env_vars ?? []).find((e) => e.name === h.apiKeyEnv);
    return `key env ${h.apiKeyEnv} · ${v?.is_set ? 'set' : 'not set'}`;
  }
  return h.latencyMs !== null ? `${fmtFixed(h.latencyMs, 0)} ms` : '—';
}

function HostDetail({ h, index, env }: { h: HostView; index: number; env: Env }) {
  const lock = env.gpu_lock as Env['gpu_lock'] & { holder?: unknown };
  const lockText = !lock.configured
    ? 'not configured'
    : lock.locked
      ? typeof lock.holder === 'string'
        ? `held by run ${lock.holder}`
        : 'held'
      : 'free';
  const onServer = h.loadedModels.length
    ? h.loadedModels.map((m) => (h.loaded?.model === m ? `${m} — loaded${h.loaded.ctxLen ? `, ctx ${h.loaded.ctxLen}` : ''}` : `${m} — available`))
    : [h.state === 'unknown' ? 'not checked' : 'none'];
  const rows: [string, string][] = [
    ['backend', [h.backend, h.serverVersion].filter(Boolean).join(' · ')],
    ['engine', h.engineVersion ?? h.versions ?? 'not reported'],
    ['gpu', h.gpu ?? 'not reported'],
    ['mode', `${modeText(h)}${h.mode === 'verify-only' ? ' — load models by hand when prompted' : h.mode === 'managed' ? ' — Crucible starts and stops the server' : ''}`],
    ['GPU lock', lockText],
    ...onServer.map((m, i): [string, string] => [i === 0 ? 'on server' : '​', m]),
  ];
  return (
    <Card className="host-card" title={h.name} sub={`GET /api/env → hosts[${index}]${h.checkedAt ? ` · last checked ${fmtClock(h.checkedAt)}` : ''}`}>
      {rows.map(([k, v], i) => (
        <div className="kv-row" key={i}>
          <span className="kv-key">{k}</span>
          <span className="kv-val mono">{v}</span>
        </div>
      ))}
    </Card>
  );
}

function EngineHistory({ h }: { h: HostView }) {
  const runs = h.engineRuns;
  const current = runs[0]?.engine;
  return (
    <Card className="engine-card" title="Engine history" sub="Engine version seen per run. fairness.same_engine_required compares these before any speed comparison.">
      {runs.length ? (
        <div className="table-wrap" tabIndex={0}>
          <table className="data fixed">
            <caption className="sr-only">Engine version per run</caption>
            <colgroup>
              <col style={{ width: 206 }} />
              <col style={{ width: 134 }} />
              <col style={{ width: 100 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">Engine</th>
                <th scope="col" className="ellipsis">
                  Speed comparable
                </th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r, i) => (
                <tr key={`${r.run}-${i}`}>
                  <td className="mono">{r.run || '—'}</td>
                  <td className="ellipsis">{r.engine}</td>
                  <td className="clip">
                    {i === 0 ? (
                      <StatusBadge status="current" />
                    ) : r.engine === current ? (
                      <StatusBadge status="pass" label="Yes" />
                    ) : (
                      <StatusBadge status="warn" label="No · drift" />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="t-secondary" style={{ margin: 0 }}>
          No results recorded on this host yet.
        </p>
      )}
    </Card>
  );
}

// A consumer is a host name or a "<study> · <field>" reference.
function usedBy(list: string[]): string {
  if (!list.length) return 'not referenced';
  return list.map((u) => (u.includes(' · ') ? u : `used by ${u}`)).join(', ');
}

function ApiKeys({ env }: { env: Env }) {
  const vars = env.env_vars ?? [];
  return (
    <Card className="keys-card" title="API keys" sub="Only env-var names are stored or shown. Values never leave the server.">
      {vars.length ? (
        vars.map((v) => (
          <div className="key-row" key={v.name}>
            <Icon name="key" />
            <div className="key-text">
              <span className="mono">{v.name}</span>
              <span className="t-small t-secondary">{usedBy(v.used_by ?? [])}</span>
            </div>
            <StatusBadge status={v.is_set ? 'set' : 'notset'} label={v.is_set ? (v.count != null ? `Set · ${v.count}` : 'Set') : 'Not set'} />
          </div>
        ))
      ) : (
        <p className="t-secondary" style={{ margin: 0 }}>
          No env vars referenced.
        </p>
      )}
    </Card>
  );
}
