import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, call, client } from '../../api/client';
import { runStudy, toStudy } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, Field, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { STUDY_NAME_RE } from '../../lib/validation';

export function StudiesList() {
  usePageMeta([{ label: 'Studies' }]);
  const nav = useNavigate();
  const toast = useToast();
  const shell = useShellData();
  const q = useApi((signal) => call(client.GET('/api/studies', { signal })), []);
  const [name, setName] = useState('');
  const [from, setFrom] = useState('_template');
  const [createErr, setCreateErr] = useState<ApiError | null>(null);
  const [pending, setPending] = useState(false);
  const [touched, setTouched] = useState(false);

  if (q.error && !q.data) return <ErrorBanner error={q.error} onRetry={q.reload} what="Studies" />;
  if (!q.data) return q.slow ? <Busy busy label="studies"><SkeletonCard rows={4} /></Busy> : <div aria-busy="true" />;

  const studies = (q.data.items ?? []).map((s) => toStudy(s));
  const names = studies.map((s) => s.name);
  const nameIssue = !STUDY_NAME_RE.test(name)
    ? 'Use lowercase letters, digits, dash and underscore'
    : names.includes(name)
      ? `Study ${name} already exists`
      : null;
  const lastRun = (n: string) => (shell.runs ?? []).find((r) => runStudy(r) === n);

  const create = async () => {
    setTouched(true);
    if (nameIssue) return;
    setPending(true);
    setCreateErr(null);
    try {
      await call(client.POST('/api/studies', { body: { name, from } }));
      shell.refresh();
      toast(`Created studies/${name}/study.yaml from ${from}`);
      nav(`/studies/${encodeURIComponent(name)}/edit`);
    } catch (e) {
      setCreateErr(e as ApiError);
    } finally {
      setPending(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="t-h1">Studies</h1>
          <span className="t-small t-secondary">GET /api/studies · one folder per study under studies/</span>
        </div>
      </div>
      <div className="grid grid-main-side">
        <div className="grid" style={{ alignContent: 'start' }}>
          {q.error ? <ErrorBanner error={q.error} onRetry={q.reload} what="Studies" /> : null}
          {studies.length === 0 ? (
            <section className="card">
              <StateMessage icon="flask" title="No studies yet">
                Only the template exists. Create a study from it with the panel on the right.
              </StateMessage>
            </section>
          ) : (
            <div className="table-wrap">
              <table className="data">
                <caption className="sr-only">Studies</caption>
                <thead>
                  <tr>
                    <th scope="col">Study</th>
                    <th scope="col">Labels</th>
                    <th scope="col" className="num">
                      Suites
                    </th>
                    <th scope="col">Modes</th>
                    <th scope="col">Seeds</th>
                    <th scope="col" className="num">
                      Comparisons
                    </th>
                    <th scope="col" className="num">
                      Hypotheses
                    </th>
                    <th scope="col">Valid</th>
                    <th scope="col">Last run</th>
                    <th scope="col">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {studies.map((s) => {
                    const r = lastRun(s.name);
                    return (
                      <tr key={s.name} className="clickable" onClick={() => nav(`/studies/${encodeURIComponent(s.name)}/edit`)}>
                        <td>
                          <Link to={`/studies/${encodeURIComponent(s.name)}/edit`} className="t-strong" onClick={(e) => e.stopPropagation()}>
                            {s.name}
                          </Link>
                          <span className="cell-sub">{s.title}</span>
                          {s.error ? <span className="cell-sub t-danger">{s.error}</span> : null}
                        </td>
                        <td className="mono">{s.labels.join(' ') || '—'}</td>
                        <td className="num">{s.suites.length}</td>
                        <td>{s.modes.join(' / ') || '—'}</td>
                        <td className="t-small">
                          public {s.publicSeeds.length}
                          {s.privateEnv ? ' · private' : ''}
                        </td>
                        <td className="num">{s.comparisons}</td>
                        <td className="num">
                          {s.hypotheses}
                          {s.autoHypotheses ? <span className="t-secondary t-small"> ({s.autoHypotheses} auto)</span> : null}
                        </td>
                        <td>
                          <StatusBadge status={s.error ? 'invalid' : 'valid'} />
                        </td>
                        <td>
                          {r ? (
                            <Link className="mono t-small" to={`/runs/${encodeURIComponent(r.run_id)}`} onClick={(e) => e.stopPropagation()}>
                              {r.run_id}
                            </Link>
                          ) : (
                            <span className="t-secondary">—</span>
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              setFrom(s.name);
                              setName(`${s.name}-copy`);
                              document.getElementById('new-study-name')?.focus();
                            }}
                          >
                            <Icon name="copy" size={14} /> Duplicate
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <Card title="New study / duplicate" sub="POST /api/studies {name, from}: copies the source folder, then opens the builder.">
          <form
            className="grid"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void create();
            }}
          >
            <Field label="Name" issues={touched && nameIssue ? [{ path: 'name', code: 'invalid_name', message: nameIssue }] : []} id="new-study-name" hint="Folder name: ^[a-z0-9_-]+$">
              {(p) => <input {...p} className="input mono" value={name} onChange={(e) => setName(e.target.value)} onBlur={() => setTouched(true)} />}
            </Field>
            <Field label="Copy from" id="new-study-from">
              {(p) => (
                <select {...p} className="select" value={from} onChange={(e) => setFrom(e.target.value)}>
                  <option value="_template">_template (recommended starting point)</option>
                  {names.map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            {createErr ? <Banner tone="danger" title={`Could not create study (HTTP ${createErr.status})`}>{createErr.message}</Banner> : null}
            <div>
              <button type="submit" className="btn btn-primary" disabled={pending}>
                <Icon name="plus" /> {from === '_template' ? 'Create from template' : `Duplicate ${from}`}
              </button>
            </div>
          </form>
        </Card>
      </div>
    </>
  );
}
