import { Link, useParams } from 'react-router-dom';
import { analysisComparisons, analysisHypotheses, analysisRows, analysisScope, scopeLabel, isStub, overallRow, type Analysis, type ComparisonRow, type ComparisonView, type HypothesisView, type ModelRow } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, StateMessage, StatusBadge, TabPanel, Tabs } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtP, fmtScore, fmtSigned, isNotSignificant, MINUS } from '../../lib/format';
import { ModeSegment, useAnalysisQuery } from '../common/analysis';
import { evidenceHref } from '../common/evidenceLinks';

/** Suite verdicts require Holm significance; overall score verdicts use CI only. */
/** Both CI endpoints present and finite. */
const hasFiniteCi = (ci: ComparisonRow['ci']): ci is [number, number] =>
  Array.isArray(ci) && Number.isFinite(ci[0]) && Number.isFinite(ci[1]);

/**
 * Row verdict. Every directional verdict needs a finite CI on both ends, for every metric;
 * suite rows also need Holm p < 0.05. A low p-value alone never names a winner.
 */
const DIRECTIONAL_VERDICTS = new Set(['a_higher', 'b_higher']);

export function rowVerdict(r: ComparisonRow, a: string, b: string): { status: string; text: string; title?: string } {
  if (r.diff === null) return { status: 'unknown', text: r.reason ? `— (${r.reason})` : '— (not in analysis payload)' };
  if (!hasFiniteCi(r.ci)) {
    // The engine withholds a CI when resampling cannot vary (for example one task cluster).
    return r.verdict === 'insufficient_data'
      ? { status: 'unknown', text: 'insufficient data: no CI' }
      : { status: 'unknown', text: 'no CI / p in payload' };
  }
  const includesZero = r.ci[0] <= 0 && r.ci[1] >= 0;
  if (r.kind === 'overall' && r.pHolm === null) {
    return includesZero
      ? { status: 'inconclusive', text: 'CI includes 0 (CI only)' }
      : { status: 'pass', text: `${r.diff > 0 ? a : b} higher (CI only)` };
  }
  if (isNotSignificant(r.ci, r.pHolm)) return { status: 'inconclusive', text: 'no significant difference' };
  if (r.pHolm === null) return { status: 'unknown', text: 'no Holm-adjusted p in payload' };
  // The server names a direction only when the mean score and the exact-pass net
  // discordance agree; never re-create a winner it withheld.
  if (r.verdict !== null && !DIRECTIONAL_VERDICTS.has(r.verdict)) {
    return r.reason
      ? { status: 'inconclusive', text: 'direction withheld: score and pass/fail disagree', title: r.reason }
      : { status: 'inconclusive', text: 'no significant difference' };
  }
  return { status: 'pass', text: `${r.diff > 0 ? a : b} better` };
}

/** Visible note under the comparison table. */
export const unpairedMeanNote = (a: string, b: string) => `${a}, ${b} columns: unpaired means · Δ, CI: matched pairs`;

/** What the "Cluster p" column is (header tooltip and screen-reader description). */
export const CLUSTER_P_NOTE =
  'Cluster p: unadjusted p from an exact task-cluster sign-flip test of net pass/fail discordance; each task (all its seeds and pooled modes) is one unit; equals exact McNemar with one pair per task.';

/** Header title for the A and B columns: unpaired means, unlike the paired Δ beside them. */
export const UNPAIRED_MEAN_TITLE =
  'Leaderboard mean for this thinking mode over every graded result of this model (unpaired). Δ and its CI use only the matched task pairs, so Δ need not equal A − B.';

/** Forest subtitle: suite rows use Holm; the Crucible Score row is CI-only unless an older analysis gave it a Holm p. */
export function comparisonForestSub(overall: { pHolm: number | null } | undefined): string {
  const suite = "Suite rows: filled = CI excludes 0 and Holm p < 0.05 across this mode's suite-row family.";
  if (!overall) return suite;
  return overall.pHolm !== null
    ? `${suite} Crucible Score row (older analysis): same Holm rule.`
    : `${suite} Crucible Score row: CI only.`;
}

