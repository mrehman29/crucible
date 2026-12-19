import type { ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { call, client, type Schemas } from '../../api/client';
import { analysisEfficiency, analysisRows } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi, useMutation } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtCIRange, fmtFixed, fmtScore, fmtShortTime } from '../../lib/format';
import { endpointDefault } from '../../lib/validation';

const CHECK_LABELS: Record<string, string> = {
  endpoint_reachable: 'Endpoint reachable',
  model_loaded: 'Right model loaded',
  context_length: 'Context length',
  thinking_toggle: 'Thinking toggle',
  fingerprint: 'Fingerprint',
};
const CHECK_ORDER = Object.keys(CHECK_LABELS);
const PASS = new Set(['pass', 'passed', 'ok']);

/** `9f3c41d0…7be2e21a`: enough of the digest to compare by eye. */
function shortSha(sha: string): string {
  return sha.length > 20 ? `${sha.slice(0, 8)}…${sha.slice(-8)}` : sha;
}

/** `{ enable_thinking: true }`: the request fragment as the operator would write it. */
function fragment(o: Record<string, unknown> | undefined): string {
  const e = Object.entries(o ?? {});
  return e.length ? `{ ${e.map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(', ')} }` : '{}';
}

function samplingText(s: Schemas['SamplingParams']): string {
  const parts = [`T ${s.temperature}`, `top_p ${s.top_p}`, `top_k ${s.top_k}`, `min_p ${fmtFixed(s.min_p, 1)}`];
  if (s.max_tokens != null) parts.push(`max_tokens ${s.max_tokens}`);
  return parts.join(' · ');
}

function KV({ k, children, wide, plain }: { k: string; children: ReactNode; wide?: boolean; plain?: boolean }) {
  return (
    <div className={`kv-row${wide ? ' kv-wide' : ''}`}>
      <span className="kv-key">{k}</span>
      <span className={`kv-val${plain ? ' kv-plain' : ' mono'}`}>{children}</span>
    </div>
  );
}

