import { useState, type ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { ApiError, apiUrl, call, client, type Schemas } from '../../api/client';
import { usePageMeta } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, Field, SkeletonCard, StateMessage, StatusBadge, useToast } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { useStudyRuns } from '../common/analysis';

type Report = Schemas['ReportResponse'];
type Row = Schemas['ReportFactCheckRow'] & { suggestion?: string; source_path?: string };

/** Export is allowed only when no row is `mismatch` and every `wording` row was acknowledged. */
export function exportBlocked(rows: Row[], acknowledged: boolean): string | null {
  if (rows.some((r) => r.status === 'mismatch')) return 'A fact-check row is a mismatch; fix the source or the claim and regenerate.';
  if (!acknowledged && rows.some((r) => r.status === 'wording')) return 'A wording issue is unacknowledged.';
  return null;
}
export function Reports() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Reports' }]);
  const toast = useToast();
  const runs = useStudyRuns(study).filter((r) => r.status === 'done');
  const templates = useApi((signal) => call(client.GET('/api/reports/templates', { signal })), []);
  const [template, setTemplate] = useState('');
  const [runId, setRunId] = useState('');
  const [report, setReport] = useState<Report | null>(null);
  const [blocked, setBlocked] = useState<{ message: string; wording: boolean } | null>(null);
  const [ack, setAck] = useState(false);
  const [ackSent, setAckSent] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [pending, setPending] = useState(false);
  const [markdown, setMarkdown] = useState('');
  const [applied, setApplied] = useState<Set<number>>(new Set());

  const tpl = template || templates.data?.items?.[0]?.id || '';

  const generate = async (ackWording: boolean) => {
    setPending(true);
    setErr(null);
    setBlocked(null);
    try {
      const r = await call(client.POST('/api/reports/{study}', { params: { path: { study } }, body: { template: tpl, run_id: runId || null, ack_wording: ackWording } }));
      setReport(r);
      setMarkdown(r.content);
      setApplied(new Set());
      setAckSent(ackWording);
      toast(`Generated ${r.file}`);
    } catch (e) {
      const ae = e as ApiError;
      if (ae.status === 409) {
        setBlocked({ message: ae.message, wording: /wording/i.test(ae.message) });
        setReport(null);
      } else setErr(ae);
    } finally {
      setPending(false);
    }
  };

  const rows = (report?.fact_check ?? []) as Row[];
  const why = report ? exportBlocked(rows, ackSent) : 'Generate a report first.';
  const flagged = rows.filter((r) => r.status !== 'match');

  return (
    <>
      <h1 className="sr-only">Reports</h1>
      {templates.error && !templates.data ? <ErrorBanner error={templates.error} onRetry={templates.reload} what="Templates" /> : null}
      <div className="grid grid-side-main">
        <Card title="Generate report" sub="POST /api/reports/{study} writes report/<study>/<run_id>/<file>.md and returns a fact-check table">
          {!templates.data ? (
            <Busy busy={templates.slow} label="templates">
              <SkeletonCard rows={2} title={false} />
            </Busy>
          ) : (
            <form
              className="grid"
              onSubmit={(e) => {
                e.preventDefault();
                void generate(false);
              }}
            >
              <Field label="Template" id="rp-template">
                {(p) => (
                  <select {...p} className="select" value={tpl} onChange={(e) => setTemplate(e.target.value)}>
                    {(templates.data?.items ?? []).map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({t.filename})
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Run" id="rp-run" hint="Finished runs of this study">
                {(p) => (
                  <select {...p} className="select mono" value={runId} onChange={(e) => setRunId(e.target.value)}>
                    <option value="">latest (all results)</option>
                    {runs.map((r) => (
                      <option key={r.run_id} value={r.run_id}>
                        {r.run_id}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <div>
                <button type="submit" className="btn btn-primary" disabled={pending || !tpl}>
                  <Icon name="file" /> {pending ? 'Generating…' : 'Generate'}
                </button>
              </div>
            </form>
          )}
        </Card>
        <div className="grid" style={{ alignContent: 'start' }}>
          {err ? <ErrorBanner error={err} onRetry={() => void generate(false)} what="Report generation" /> : null}
          {blocked ? (
            <Banner tone="warning" title="Report blocked by the fact check" role="alert">
              {blocked.message}. {blocked.wording ? 'Read the flagged wording, acknowledge it, then retry.' : 'A number does not match its source; export stays blocked.'}
            </Banner>
          ) : null}
          {blocked?.wording ? (
            <Card title="Acknowledge wording">
              <label className="checkbox">
                <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />I have read the flagged wording and accept it as written.
              </label>
              <div>
                <button type="button" className="btn" disabled={!ack || pending} onClick={() => void generate(true)}>
                  Retry with acknowledgement
                </button>
              </div>
            </Card>
          ) : null}
          {!report && !blocked && !err ? (
            <section className="card">
              <StateMessage icon="file" title="No report generated yet">
                Pick a template and a run, then Generate. Every number in the draft is checked against its source.
              </StateMessage>
            </section>
          ) : null}
          {report ? (
            <>
              {flagged.length ? (
                <Banner tone="warning" title={`${flagged.length} claim${flagged.length === 1 ? '' : 's'} flagged`}>
                  {why ?? 'Wording was acknowledged.'}
                </Banner>
              ) : null}
              <Card
                title="Fact check"
                sub="claim → source → value → status"
                actions={
                  <a
                    className="btn btn-primary"
                    href={why ? undefined : apiUrl('/api/reports/{study}/{file}', { study, file: report.file })}
                    download={why ? undefined : report.file.split('/').pop()}
                    aria-disabled={Boolean(why)}
                    onClick={(e) => why && e.preventDefault()}
                    title={why ?? 'Download the generated markdown'}
                  >
                    <Icon name="download" /> Export .md
                  </a>
                }
              >
                {rows.length === 0 ? (
                  <p className="t-secondary" style={{ margin: 0 }}>
                    No checkable claims in this draft.
                  </p>
                ) : (
                  <div className="table-wrap">
                    <table className="data">
                      <caption className="sr-only">Fact check</caption>
                      <thead>
                        <tr>
                          <th scope="col">Claim</th>
                          <th scope="col">Source</th>
                          <th scope="col">Value</th>
                          <th scope="col">Status</th>
                          <th scope="col">
                            <span className="sr-only">Action</span>
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r, i) => (
                          <tr key={i}>
                            <td>{r.claim}</td>
                            <td className="mono">{r.source_path ?? r.source}</td>
                            <td className="mono">{typeof r.value === 'object' ? JSON.stringify(r.value) : String(r.value)}</td>
                            <td>
                              <StatusBadge status={r.status} />
                            </td>
                            <td>
                              {r.suggestion && r.status !== 'match' ? (
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  disabled={applied.has(i)}
                                  onClick={() => {
                                    setMarkdown((m) => m.split(r.claim).join(r.suggestion!));
                                    setApplied((s) => new Set(s).add(i));
                                  }}
                                >
                                  {applied.has(i) ? 'Applied' : 'Apply suggestion'}
                                </button>
                              ) : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {applied.size ? (
                  <div className="row">
                    <span className="t-small t-secondary">Suggestions applied to the preview only. Re-check regenerates on the server.</span>
                    <button type="button" className="btn btn-sm" onClick={() => void generate(ackSent)} disabled={pending}>
                      <Icon name="refresh" size={14} /> Re-check
                    </button>
                  </div>
                ) : null}
              </Card>
              <Card title="Preview" sub={`${report.path.split('/').slice(-3).join('/')} · run ${report.run_id}`}>
                <div className="md-preview" data-testid="report-preview">
                  <Markdown text={markdown} />
                </div>
              </Card>
            </>
          ) : null}
        </div>
      </div>
    </>
  );
}

/** Small safe markdown renderer (headings, lists, tables, code, bold, inline code). No raw HTML. */
export function Markdown({ text }: { text: string }) {
  const lines = text.split('\n');
  const out: ReactNode[] = [];
  let i = 0;
  const inline = (s: string): ReactNode[] =>
    s.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((part, k) =>
      part.startsWith('`') && part.endsWith('`') ? (
        <code key={k}>{part.slice(1, -1)}</code>
      ) : part.startsWith('**') && part.endsWith('**') ? (
        <strong key={k}>{part.slice(2, -2)}</strong>
      ) : (
        part
      ),
    );
  while (i < lines.length) {
    const l = lines[i];
    if (/^```/.test(l)) {
      const buf: string[] = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(<pre key={out.length} className="code">{buf.join('\n')}</pre>);
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(l);
    if (h) {
      const level = Math.min(4, h[1].length + 1);
      const Tag = `h${level}` as 'h2' | 'h3' | 'h4';
      out.push(<Tag key={out.length}>{inline(h[2])}</Tag>);
      i++;
      continue;
    }
    if (/^\|/.test(l)) {
      const rows: string[][] = [];
      while (i < lines.length && /^\|/.test(lines[i])) {
        const cells = lines[i].replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
        if (!cells.every((c) => /^:?-+:?$/.test(c))) rows.push(cells);
        i++;
      }
      const [head, ...body] = rows;
      out.push(
        <div key={out.length} className="table-wrap">
          <table className="data">
            <thead>
              <tr>{head?.map((c, k) => <th key={k} scope="col">{inline(c)}</th>)}</tr>
            </thead>
            <tbody>
              {body.map((r, k) => (
                <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^\s*[-*]\s+/.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*]\s+/, ''));
      out.push(
        <ul key={out.length}>
          {items.map((t, k) => (
            <li key={k}>{inline(t)}</li>
          ))}
        </ul>,
      );
      continue;
    }
    if (l.trim()) out.push(<p key={out.length}>{inline(l)}</p>);
    i++;
  }
  return <>{out}</>;
}