/** `−2.1` / `2.5`: signed only below zero (typographic minus). */
const fmtPlain = (v: number) => (v < 0 ? `${MINUS}${Math.abs(v).toFixed(1)}` : v.toFixed(1));
/** Row labels by identity: a suite named like the overall metric keeps its suite label. */
export const rowName = (r: Pick<ComparisonRow, 'kind' | 'suite' | 'metric'>) => (r.kind === 'overall' ? 'Crucible Score' : r.suite ?? r.metric);
export const rowCode = (r: Pick<ComparisonRow, 'kind' | 'suite' | 'metric'>) => {
  if (r.kind === 'overall') return 'Crucible';
  const id = r.suite ?? r.metric;
  return (id.split('_')[0] || id).toUpperCase();
};
export const rowTitle = (r: Pick<ComparisonRow, 'kind' | 'suite' | 'metric'>) => (r.kind === 'overall' ? 'Crucible Score (overall)' : `suite ${r.suite ?? r.metric}`);

/** Unpaired mean of model `m` for this row: the overall score, or that suite's own score. */
export function scoreOf(m: ModelRow | undefined, r: Pick<ComparisonRow, 'kind' | 'suite'>): number | null | undefined {
  if (r.kind === 'overall') return m?.crucible.score;
  return r.kind === 'suite' && r.suite !== null ? m?.suites[r.suite]?.score : undefined;
}