export function ModelDetail() {
  const { id = '' } = useParams();
  const shell = useShellData();
  const toast = useToast();
  usePageMeta([{ label: 'Models', to: '/models' }, { label: id }]);
  const q = useApi((signal) => call(client.GET('/api/models/{model_id}', { params: { path: { model_id: id } }, signal })), [id]);
  // "Used in" entries are "<study> · <label>"; the first study's analysis supplies score and S6 efficiency.
  const first = (q.data?.used_in ?? [])[0] ?? '';
  const [study, label] = first.split(' · ');
  const a = useApi(
    (signal) => (study ? call(client.GET('/api/analysis/{study}', { params: { path: { study } }, signal })) : Promise.resolve(null)),
    [study],
  );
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
  const host =
    shell.hosts.find((h) => h.loadedModels.includes(m.serving.server_model_key)) ??
    shell.hosts.find((h) => h.endpoint === (endpointDefault(m.serving.endpoint) ?? m.serving.endpoint).replace(/\/$/, ''));
  const resolved = host ? `${host.endpoint} (${host.name})` : (endpointDefault(m.serving.endpoint) ?? m.serving.endpoint);
  const hostDown = host && (host.state === 'down' || host.state === 'error');
  const checks = sortChecks(lc?.checks ?? []);
  const passed = checks.filter((c) => PASS.has(c.status)).length;

  const analysis = a.data;
  const row = analysis && label ? analysisRows(analysis, 'on').find((r) => r.label === label) : undefined;
  const eff = analysis && label ? analysisEfficiency(analysis).find((r) => r.label === label) : undefined;
  const vramTotal = analysis && label ? (((analysis.efficiency ?? {}) as Record<string, Record<string, unknown>>)[label]?.vram_total_gb as number | undefined) : undefined;

  return (
    <>
      <div className="page-head">
        <div className="page-title">
          <h1 className="t-h1">{m.display_name}</h1>
          <span className="mono t-small t-secondary">models/{m.id}.yaml</span>
        </div>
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
      {hostDown ? (
        <Banner tone="danger" title={`Host ${host.name} is ${host.state === 'down' ? 'offline' : 'returning errors'}`}>
          {host.endpoint}
          {host.error ? ` · ${host.error}` : ''}. Checks against this model will fail until the host is reachable.
        </Banner>
      ) : null}
      {check.error ? <ErrorBanner error={check.error} onRetry={() => void check.run()} what="Check" /> : null}
      <div className="detail-body">
        <div className="detail-main">
          <Card title="Identity & tags">
            <KV k="id" wide>
              {m.id}
            </KV>
            <KV k="display_name" wide plain>
              {m.display_name}
            </KV>
            <div className="tag-wrap">
              {Object.entries(m.tags ?? {}).map(([k, v]) => (
                <span key={k} className="tag-chip">
                  <span className="chip-key">{k}</span>
                  <span>{String(v)}</span>
                </span>
              ))}
            </div>
          </Card>
          <div className="detail-pair">
            <Card title="Artifact">
              <KV k="format">{m.artifact.format}</KV>
              <KV k="hf_repo">{m.artifact.hf_repo}</KV>
              <KV k="hf_file">{m.artifact.hf_file}</KV>
              <KV k="sha256">{m.artifact.sha256 ? shortSha(m.artifact.sha256) : <StatusBadge status="sha" />}</KV>
              <KV k="license">{m.license}</KV>
            </Card>
            <Card title="Serving">
              <KV k="backend">{m.serving.backend}</KV>
              <KV k="engine">{m.serving.engine}</KV>
              <KV k="server_model_key">{m.serving.server_model_key}</KV>
              <KV k="endpoint">{m.serving.endpoint}</KV>
              <KV k="resolves to">{resolved}</KV>
              <KV k="api_key_env">{m.serving.api_key_env ?? 'null — no key needed'}</KV>
              <KV k="ctx_len">{m.serving.ctx_len}</KV>
            </Card>
          </div>
          <div className="detail-pair">
            <Card title="Reasoning">
              <KV k="supports_thinking">{String(m.reasoning.supports_thinking)}</KV>
              <KV k="toggle">{m.reasoning.toggle}</KV>
              <KV k="on">{fragment(m.reasoning.on)}</KV>
              <KV k="off">{fragment(m.reasoning.off)}</KV>
              <KV k="output">{m.reasoning.output ?? 'auto'}</KV>
            </Card>
            <Card title="Sampling">
              <KV k="default">{samplingText(m.sampling.default)}</KV>
              <KV k="thinking_off">{m.sampling.thinking_off ? samplingText(m.sampling.thinking_off) : 'null (uses default)'}</KV>
            </Card>
          </div>
        </div>
        <div className="detail-side">
          <Card
            title="Check"
            sub={lc ? `POST /api/models/{id}/check · last run ${fmtShortTime(lc.checked_at)} · ${passed} of ${checks.length} passed` : 'POST /api/models/{id}/check · never run'}
          >
            {checks.length === 0 ? (
              <p className="t-secondary" style={{ margin: 0 }}>
                Run the check to ping the endpoint, confirm the loaded model, context, thinking toggle and fingerprint.
              </p>
            ) : (
              checks.map((c) => {
                const ok = PASS.has(c.status);
                return (
                  <div key={c.name} className="check-row">
                    <Icon name={ok ? 'checkCircle' : 'xCircle'} className={ok ? 'status-success' : 'status-danger'} />
                    <div className="check-text">
                      <span className="t-strong">{CHECK_LABELS[c.name] ?? c.name}</span>
                      <span className="t-small t-secondary">{c.detail}</span>
                    </div>
                    <StatusBadge status={check.pending ? 'checking' : c.status === 'pass' ? 'passed' : c.status} />
                  </div>
                );
              })
            )}
            <div className="cli-line">
              <Icon name="terminal" />
              <code>crucible models check {m.id}</code>
            </div>
          </Card>
          <Card title="Used in" sub="Studies that reference this model id">
            {used_in && used_in.length ? (
              used_in.map((u) => {
                const [s, l] = u.split(' · ');
                const score = s === study && row ? row.crucible : null;
                return (
                  <div key={u} className="list-row">
                    <div style={{ flex: 1 }}>
                      <span className="t-strong">{l ? `${s} · label ${l}` : s}</span>
                      <span className="t-small t-secondary">
                        {score && score.score !== null
                          ? `Crucible Score ${fmtScore(score.score)}${score.ci ? ` (95% CI ${fmtCIRange(score.ci)})` : ''} · thinking on${analysis?.run_id ? ` · run ${analysis.run_id}` : ''}`
                          : 'No analysed run yet'}
                      </span>
                    </div>
                    <Link className="btn btn-ghost" to={`/results/${encodeURIComponent(s)}`}>
                      <Icon name="chevronRight" /> Results
                    </Link>
                  </div>
                );
              })
            ) : (
              <p className="t-secondary" style={{ margin: 0 }}>
                Not used in any study yet.
              </p>
            )}
          </Card>
          {eff ? (
            <Card title="Efficiency (S6, thinking on)">
              <KV k="gen tok/s" wide>
                {fmtFixed(eff.genTokS, 1)}
                {eff.runs ? ` (mean from filtered records; ${eff.runs} S6 records)` : ''}
              </KV>
              <KV k="TTFT" wide>
                {fmtFixed(eff.ttftS, 2, ' s')}
              </KV>
              <KV k="peak VRAM" wide>
                {fmtFixed(eff.peakVramGb, 1, ' GB')}
                {vramTotal ? ` of ${vramTotal} GB` : ''}
              </KV>
              <KV k="CPU offload" wide>
                {eff.offloadLayers ? `${eff.offloadLayers} layers — see Efficiency` : 'none'}
              </KV>
            </Card>
          ) : null}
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
