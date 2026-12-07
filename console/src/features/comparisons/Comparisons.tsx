import { Link, useParams } from 'react-router-dom';
import { analysisComparisons, analysisHypotheses, isStub, type ComparisonRow, type ComparisonView, type HypothesisView } from '../../api/adapters';
import { usePageMeta } from '../../app/shellData';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, TabPanel, Tabs } from '../../components/ui';
import { fmtCISigned, fmtP, fmtSigned, isNotSignificant, MINUS } from '../../lib/format';
import { ModeSegment, RunSelect, useAnalysisQuery } from '../common/analysis';

/** Verdict text for a comparison row: only when CI excludes 0 AND p_holm < 0.05. Never invented. */
export function rowVerdict(r: ComparisonRow, a: string, b: string): { status: string; text: string } {
  const ns = isNotSignificant(r.ci, r.pHolm);
  if (r.diff === null) return { status: 'unknown', text: r.reason ? `— (${r.reason})` : '— (not in analysis payload)' };
  if (ns === null) return { status: 'unknown', text: 'no CI / p in payload' };
  if (ns) return { status: 'inconclusive', text: 'no significant difference' };
  if (r.pHolm === null) return { status: 'unknown', text: 'no Holm-adjusted p in payload' };
  return { status: 'pass', text: `${r.diff > 0 ? a : b} better` };
}

