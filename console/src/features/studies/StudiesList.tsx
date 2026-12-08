import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, call, client } from '../../api/client';
import { runField, runStudy, toStudy } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, Field, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { STUDY_NAME_RE } from '../../lib/validation';
import { fmtShortTime } from '../../lib/format';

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

  const seedText = (pub: number[], priv: string | null) => {
    const sorted = [...pub].sort((x, y) => x - y);
    const contiguous = sorted.length > 1 && sorted.every((n, i) => i === 0 || n === sorted[i - 1] + 1);
    const p = sorted.length === 0 ? '' : contiguous ? `public ${sorted[0]}–${sorted[sorted.length - 1]}` : `public ${sorted.join(', ')}`;
    return [p, priv ? 'private (env)' : ''].filter(Boolean).join(' · ') || '—';
  };
  const runText = (n: string, raw: Record<string, unknown>) => {
    const r = lastRun(n);
    if (!r) return typeof raw.last_run === 'string' ? raw.last_run : '—';
    const word = r.status === 'running' ? 'live' : r.status;
    const at = runField<string>(r, 'started_at');
    return at ? `${fmtShortTime(at)} · ${word}` : `${r.run_id} · ${word}`;
  };
  const startFrom = (src: string) => {
    setFrom(src);
    document.getElementById('new-study-name')?.focus();
  };

  return (
    <>
      <h1 className="sr-only">Studies</h1>
      <div className="page-head">
        <p className="page-lede">One folder per study: studies/&lt;name&gt;/study.yaml. Models, comparisons and hypotheses are configuration, not code.</p>
        <button type="button" className="btn" onClick={() => startFrom('_template')}>
          <Icon name="copy" /> Duplicate from template
        </button>
        <button type="button" className="btn btn-primary" onClick={() => startFrom(from)}>
          <Icon name="plus" /> New study
        </button>
      </div>
      {q.error ? <ErrorBanner error={q.error} onRetry={q.reload} what="Studies" /> : null}
      {studies.length === 0 ? (
        <section className="card">
          <StateMessage icon="flask" title="No studies yet">
            Only the template exists. Create a study from it with the form below.
          </StateMessage>
        </section>
      ) : (
        <div className="table-wrap">
          <table className="data fixed">
            <caption className="sr-only">Studies</caption>
            <colgroup>
              <col />
              <col style={{ width: 110 }} />
              <col style={{ width: 70 }} />
              <col style={{ width: 90 }} />
              <col style={{ width: 190 }} />
              <col style={{ width: 110 }} />
              <col style={{ width: 110 }} />
              <col style={{ width: 120 }} />
              <col style={{ width: 160 }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Study</th>
                <th scope="col">Models</th>
                <th scope="col" className="num">
                  Suites
                </th>
                <th scope="col">Thinking</th>
                <th scope="col">Seeds</th>
                <th scope="col" className="num">
                  Comparisons
                </th>
                <th scope="col">Hypotheses</th>
                <th scope="col">Validation</th>
                <th scope="col">Last run</th>
              </tr>
            </thead>
            <tbody>
              {studies.map((s, i) => {
                const raw = (q.data?.items?.[i] ?? {}) as Record<string, unknown>;
                const template = s.name === '_template';
                return (
                  <tr key={s.name} className="clickable" onClick={() => nav(`/studies/${encodeURIComponent(s.name)}/edit`)}>
                    <td className="ellipsis">
                      <Link to={`/studies/${encodeURIComponent(s.name)}/edit`} className="cell-main cell-mono" onClick={(e) => e.stopPropagation()}>
                        {s.name}
                      </Link>
                      <span className="cell-sub">{s.title}</span>
                      {s.error ? <span className="cell-sub t-danger">{s.error}</span> : null}
                    </td>
                    <td className="ellipsis">{s.labels.join(' ') || '—'}</td>
                    <td className="num mono-cell">{s.suites.length}</td>
                    <td className="ellipsis">{s.modes.join(', ') || '—'}</td>
                    <td className="ellipsis">{seedText(s.publicSeeds, s.privateEnv)}</td>
                    <td className="num mono-cell">{s.comparisons}</td>
                    <td className="ellipsis">
                      {s.hypotheses}
                      {s.hypotheses ? ` (${s.autoHypotheses} auto)` : ''}
                    </td>
                    <td className="clip">
                      <StatusBadge status={template ? 'template' : s.error ? 'invalid' : 'valid'} />
                    </td>
                    <td className="ellipsis">{template ? '—' : runText(s.name, raw)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <Card title="Duplicate from the template" sub='POST /api/studies {name, from: "_template"} — same as crucible study new <name>'>
        <form
          className="study-new-form"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            void create();
          }}
        >
          <Field label="name" issues={touched && nameIssue ? [{ path: 'name', code: 'invalid_name', message: nameIssue }] : []} id="new-study-name" hint="Folder name under studies/ · lowercase, digits, - _">
            {(p) => <input {...p} className="input mono" value={name} onChange={(e) => setName(e.target.value)} onBlur={() => setTouched(true)} />}
          </Field>
          <Field label="copy from" id="new-study-from" hint="_template or any existing study">
            {(p) => (
              <select {...p} className="select mono" value={from} onChange={(e) => setFrom(e.target.value)}>
                <option value="_template">_template</option>
                {names
                  .filter((n) => n !== '_template')
                  .map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
              </select>
            )}
          </Field>
          <button type="submit" className="btn btn-primary" disabled={pending}>
            <Icon name="plus" /> Create study
          </button>
        </form>
        {createErr ? <Banner tone="danger" title={`Could not create study (HTTP ${createErr.status})`}>{createErr.message}</Banner> : null}
      </Card>
    </>
  );
}
