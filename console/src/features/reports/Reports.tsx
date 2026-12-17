import { useState, type ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { ApiError, apiUrl, call, client, type Schemas } from '../../api/client';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, Field, SkeletonCard, StateMessage, StatusBadge } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { useStudyRuns } from '../common/analysis';

type Report = Schemas['ReportResponse'];
type Row = Schemas['ReportFactCheckRow'] & { suggestion?: string; source_path?: string; note?: string };

/** Export is allowed only when no row is `mismatch` and every `wording` row was acknowledged. */
/** The Markdown download carries no companion chart files; scripts/report_bundle.py packs one report with them. */
export const REPORT_EXPORT_NOTE =
  'Markdown only: linked chart files stay on the server. To share this report with them, use the CLI report bundle tool.';

export function exportBlocked(rows: Row[], acknowledged: boolean): string | null {
  if (rows.some((r) => r.status === 'mismatch')) return 'A fact-check row is a mismatch; fix the source or the claim and regenerate.';
  if (!acknowledged && rows.some((r) => r.status === 'wording')) return 'A wording issue is unacknowledged.';
  return null;
}
export function Reports() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Reports' }]);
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
  const [include, setInclude] = useState<Set<string>>(new Set(['leaderboard', 'comparisons', 'hypotheses', 'efficiency']));

  const studyItem = useShellData().studies?.find((x) => x.name === study) as Record<string, unknown> | undefined;
  const nC = Array.isArray(studyItem?.comparisons) ? studyItem.comparisons.length : 0;
  const nH = Array.isArray(studyItem?.hypotheses) ? studyItem.hypotheses.length : 0;
  const includeLabel = (id: string, label: string) => (id === 'comparisons' && nC ? `Comparisons C1–C${nC} with forest plots` : id === 'hypotheses' && nH ? `Hypotheses H1–H${nH}` : label);
  const tpl = template || templates.data?.items?.[0]?.id || '';

  const generate = async (ackWording: boolean) => {
    setPending(true);
    setErr(null);
    setBlocked(null);
    try {
      const r = await call(client.POST('/api/reports/{study}', { params: { path: { study } }, body: { template: tpl, run_id: runId || null, ack_wording: ackWording, include: [...include] } as never }));
      setReport(r);
      setMarkdown(r.content);
      setApplied(new Set());
      setAckSent(ackWording);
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
  const items = templates.data?.items ?? [];
  const meta = report as (Report & { generated_at?: string; charts_embedded?: number }) | null;
  const suggestionIdx = rows.findIndex((r, k) => r.status !== 'match' && r.suggestion && !applied.has(k));

  return (
    <>
      <h1 className="sr-only">Reports</h1>
      {templates.error && !templates.data ? <ErrorBanner error={templates.error} onRetry={templates.reload} what="Templates" /> : null}
      <div className="grid reports-grid">
        <Card title="Generate report" sub="POST /api/reports (proposed) → report/<study>/<run_id>/">
          {!templates.data ? (
            <Busy busy={templates.slow} label="templates">
              <SkeletonCard rows={2} title={false} />
            </Busy>
          ) : (
            <form
              className="grid report-form"
              onSubmit={(e) => {
                e.preventDefault();
                void generate(false);
              }}
            >
              <Field label="Template" id="rp-template">
                {(p) => (
                  <select {...p} className="select mono" value={tpl} onChange={(e) => setTemplate(e.target.value)}>
                    {items.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({/\.md$/.test(t.filename) ? 'markdown' : t.filename})
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <p className="t-small t-secondary" style={{ margin: 0 }}>
                Templates in report/templates/: {items.map((t) => t.name).join(' · ')}
              </p>
              <Field label="Run" id="rp-run">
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
              <fieldset className="report-include">
                <legend className="t-caption">Include</legend>
                {INCLUDE.map(([id, label]) => (
                  <label key={id} className="checkbox">
                    <input type="checkbox" checked={include.has(id)} onChange={(e) => setInclude((s) => { const n = new Set(s); if (e.target.checked) n.add(id); else n.delete(id); return n; })} />
                    {includeLabel(id, label)}
                  </label>
                ))}
              </fieldset>
              <Banner tone="info" title="Numeric claims are checked">
                Claims in the text are matched to the analysis JSON before export. Flagged claims block export until edited or acknowledged.
              </Banner>
              <div className="report-actions">
                <button type="submit" className="btn btn-primary" disabled={pending || !tpl}>
                  <Icon name="file" /> {pending ? 'Generating…' : 'Generate'}
                </button>
                <a
                  className="btn"
                  href={why || !report ? undefined : apiUrl('/api/reports/{study}/{file}', { study, file: report.file })}
                  download={why || !report ? undefined : report.file.split('/').pop()}
                  aria-disabled={Boolean(why)}
                  onClick={(e) => why && e.preventDefault()}
                  title={why ?? REPORT_EXPORT_NOTE}
                >
                  <Icon name="download" /> Export .md
                </a>
                {report && why ? <span className="t-small t-secondary">{flagged.length} claim{flagged.length === 1 ? '' : 's'} need{flagged.length === 1 ? 's' : ''} review</span> : null}
              </div>
              {report && !why ? (
                <p className="t-small t-secondary" style={{ margin: 0 }}>
                  {REPORT_EXPORT_NOTE}
                </p>
              ) : null}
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
                Pick a template and a run, then Generate. Numeric claims are checked against their source.
              </StateMessage>
            </section>
          ) : null}
          {report ? (
            <>
              <Card
                title={`Preview · ${report.file.split('/').pop()}`}
                sub={[meta?.generated_at ? `Generated ${meta.generated_at.replace('T', ' ').slice(0, 16)}` : `run ${report.run_id}`, meta?.charts_embedded ? `${meta.charts_embedded} charts embedded as PNG` : null].filter(Boolean).join(' · ')}
              >
                <div className="md-preview" data-testid="report-preview">
                  <Markdown text={markdown} />
                </div>
              </Card>
              <Card title="Fact check" sub={`${rows.length} key claim sentences checked · ${rows.length - flagged.length} match · ${flagged.length} flagged`}>
                {rows.length === 0 ? (
                  <p className="t-secondary" style={{ margin: 0 }}>
                    No checkable claims in this draft.
                  </p>
                ) : (
                  <div className="table-wrap">
                    <table className="data fixed rows-41">
                      <caption className="sr-only">Fact check</caption>
                      <colgroup>
                        <col />
                        <col />
                        <col style={{ width: 120 }} />
                      </colgroup>
                      <thead>
                        <tr>
                          <th scope="col">Claim</th>
                          <th scope="col">Source in analysis JSON</th>
                          <th scope="col">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r, i) => (
                          <tr key={i}>
                            <td>“{r.claim}”</td>
                            <td className="mono">
                              {r.source_path ?? r.source}
                              {r.value === null || r.value === undefined ? '' : ` = ${typeof r.value === 'object' ? JSON.stringify(r.value) : String(r.value)}`}
                            </td>
                            <td>{applied.has(i) ? <StatusBadge status="pass" label="Applied" /> : <StatusBadge status={r.status} />}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {suggestionIdx >= 0 ? (
                  <Banner
                    tone="warning"
                    title={`${flagged.length} claim${flagged.length === 1 ? '' : 's'} need${flagged.length === 1 ? 's' : ''} softer wording`}
                    action={
                      <button
                        type="button"
                        className="btn"
                        onClick={() => {
                          const r = rows[suggestionIdx];
                          setMarkdown((m) => m.split(r.claim).join(r.suggestion!));
                          setApplied((s) => new Set(s).add(suggestionIdx));
                        }}
                      >
                        Apply
                      </button>
                    }
                  >
                    {rows[suggestionIdx].note ?? ''}Suggested: “{rows[suggestionIdx].suggestion}”
                  </Banner>
                ) : null}
                {applied.size ? (
                  <div className="row">
                    <span className="t-small t-secondary">Suggestions applied to the preview only. Re-check regenerates on the server.</span>
                    <button type="button" className="btn btn-sm" onClick={() => void generate(ackSent)} disabled={pending}>
                      <Icon name="refresh" size={14} /> Re-check
                    </button>
                  </div>
                ) : null}
              </Card>
            </>
          ) : null}
        </div>
      </div>
    </>
  );
}

const INCLUDE: [string, string][] = [
  ['leaderboard', 'Leaderboard and per-suite tables'],
  ['comparisons', 'Comparisons with forest plots'],
  ['hypotheses', 'Hypotheses'],
  ['efficiency', 'Efficiency telemetry'],
  ['errors', 'Error breakdown'],
];

/**
 * Cells of one Markdown table row. As in GFM, `\|` is a pipe inside a cell, never a column
 * delimiter, and shows as `|`; the report generator writes every pipe in a cell value that
 * way (backslashes are left as they are). Only the preview changes: the downloaded Markdown
 * keeps its escaping.
 */
export function tableCells(row: string): string[] {
  const cells: string[] = [];
  let cell = '';
  const body = row.trim().replace(/^\|/, '');
  for (let k = 0; k < body.length; k++) {
    if (body[k] === '\\' && body[k + 1] === '|') {
      cell += '|';
      k++;
    } else if (body[k] === '|') {
      cells.push(cell.trim());
      cell = '';
    } else {
      cell += body[k];
    }
  }
  if (cell.trim() !== '' || !body.endsWith('|')) cells.push(cell.trim());
  return cells;
}

// The generator's last line: a digest of the checked evidence, invisible in rendered Markdown.
const GENERATION_MARKER = /^<!-- crucible-generation-sha256: [0-9a-f]{64} -->$/;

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
    if (GENERATION_MARKER.test(l)) {
      i++;
      continue;
    }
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
        const cells = tableCells(lines[i]);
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