export function Comparisons() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Comparisons' }]);
  const { analysis, runId, mode, modes, set, setMany, sp: params } = useAnalysisQuery(study);
  const a = analysis.data;
  const comps = a ? analysisComparisons(a) : [];
  const hyps = a ? analysisHypotheses(a) : [];
  const tabParam = params.get('tab') === 'hypotheses' ? 'hypotheses' : params.get('c') ?? comps[0]?.id ?? 'hypotheses';
  const tab = comps.some((c) => c.id === tabParam) || tabParam === 'hypotheses' ? tabParam : comps[0]?.id ?? 'hypotheses';

  const toolbar = (
    <div className="row">
      <RunSelect study={study} value={runId} onChange={(v) => set('run', v)} />
      <ModeSegment modes={modes} value={mode} onChange={(m) => set('thinking', m)} />
    </div>
  );
  if (analysis.error && !a) return (<>{toolbar}<ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Analysis" /></>);
  if (!a) return <Busy busy={analysis.slow} label="comparisons">{analysis.slow ? <SkeletonCard rows={6} /> : <div aria-busy="true" />}</Busy>;

  const onTab = (t: string) => {
    if (t === 'hypotheses') setMany({ c: null, tab: 'hypotheses' });
    else setMany({ tab: null, c: t });
  };

  return (
    <>
      <h1 className="sr-only">Comparisons and hypotheses</h1>
      {toolbar}
      {analysis.error ? <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Analysis refresh" /> : null}
      {isStub(a) ? (
        <Banner tone="info" title="Summary analysis: paired statistics not available">
          The service returned its built-in summary (stub: true). It has score differences but no CIs, p values or Holm correction, so no significance verdict is shown.
        </Banner>
      ) : null}
      {comps.length === 0 && hyps.length === 0 ? (
        <section className="card">
          <StateMessage icon="compare" title="No comparisons or hypotheses">
            Add comparisons and hypotheses in the study builder.
          </StateMessage>
        </section>
      ) : (
        <>
          <Tabs label="Comparisons" value={tab} onChange={onTab} tabs={[...comps.map((c) => ({ id: c.id, label: c.id })), { id: 'hypotheses', label: 'Hypotheses' }]} />
          {comps.map((c) =>
            tab === c.id ? (
              <TabPanel key={c.id} id={c.id}>
                <ComparisonCard c={c} study={study} mode={mode} />
              </TabPanel>
            ) : null,
          )}
          {tab === 'hypotheses' ? (
            <TabPanel id="hypotheses">
              <HypothesesCard hyps={hyps} study={study} />
            </TabPanel>
          ) : null}
        </>
      )}
    </>
  );
}

function ComparisonCard({ c, study, mode }: { c: ComparisonView; study: string; mode: string | null }) {
  const rows = c.rows;
  const withCi = rows.filter((r) => r.ci && r.diff !== null);
  const span = withCi.length ? Math.max(1, ...withCi.flatMap((r) => [Math.abs(r.ci![0]), Math.abs(r.ci![1])])) : 1;
  return (
    <>
      <Card title={`${c.id}: ${c.a} vs ${c.b}`} sub={c.question}>
        {c.verdict && !rows.length ? <p className="t-secondary">Verdict from payload: {c.verdict}</p> : null}
        {rows.length === 0 ? (
          <p className="t-secondary" style={{ margin: 0 }}>
            — The analysis payload has no rows for this comparison yet (missing comparison data).
          </p>
        ) : (
          <div className="grid grid-2 stack-md">
            <figure style={{ margin: 0 }} aria-label={`Forest plot of ${c.a} minus ${c.b}`}>
              {withCi.length ? (
                <svg className="chart-svg" viewBox={`0 0 360 ${withCi.length * 28 + 24}`} width="100%" role="img" aria-label={withCi.map((r) => `${r.metric} ${fmtSigned(r.diff)}`).join(', ')}>
                  <line x1={230} x2={230} y1={0} y2={withCi.length * 28} stroke="var(--color-chart-axis)" strokeDasharray="3 3" />
                  {withCi.map((r, i) => {
                    const x = (v: number) => 230 + (v / span) * 120;
                    const y = i * 28 + 14;
                    return (
                      <g key={r.metric}>
                        <text x={0} y={y + 4}>
                          {r.metric}
                        </text>
                        <line x1={x(r.ci![0])} x2={x(r.ci![1])} y1={y} y2={y} stroke="var(--color-chart-series-1)" strokeWidth={2} />
                        <circle cx={x(r.diff!)} cy={y} r={4} fill="var(--color-chart-series-1)" />
                      </g>
                    );
                  })}
                  <text x={230} y={withCi.length * 28 + 18} textAnchor="middle">
                    0 ({c.b} better ← → {c.a} better)
                  </text>
                </svg>
              ) : (
                <p className="t-secondary">No CIs in the payload, so the forest plot is not drawn.</p>
              )}
            </figure>
            <div className="table-wrap">
              <table className="data">
                <caption className="sr-only">
                  Paired differences {c.a} {MINUS} {c.b}
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Metric</th>
                    <th scope="col" className="num">
                      Diff
                    </th>
                    <th scope="col">95% CI</th>
                    <th scope="col" className="num">
                      p
                    </th>
                    <th scope="col" className="num">
                      p Holm
                    </th>
                    <th scope="col">Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const v = rowVerdict(r, c.a, c.b);
                    return (
                      <tr key={r.metric}>
                        <td className="mono">{r.metric}</td>
                        <td className="num mono">{fmtSigned(r.diff)}</td>
                        <td className="mono">{fmtCISigned(r.ci)}</td>
                        <td className="num mono">{fmtP(r.p)}</td>
                        <td className="num mono">{fmtP(r.pHolm)}</td>
                        <td>
                          {v.status === 'unknown' ? <span className="t-small t-secondary">{v.text}</span> : <StatusBadge status={v.status === 'pass' ? 'pass' : 'inconclusive'} label={v.text === 'no significant difference' ? 'n.s.' : v.text} />}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
        <p className="t-small t-secondary" style={{ margin: 0 }}>
          Diff = {c.a} {MINUS} {c.b}, thinking {mode ?? 'n/a'}. “{c.a} better” only when the CI excludes 0 and the Holm-adjusted p &lt; 0.05; otherwise “no significant difference”.
        </p>
      </Card>
      <Card title="Speed" sub="Fairness: speed is compared only on the same engine when the study requires it">
        {c.fairness?.withheld ? (
          <Banner tone="warning" title="Speed comparison withheld (engine drift)">
            {c.fairness.reason ?? 'The two models ran on different engine versions.'}
          </Banner>
        ) : c.speed ? (
          <p style={{ margin: 0 }}>
            {fmtSigned(c.speed.diff)} tok/s, 95% CI {fmtCISigned(c.speed.ci)}
          </p>
        ) : (
          <p className="t-secondary" style={{ margin: 0 }}>
            — No speed comparison in the analysis payload. <Link to={`/efficiency/${encodeURIComponent(study)}`}>Open Efficiency</Link>
          </p>
        )}
      </Card>
    </>
  );
}

function HypothesesCard({ hyps, study }: { hyps: HypothesisView[]; study: string }) {
  if (!hyps.length) return <p className="t-secondary">No hypotheses in this study.</p>;
  return (
    <Card title="Hypotheses" sub="Stated before the run and reported either way. A hypothesis without a check is text only: no computed verdict.">
      <ul className="plain-list">
        {hyps.map((h) => {
          const verdict = h.hasCheck ? (h.verdict && h.verdict !== 'text_only' ? h.verdict : 'inconclusive') : 'text_only';
          return (
            <li key={h.id} className="card" style={{ background: 'var(--color-bg-surface)' }}>
              <div className="row-between">
                <span>
                  <code>{h.id}</code> {h.text}
                </span>
                <StatusBadge status={verdict} />
              </div>
              {h.values ? (
                <dl className="kv">
                  {Object.entries(h.values).map(([k, v]) => (
                    <div key={k} style={{ display: 'contents' }}>
                      <dt>{k}</dt>
                      <dd>{typeof v === 'number' ? v.toFixed(3).replace(/\.?0+$/, '') : JSON.stringify(v)}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <span className="t-small t-secondary">{h.hasCheck ? 'No values in the payload yet.' : 'Text only: the numbers are in the comparisons and results.'}</span>
              )}
              {h.evidence.length ? (
                <div className="row t-small">
                  Evidence:
                  {h.evidence.map((e) => (
                    <Link key={e.label + e.ref} to={e.ref.startsWith('comparisons.') ? `/comparisons/${encodeURIComponent(study)}?c=${encodeURIComponent(e.ref.split('.')[1] ?? '')}` : `/results/${encodeURIComponent(study)}`}>
                      {e.label}
                    </Link>
                  ))}
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