export function Comparisons() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Comparisons' }]);
  const { analysis, mode, modes, set, setMany, sp: params } = useAnalysisQuery(study);
  const shell = useShellData();
  const a = analysis.data;
  const comps = a ? analysisComparisons(a, mode) : [];
  const hyps = a ? analysisHypotheses(a) : [];
  const rows = a ? analysisRows(a, mode) : [];
  const tabParam = params.get('tab') === 'hypotheses' ? 'hypotheses' : params.get('c') ?? comps[0]?.id ?? 'hypotheses';
  const tab = comps.some((c) => c.id === tabParam) || tabParam === 'hypotheses' ? tabParam : comps[0]?.id ?? 'hypotheses';
  const nameOf = (label: string) => {
    const r = rows.find((x) => x.label === label);
    const m = r?.modelId ? shell.models?.find((x) => x.id === r.modelId) : undefined;
    const n = r?.displayName && r.displayName !== label ? r.displayName : m?.display_name ?? r?.modelId ?? '';
    return n.replace(/\s*\([^)]*\)$/, '').replace(/ · /g, ' ');
  };

  const segment = <div className="row"><ModeSegment modes={modes} value={mode} onChange={(m) => set('thinking', m)} />{a ? <span className="t-small t-secondary">Showing {scopeLabel(analysisScope(a))}</span> : null}</div>;
  if (analysis.error && !a) return (<>{segment}<ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Analysis" /></>);
  if (!a) return <Busy busy={analysis.slow} label="comparisons">{analysis.slow ? <SkeletonCard rows={6} /> : <div aria-busy="true" />}</Busy>;

  const onTab = (t: string) => {
    if (t === 'hypotheses') setMany({ c: null, tab: 'hypotheses' });
    else setMany({ tab: null, c: t });
  };
  const current = comps.find((c) => c.id === tab);

  return (
    <>
      <h1 className="sr-only">Comparisons and hypotheses</h1>
      {analysis.error ? <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Analysis refresh" /> : null}
      {isStub(a) ? (
        <Banner tone="info" title="Summary analysis: paired statistics not available">
          The service returned its built-in summary (stub: true). It has score differences but no CIs, p values or Holm correction, so no significance verdict is shown.
        </Banner>
      ) : null}
      {comps.length === 0 && hyps.length === 0 ? (
        <>
          {segment}
          <section className="card">
            <StateMessage icon="compare" title="No comparisons or hypotheses">
              Add comparisons and hypotheses in the study builder.
            </StateMessage>
          </section>
        </>
      ) : (
        <>
          <div className="compare-bar">
            <Tabs label="Comparisons" value={tab} onChange={onTab} tabs={[...comps.map((c) => ({ id: c.id, label: `${c.id} · ${c.a} vs ${c.b}` })), { id: 'hypotheses', label: 'Hypotheses' }]} />
            {segment}
          </div>
          {current ? (
            <TabPanel id={current.id}>
              <ComparisonView c={current} study={study} rows={rows} nameOf={nameOf} payload={a} mode={mode} />
              <HypothesesCard hyps={hyps} study={study} payload={a} mode={mode} />
            </TabPanel>
          ) : null}
          {tab === 'hypotheses' ? (
            <TabPanel id="hypotheses">
              <HypothesesCard hyps={hyps} study={study} payload={a} mode={mode} />
            </TabPanel>
          ) : null}
        </>
      )}
    </>
  );
}

function ComparisonView({ c, study, rows: models, nameOf, payload, mode }: { c: ComparisonView; study: string; rows: ModelRow[]; nameOf: (l: string) => string; payload: Analysis; mode: string | null }) {
  const rows = c.rows;
  const A = models.find((m) => m.label === c.a);
  const B = models.find((m) => m.label === c.b);
  const overall = overallRow(c);
  const overallV = overall ? rowVerdict(overall, c.a, c.b) : null;
  const sub = [`A = ${c.a} ${nameOf(c.a)}`, `B = ${c.b} ${nameOf(c.b)}`, c.isolates ? `isolates ${c.isolates}` : null, 'paired by task, seed and thinking mode'].filter(Boolean).join(' · ');
  const fair = c.fairness && !c.fairness.withheld;
  return (
    <>
      <section className="card compare-head" aria-labelledby={`cmp-${c.id}`}>
        <div>
          <h2 className="t-h2" id={`cmp-${c.id}`}>
            {c.id} · {c.question ? `“${c.question}”` : `${c.a} vs ${c.b}`}
          </h2>
          <div className="t-small t-secondary">{sub}</div>
        </div>
        {overallV ? (
          overallV.status === 'pass' ? (
            <StatusBadge status="pass" label={`${overallV.text} overall`} />
          ) : (
            <StatusBadge status="inconclusive" tone="neutral" icon="clock" label={overallV.status === 'inconclusive' ? 'No significant difference overall' : overallV.text} />
          )
        ) : null}
      </section>
      {rows.length === 0 ? (
        <Card>
          <p className="t-secondary" style={{ margin: 0 }}>
            — The analysis payload has no rows for this comparison yet (missing comparison data).
          </p>
        </Card>
      ) : (
        <div className="grid compare-grid">
          <Card title={`Paired difference A ${MINUS} B (points)`} sub={comparisonForestSub(overall)}>
            <ForestPlot rows={rows} a={c.a} b={c.b} />
            <div className="t-small t-secondary forest-foot">
              <span>
                ← B ({c.b}) better
              </span>
              <span>A ({c.a}) better →</span>
            </div>
          </Card>
          <Card
            title="Numbers behind the plot"
            sub={<span title={`GET /api/analysis/${study} → comparisons.${c.id}`}>{unpairedMeanNote(c.a, c.b)}</span>}
          >
            <div className="table-wrap clip-x">
              <table className="data fixed rows-41 compare-table">
                <caption className="sr-only">
                  Paired differences {c.a} {MINUS} {c.b}.{' '}
                  <span id={`cluster-p-note-${c.id}`}>{CLUSTER_P_NOTE}</span>
                </caption>
                <colgroup>
                  <col style={{ width: 85 }} />
                  <col style={{ width: 45 }} />
                  <col style={{ width: 45 }} />
                  <col style={{ width: 45 }} />
                  <col style={{ width: 85 }} />
                  <col style={{ width: 75 }} />
                  <col style={{ width: 60 }} />
                  <col style={{ width: 120 }} />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">Metric</th>
                    <th scope="col" className="num" title={UNPAIRED_MEAN_TITLE}>
                      {c.a}
                    </th>
                    <th scope="col" className="num" title={UNPAIRED_MEAN_TITLE}>
                      {c.b}
                    </th>
                    <th scope="col" className="num" title="Paired difference over matched task pairs">
                      Δ
                    </th>
                    <th scope="col" className="num">
                      95% CI
                    </th>
                    <th
                      scope="col"
                      className="num"
                      style={{ whiteSpace: 'normal' }}
                      title={CLUSTER_P_NOTE}
                      aria-describedby={`cluster-p-note-${c.id}`}
                    >
                      Cluster<br />p
                    </th>
                    <th scope="col" className="num" style={{ whiteSpace: 'normal' }}>
                      Holm<br />p
                    </th>
                    <th scope="col">Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const v = rowVerdict(r, c.a, c.b);
                    return (
                      <tr key={r.key}>
                        <td className="mono" title={rowTitle(r)}>
                          {rowCode(r)}
                        </td>
                        <td className="num mono">{fmtScore(scoreOf(A, r))}</td>
                        <td className="num mono">{fmtScore(scoreOf(B, r))}</td>
                        <td className="num mono">{fmtSigned(r.diff)}</td>
                        <td className="num mono">{r.ci ? `${fmtPlain(r.ci[0])} – ${fmtPlain(r.ci[1])}` : '—'}</td>
                        <td className="num mono">{fmtP(r.p)}</td>
                        <td className="num mono">{fmtP(r.pHolm)}</td>
                        <td>
                          {v.status === 'unknown' ? (
                            <span className="t-small t-secondary">{v.text}</span>
                          ) : v.status === 'pass' ? (
                            <StatusBadge status="pass" label={v.text} />
                          ) : v.title ? (
                            <span className="t-small t-secondary" title={v.title}>
                              {v.text}
                            </span>
                          ) : (
                            <StatusBadge status="inconclusive" tone="neutral" icon="clock" label="n.s." />
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {c.fairness?.withheld ? (
              <Banner tone="warning" title="Speed comparison withheld (engine drift)">
                {c.fairness.reason ?? 'The two models ran on different engine versions.'}
              </Banner>
            ) : A?.tokS && B?.tokS ? (
              <div className="speed-line">
                <Icon name="gauge" />
                <span className="t-small">
                  Speed (filtered mean): {c.a} {A.tokS.toFixed(1)} vs {c.b} {B.tokS.toFixed(1)} gen tok/s = {(A.tokS / B.tokS).toFixed(2)}×{fair && c.fairness?.engine ? ` · same engine ${c.fairness.engine} → comparable` : ''}
                </span>
                {fair ? <StatusBadge status="pass" label="Fair" /> : null}
              </div>
            ) : (
              <p className="t-small t-secondary" style={{ margin: 0 }}>
                — No speed comparison in the analysis payload. <Link to={evidenceHref('efficiency', study, payload, mode)}>Open Efficiency</Link>
              </p>
            )}
          </Card>
        </div>
      )}
    </>
  );
}

/** Forest plot of the paired differences with 95% CIs; filled square = significant after Holm. */
function ForestPlot({ rows, a, b, width = 526 }: { rows: ComparisonRow[]; a: string; b: string; width?: number }) {
  const withCi = rows.filter((r) => r.ci && r.diff !== null);
  if (!withCi.length) return <p className="t-secondary">No CIs in the payload, so the forest plot is not drawn.</p>;
  const span = Math.max(5, Math.ceil(Math.max(...withCi.flatMap((r) => [Math.abs(r.ci![0]), Math.abs(r.ci![1])])) / 5) * 5);
  const L = 110;
  const P = 266;
  const rowH = 28;
  const plotH = rows.length * rowH;
  const x = (v: number) => L + ((v + span) / (2 * span)) * P;
  const ticks: number[] = [];
  for (let t = -span; t <= span; t += 5) ticks.push(t);
  return (
    <svg className="chart-svg score-chart" viewBox={`0 0 ${width} ${plotH + 24}`} width={width} height={plotH + 24} role="img" aria-label={`Forest plot of ${a} minus ${b}: ${withCi.map((r) => `${rowName(r)} ${fmtSigned(r.diff)}`).join(', ')}`}>
      {ticks.map((t) => (
        <g key={t}>
          <rect x={x(t)} y={0} width={1} height={plotH} fill="var(--color-chart-grid)" />
          <text x={x(t) + 0.5} y={plotH + 18} textAnchor="middle" className="tick">
            {t === 0 ? '0' : t > 0 ? `+${t}` : `${MINUS}${-t}`}
          </text>
        </g>
      ))}
      {rows.map((r, i) => {
        if (!r.ci || r.diff === null) return null;
        const y = i * rowH;
        const sig = isNotSignificant(r.ci, r.pHolm) === false;
        return (
          <g key={r.key}>
            <text x={0} y={y + 18}>
              {rowName(r)}
            </text>
            <rect x={x(r.ci[0])} y={y + 13} width={x(r.ci[1]) - x(r.ci[0])} height={2} fill="var(--color-text-primary)" />
            {sig ? (
              <rect x={x(r.diff) - 5} y={y + 9} width={10} height={10} fill="var(--color-bg-accent)" />
            ) : (
              <rect x={x(r.diff) - 4.25} y={y + 9.75} width={8.5} height={8.5} fill="var(--color-bg-surface-raised)" stroke="var(--color-text-primary)" strokeWidth={1.5} />
            )}
            <text x={L + P + 8} y={y + 18} className="value">
              {fmtSigned(r.diff)} [{fmtPlain(r.ci[0])}, {fmtPlain(r.ci[1])}]{sig ? ' sig.' : ''}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function HypothesesCard({ hyps, study, payload, mode }: { hyps: HypothesisView[]; study: string; payload: Analysis; mode: string | null }) {
  if (!hyps.length) return <p className="t-secondary">No hypotheses in this study.</p>;
  return (
    <Card title="Hypotheses" sub="Stated before the run (study.yaml). Verdicts are computed only where a check is defined; the rest show their evidence.">
      <div className="table-wrap">
        <table className="data fixed hyp-table">
          <caption className="sr-only">Hypotheses</caption>
          <colgroup>
            <col style={{ width: 60 }} />
            <col />
            <col style={{ width: 140 }} />
            <col style={{ width: 120 }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">ID</th>
              <th scope="col">Hypothesis · numbers behind it</th>
              <th scope="col">Verdict</th>
              <th scope="col">
                <span className="sr-only">Evidence</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {hyps.map((h) => {
              const verdict = h.hasCheck ? (h.verdict && h.verdict !== 'text_only' ? h.verdict : 'inconclusive') : 'text_only';
              const ev = h.evidence[0];
              const to = ev?.ref.startsWith('comparisons.')
                ? evidenceHref('comparisons', study, payload, mode, ev.ref.split('.')[1])
                : evidenceHref('results', study, payload, mode);
              const values = h.values ? Object.entries(h.values).map(([k, v]) => `${k} ${typeof v === 'number' ? v.toFixed(3).replace(/\.?0+$/, '') : JSON.stringify(v)}`).join(' · ') : null;
              return (
                <tr key={h.id}>
                  <td className="mono-cell">{h.id}</td>
                  <td>
                    <span className="cell-main">{h.text}</span>
                    <span className="cell-sub">{h.summary ?? values ?? (h.hasCheck ? 'No values in the payload yet.' : 'Text only: the numbers are in the comparisons and results.')}</span>
                  </td>
                  <td>{verdict === 'text_only' ? <StatusBadge status="text_only" icon="clock" /> : <StatusBadge status={verdict} />}</td>
                  <td>
                    <Link className="btn btn-ghost btn-evidence" to={to}>
                      <Icon name="chevronRight" /> Evidence
                      <span className="sr-only"> for {h.id}</span>
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
