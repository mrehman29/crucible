import { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { call, client, type Schemas } from '../../api/client';
import { modelReasoning, modelServing, modelSha, modelTags, type ModelSummary } from '../../api/adapters';
import { useShellData, usePageMeta } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Busy, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtInt, fmtShortTime } from '../../lib/format';
import { TagFilters, matchesTags } from '../common/analysis';

export function checkStatus(m: { last_check?: Schemas['ModelCheckResponse'] | null; reachable?: boolean | null }): string {
  const c = m.last_check;
  if (!c) return 'never';
  if (c.passed) return 'passed';
  const ep = c.checks?.find((x) => x.name === 'endpoint_reachable' || x.name === 'endpoint');
  return ep && ep.status === 'fail' ? 'unreachable' : 'failed';
}

export function ModelsList() {
  usePageMeta([{ label: 'Models' }]);
  const nav = useNavigate();
  const toast = useToast();
  const shell = useShellData();
  const [sp, setSp] = useSearchParams();
  const q = useApi((signal) => call(client.GET('/api/models', { signal })), []);
  const [checking, setChecking] = useState<Set<string>>(new Set());
  const items = useMemo(() => (q.data?.items ?? []) as ModelSummary[], [q.data]);

  const filters: Record<string, string> = {};
  sp.forEach((v, k) => {
    if (k.startsWith('tag.')) filters[k.slice(4)] = v;
  });
  const tagRows = useMemo(() => items.map((m) => ({ ...modelTags(m), ...(modelServing(m).backend ? { backend: String(modelServing(m).backend) } : {}) })), [items]);
  const shown = items.filter((_m, i) => matchesTags(tagRows[i], filters));

  const checkAll = async () => {
    const ids = shown.map((m) => m.id);
    setChecking(new Set(ids));
    let failed = 0;
    // Fan-out: one POST /api/models/{id}/check per model, results applied as they arrive.
    await Promise.all(
      ids.map(async (id) => {
        try {
          const res = await call(client.POST('/api/models/{model_id}/check', { params: { path: { model_id: id } } }));
          if (!res.passed) failed++;
          q.setData((prev) => ({
            items: (prev?.items ?? []).map((m) => (m.id === id ? { ...m, last_check: res, reachable: res.passed } : m)),
          }));
        } catch {
          failed++;
        } finally {
          setChecking((s) => {
            const n = new Set(s);
            n.delete(id);
            return n;
          });
        }
      }),
    );
    shell.refresh();
    toast(failed ? `Checked ${ids.length} models · ${failed} failed` : `Checked ${ids.length} models · all passed`, failed ? 'warning' : 'success');
  };

  if (q.error && !q.data) return <ErrorBanner error={q.error} onRetry={q.reload} what="Models" />;
  if (!q.data) return q.slow ? <Busy busy label="models"><SkeletonCard rows={6} /></Busy> : <div aria-busy="true" />;

  if (items.length === 0) {
    return (
      <>
        <h1 className="sr-only">Models</h1>
        <section className="card">
          <StateMessage
            icon="box"
            title="No models in the registry"
            action={
              <Link className="btn btn-primary" to="/models/new">
                <Icon name="plus" /> Add model
              </Link>
            }
          >
            Each model is one file in models/&lt;id&gt;.yaml. Add one with the form; no code change is needed.
          </StateMessage>
        </section>
      </>
    );
  }

  return (
    <>
      <h1 className="sr-only">Models</h1>
      {q.error ? <ErrorBanner error={q.error} onRetry={q.reload} what="Models" /> : null}
      <div className="row-between">
        <TagFilters
          tagRows={tagRows}
          value={filters}
          onChange={(k, v) => {
            const n = new URLSearchParams(sp);
            if (v === null) n.delete(`tag.${k}`);
            else n.set(`tag.${k}`, v);
            setSp(n, { replace: true });
          }}
        />
        <div className="row">
          <span className="t-small t-secondary" role="status">
            {shown.length === items.length ? `${items.length} models` : `${shown.length} of ${items.length} models`}
          </span>
          <button type="button" className="btn" onClick={() => void checkAll()} disabled={checking.size > 0}>
            <Icon name="refresh" className={checking.size ? 'spin' : undefined} /> Check all
          </button>
          <Link className="btn btn-primary" to="/models/new">
            <Icon name="plus" /> Add model
          </Link>
        </div>
      </div>
      <div className="table-wrap">
        <table className="data">
          <caption className="sr-only">Model registry</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Tags</th>
              <th scope="col">Backend</th>
              <th scope="col" className="num">
                Ctx
              </th>
              <th scope="col">Thinking</th>
              <th scope="col">Used in</th>
              <th scope="col">Last check</th>
              <th scope="col">Checked</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((m) => {
              const s = modelServing(m);
              const tags = modelTags(m);
              const st = checking.has(m.id) ? 'checking' : checkStatus(m);
              const sha = modelSha(m);
              return (
                <tr key={m.id} className="clickable" onClick={() => nav(`/models/${encodeURIComponent(m.id)}`)}>
                  <td>
                    <Link to={`/models/${encodeURIComponent(m.id)}`} onClick={(e) => e.stopPropagation()} className="t-strong" style={{ color: 'var(--color-text-primary)' }}>
                      {m.display_name}
                    </Link>
                    <span className="cell-sub mono">{m.id}</span>
                    {m.error ? <span className="cell-sub t-danger">{m.error}</span> : null}
                  </td>
                  <td>
                    <span className="row" style={{ gap: 4 }}>
                      {Object.entries(tags)
                        .slice(0, 4)
                        .map(([k, v]) => (
                          <span key={k} className="tag" title={`${k}: ${v}`}>
                            {v}
                          </span>
                        ))}
                    </span>
                  </td>
                  <td>{s.backend ?? '—'}</td>
                  <td className="num mono">{fmtInt(s.ctx_len)}</td>
                  <td>{modelReasoning(m).toggle ?? '—'}</td>
                  <td>
                    <span className="truncate" style={{ maxWidth: 140 }} title={(m.used_in ?? []).join(', ')}>
                      {(m.used_in ?? []).join(' · ') || '—'}
                    </span>
                  </td>
                  <td>
                    <span className="row" style={{ gap: 4 }}>
                      <StatusBadge status={st} />
                      {!sha && !m.error ? <StatusBadge status="sha" /> : null}
                    </span>
                  </td>
                  <td className="mono">{fmtShortTime(m.last_check?.checked_at)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="t-small t-secondary" style={{ margin: 0 }}>
        Rows come from GET /api/models (one per models/&lt;model_id&gt;.yaml). Click a row to open the model; tag chips filter by ModelSpec.tags.
      </p>
    </>
  );
}
