import { Link, useParams } from 'react-router-dom';
import { call, client, type Schemas } from '../../api/client';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi, useMutation } from '../../lib/useApi';
import { Banner, Busy, Card, CopyButton, ErrorBanner, SkeletonCard, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtInt, fmtShortTime } from '../../lib/format';
import { endpointDefault } from '../../lib/validation';
import { checkStatus } from './ModelsList';

const CHECK_LABELS: Record<string, string> = {
  endpoint_reachable: 'Endpoint ping',
  model_loaded: 'Loaded model',
  context_length: 'Context',
  thinking_toggle: 'Thinking-toggle test',
  fingerprint: 'Fingerprint',
};
const CHECK_ORDER = Object.keys(CHECK_LABELS);

export function ModelDetail() {
  const { id = '' } = useParams();
  const shell = useShellData();
  const toast = useToast();
  usePageMeta([{ label: 'Models', to: '/models' }, { label: id }]);
  const q = useApi((signal) => call(client.GET('/api/models/{model_id}', { params: { path: { model_id: id } }, signal })), [id]);
  const check = useMutation(async () => {
    const r = await call(client.POST('/api/models/{model_id}/check', { params: { path: { model_id: id } } }));
    q.setData((prev) => (prev ? { ...prev, last_check: r } : prev!));
    shell.refresh();
    toast(r.passed ? 'Check passed' : 'Check failed', r.passed ? 'success' : 'danger');
    return r;
  });

  if (q.error && !q.data) return <ErrorBanner error={q.error} onRetry={q.reload} what={`Model ${id}`} />;
  if (!q.data) return q.slow ? <Busy busy label="model"><SkeletonCard rows={8} /></Busy> : <div aria-busy="true" />;

  const { model: m, last_check: lc, used_in } = q.data;
  const resolved = endpointDefault(m.serving.endpoint);
  const host = shell.hosts.find((h) => h.endpoint === (resolved ?? m.serving.endpoint).replace(/\/$/, ''));
  const hostDown = host && (host.state === 'down' || host.state === 'error');
  const checks = sortChecks(lc?.checks ?? []);

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="t-h1">{m.display_name}</h1>
          <span className="mono t-secondary">{m.id}</span>
          <div className="row">
            {Object.entries(m.tags ?? {}).map(([k, v]) => (
              <span key={k} className="tag">
                {k}: {String(v)}
              </span>
            ))}
          </div>
        </div>
        <div className="row">
          <CopyButton text={`crucible models check ${m.id}`} label="Copy CLI" />
          <Link className="btn" to={`/models/new?from=${encodeURIComponent(m.id)}`}>
            <Icon name="copy" /> Duplicate
          </Link>
          <Link className="btn" to={`/models/${encodeURIComponent(m.id)}/edit`}>
            <Icon name="edit" /> Edit
          </Link>
          <button type="button" className="btn btn-primary" onClick={() => void check.run()} disabled={check.pending}>
            <Icon name="refresh" className={check.pending ? 'spin' : undefined} /> {check.pending ? 'Checking…' : 'Run check'}
          </button>
        </div>
      </div>
      {hostDown ? (
        <Banner tone="danger" title={`Host ${host.name} is ${host.state === 'down' ? 'offline' : 'returning errors'}`}>
          {host.endpoint}
          {host.error ? ` · ${host.error}` : ''}. Checks against this model will fail until the host is reachable.
        </Banner>
      ) : null}
      {check.error ? <ErrorBanner error={check.error} onRetry={() => void check.run()} what="Check" /> : null}
      <div className="grid grid-main-side">
        <div className="grid">
          <Card title="Identity & artifact">
            <dl className="kv">
              <dt>id</dt>
              <dd>{m.id}</dd>
              <dt>display_name</dt>
              <dd>{m.display_name}</dd>
              <dt>license</dt>
              <dd>{m.license}</dd>
              <dt>format</dt>
              <dd>{m.artifact.format}</dd>
              <dt>hf_repo</dt>
              <dd>{m.artifact.hf_repo}</dd>
              <dt>hf_file</dt>
              <dd>{m.artifact.hf_file}</dd>
              <dt>sha256</dt>
              <dd>{m.artifact.sha256 ? m.artifact.sha256 : <StatusBadge status="sha" />}</dd>
            </dl>
          </Card>
          <Card title="Serving">
            <dl className="kv">
              <dt>backend</dt>
              <dd>{m.serving.backend}</dd>
              <dt>engine</dt>
              <dd>{m.serving.engine}</dd>
              <dt>server_model_key</dt>
              <dd>{m.serving.server_model_key}</dd>
              <dt>endpoint (raw)</dt>
              <dd>{m.serving.endpoint}</dd>
              <dt>resolves to</dt>
              <dd>
                {resolved ? `${resolved} (default; the service may override it from a *_ENDPOINT env var)` : m.serving.endpoint}
              </dd>
              <dt>api_key_env</dt>
              <dd>{m.serving.api_key_env ?? '—'}</dd>
              <dt>ctx_len</dt>
              <dd>{fmtInt(m.serving.ctx_len)}</dd>
              <dt>timeout_s</dt>
              <dd>{m.serving.timeout_s ?? '—'}</dd>
            </dl>
          </Card>
          <div className="grid grid-2 stack-md">
            <Card title="Reasoning">
              <dl className="kv">
                <dt>supports_thinking</dt>
                <dd>{String(m.reasoning.supports_thinking)}</dd>
                <dt>toggle</dt>
                <dd>{m.reasoning.toggle}</dd>
                <dt>output</dt>
                <dd>{m.reasoning.output ?? 'auto'}</dd>
                <dt>on</dt>
                <dd>{JSON.stringify(m.reasoning.on ?? {})}</dd>
                <dt>off</dt>
                <dd>{JSON.stringify(m.reasoning.off ?? {})}</dd>
              </dl>
            </Card>
            <Card title="Sampling">
              <SamplingKV label="default" s={m.sampling.default} />
              {m.sampling.thinking_off ? <SamplingKV label="thinking_off" s={m.sampling.thinking_off} /> : null}
            </Card>
          </div>
        </div>
        <div className="grid">
          <Card
            title="Check"
            sub={lc ? `Last run ${fmtShortTime(lc.checked_at)} · POST /api/models/${m.id}/check` : 'Never checked'}
            actions={<StatusBadge status={check.pending ? 'checking' : checkStatus({ last_check: lc })} />}
          >
            {checks.length === 0 ? (
              <p className="t-secondary" style={{ margin: 0 }}>
                Run the check to ping the endpoint, confirm the loaded model, context, thinking toggle and fingerprint.
              </p>
            ) : (
              <ul className="plain-list" aria-label="Check results">
                {checks.map((c) => (
                  <li key={c.name} className="list-row">
                    <div>
                      <span className="t-strong">{CHECK_LABELS[c.name] ?? c.name}</span>
                      <span className="t-small t-secondary">{c.detail}</span>
                    </div>
                    <StatusBadge status={check.pending ? 'checking' : c.status} />
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Used in" sub="Studies that reference this model">
            {used_in && used_in.length ? (
              <ul className="plain-list">
                {used_in.map((s) => (
                  <li key={s} className="list-row">
                    <Link to={`/studies/${encodeURIComponent(s.split(/[\s·:]/)[0])}/edit`}>{s}</Link>
                    <Link className="btn btn-sm" to={`/results/${encodeURIComponent(s.split(/[\s·:]/)[0])}`}>
                      Results
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="t-secondary" style={{ margin: 0 }}>
                Not used in any study yet.
              </p>
            )}
          </Card>
          <Card title="YAML" sub={`models/${m.id}.yaml`}>
            <pre className="yaml-preview" aria-label="Model YAML">
              {q.data.yaml}
            </pre>
          </Card>
        </div>
      </div>
    </>
  );
}

function sortChecks(c: Schemas['CheckItem'][]): Schemas['CheckItem'][] {
  return [...c].sort((a, b) => {
    const ia = CHECK_ORDER.indexOf(a.name);
    const ib = CHECK_ORDER.indexOf(b.name);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
}

function SamplingKV({ label, s }: { label: string; s: Schemas['SamplingParams'] }) {
  return (
    <div className="grid" style={{ gap: 4 }}>
      <div className="t-caption">{label}</div>
      <dl className="kv">
        <dt>temperature</dt>
        <dd>{s.temperature}</dd>
        <dt>top_p</dt>
        <dd>{s.top_p}</dd>
        <dt>top_k</dt>
        <dd>{s.top_k}</dd>
        <dt>min_p</dt>
        <dd>{s.min_p}</dd>
        <dt>max_tokens</dt>
        <dd>{s.max_tokens ?? 'unbounded'}</dd>
      </dl>
    </div>
  );
}
