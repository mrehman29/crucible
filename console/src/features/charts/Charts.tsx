import type { ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { apiUrl } from '../../api/client';
import { analysisCharts, analysisComparisons, analysisEfficiency, analysisRows, type ModelRow } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Busy, Card, ErrorBanner, Segment, SkeletonCard, StateMessage } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtInt, isNotSignificant, MINUS } from '../../lib/format';
import { RunSelect, useAnalysisQuery, type Mode } from '../common/analysis';
import { GroupedBars, ScoreChart, scoreAxis, seriesColor } from '../common/ScoreChart';
import { ChartLinks } from '../common/ChartLinks';

const fmtPlain = (v: number) => (v < 0 ? `${MINUS}${Math.abs(v).toFixed(1)}` : v.toFixed(1));
const fmtSignedTick = (t: number) => (t === 0 ? '0' : t > 0 ? `+${t}` : `${MINUS}${-t}`);
export const SUITE_SCORE_CAPTION = 'Mean task score per suite; partial credit is retained';

/**
 * Captions for the overall paired-difference preview. Current analyses give the Crucible
 * Score row a CI-only verdict (no p); older analyses carried a Holm-adjusted p on that row,
 * and the plot then keeps the Holm rule (filled only when the CI excludes 0 and Holm p < 0.05).
 * The persisted download of this card is the suite-comparison chart, not this preview.
 */
export function pairedDifferencesCaption(overallRows: { pHolm: number | null }[]): { sub: string; foot: string } {
  const holm = overallRows.some((r) => r.pHolm !== null);
  const ciOnly = overallRows.some((r) => r.pHolm === null);
  const rule =
    holm && ciOnly
      ? 'Filled = CI excludes 0 (CI-only rows) or CI excludes 0 and Holm p < 0.05 (rows with Holm p); * = CI excludes 0 but Holm p ≥ 0.05.'
      : holm
        ? 'Filled = CI excludes 0 and Holm p < 0.05; outlined with * = CI excludes 0 but Holm p ≥ 0.05.'
        : 'Filled = CI excludes 0 (CI-only).';
  return {
    sub: `Crucible Score, A ${MINUS} B · 95% CI · ${holm && !ciOnly ? 'Holm-adjusted verdict (older analysis)' : holm ? 'CI-only and Holm-adjusted rows' : 'CI-only verdict'}`,
    foot: `${rule} Downloads: persisted suite-comparison chart.`,
  };
}

/** Accessible subject of this card's downloads: the persisted chart plots suite differences. */
export const SUITE_COMPARISON_DOWNLOAD = 'suite-comparison chart (suite differences, not this overall preview)';
export const chartModes = (modes: string[]) => (['on', 'off'] as const).filter((m) => modes.length === 0 || modes.includes(m));

/**
 * S14: the study's charts drawn from the analysis payload; each card links the engine-rendered
 * PNG/SVG/1080² files (A8), the same files the report embeds.
 */
/** Full disclosure for the thinking card (tooltip; the chart's accessible label says the same). */
export const THINKING_UNPAIRED_NOTE =
  'Each bar is the thinking-on suite mean minus the thinking-off suite mean, each over the tasks that mode has; not a matched-pair effect.';

export function Charts() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Charts' }]);
  const { analysis, runId, mode, modes, set } = useAnalysisQuery(study);
  const shell = useShellData();
  const a = analysis.data;
  const charts = a ? analysisCharts(a) : [];
  const zip = apiUrl('/api/analysis/{study}/charts.zip', { study });
  const opts = chartModes(modes);

  const toolbar = (
    <div className="row-between toolbar charts-toolbar">
      <div className="row toolbar-row">
        <RunSelect study={study} value={runId} onChange={(v) => set('run', v)} />
        {opts.length && mode ? (
          <Segment<string>
            label="thinking"
            options={opts.map((m) => ({ id: m, label: m }))}
            value={mode}
            onChange={(m) => set('thinking', m)}
          />
        ) : null}
        <span className="t-small t-secondary charts-note">
          {charts.length} charts from GET /api/analysis/{study} · rendered by the analysis engine (A8), same files as report/
        </span>
      </div>
      <a className={`btn${charts.length ? '' : ' disabled'}`} href={charts.length ? zip : undefined} aria-disabled={!charts.length} download>
        <Icon name="download" /> Export all (.zip)
      </a>
    </div>
  );

  if (analysis.error && !a) return (<>{toolbar}<ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Charts" /></>);
  if (!a)
    return (
      <Busy busy={analysis.slow} label="charts">
        {analysis.slow ? (
          <div className="grid grid-3">
            {[0, 1, 2].map((i) => (
              <SkeletonCard key={i} rows={4} />
            ))}
          </div>
        ) : (
          <div aria-busy="true" />
        )}
      </Busy>
    );

  const m: Mode = mode ?? 'on';
  const rows = analysisRows(a, m).map((r) => {
    const reg = r.modelId ? shell.models?.find((x) => x.id === r.modelId) : undefined;
    return Object.keys(r.tags).length || !reg ? r : { ...r, tags: (reg.tags ?? {}) as Record<string, string> };
  });
  const order = rows.map((r) => r.label);
  const sorted = [...rows].sort((x, y) => (y.crucible.score ?? -1) - (x.crucible.score ?? -1));
  const suites = [...new Set(rows.flatMap((r) => Object.keys(r.suites)))];
  const has = (re: RegExp) => charts.find((c) => re.test(c.id));
  const eff = analysisEfficiency(a, m);
  const comps = analysisComparisons(a, m);
  const onRows = analysisRows(a, 'on');
  const offRows = analysisRows(a, 'off');
  const n = rows[0] ? Object.values(rows[0].suites).reduce((p, q) => p + (q?.n ?? 0), 0) : 0;
  const card = (id: RegExp, title: string, sub: string, body: ReactNode, foot?: ReactNode, subject?: string) => {
    const c = has(id);
    if (!c) return null;
    return (
      <Card key={c.id} className="chart-card" title={title} sub={sub} actions={c.available ? <ChartLinks study={study} id={c.id} subject={subject} /> : undefined}>
        {body}
        {foot}
      </Card>
    );
  };
  const foot = (t: ReactNode, title?: string) => <p className="t-small t-secondary" style={{ margin: 0 }} title={title}>{t}</p>;
  const { min } = (() => {
    const pts = rows.filter((r) => r.crucible.score !== null);
    return pts.length ? scoreAxis(Math.min(...pts.map((r) => r.crucible.ci?.[0] ?? r.crucible.score!)), Math.max(...pts.map((r) => r.crucible.ci?.[1] ?? r.crucible.score!))) : { min: 0 };
  })();
  const effRows = eff.filter((e) => order.includes(e.label));
  const engine = effRows.find((e) => e.engineLabel)?.engineLabel?.split(' ').pop();
  const vramCap = Number((a.efficiency as Record<string, Record<string, unknown>> | undefined)?.[effRows[0]?.label ?? '']?.vram_total_gb) || null;
  const ctx = rows.map((r) => shell.models?.find((x) => x.id === r.modelId)?.serving).find((s) => s && typeof (s as Record<string, unknown>).ctx_len === 'number') as Record<string, unknown> | undefined;
  const offload = effRows.filter((e) => (e.offloadLayers ?? 0) > 0);
  // Difference of each mode's own suite mean (thinking on minus off). The two means can
  // cover different tasks when a mode is incomplete, so this is not a matched-pair effect.
  const modeMeanDiff = (label: string, suite: string): number | null => {
    const on = onRows.find((x) => x.label === label)?.suites[suite]?.score;
    const off = offRows.find((x) => x.label === label)?.suites[suite]?.score;
    return typeof on === 'number' && typeof off === 'number' ? on - off : null;
  };
  const thinkingDeltas = suites.flatMap((suite) => rows.flatMap((r) => {
    const d = modeMeanDiff(r.label, suite);
    return d === null ? [] : [d];
  }));
  const deltaAxis = signedAxis(thinkingDeltas);

  const cols: ReactNode[][] = [[], [], []];
  const push = (i: number, node: ReactNode) => node && cols[i].push(node);
  const forestCaption = pairedDifferencesCaption(
    comps.map((c) => c.rows.find((r) => r.metric === 'crucible_score')).filter((r): r is NonNullable<typeof r> => Boolean(r && r.ci && r.diff !== null)),
  );
  push(0, card(/score/, 'Crucible Score by model', `thinking ${m} · 95% CI`, <ScoreChart rows={sorted} order={order} width={344} left={30} right={110} compact />, foot(`n = ${fmtInt(n)} tasks per model · axis starts at ${min}`)));
  push(
    1,
    card(
      /suite/,
      'Score per suite',
      `thinking ${m} · bars ${order.join(', ')}`,
      <GroupedBars rows={rows} suites={suites} order={order} width={344} plotH={150} barW={12} ticks={[0, 50, 100]} legendById={false} value={(r, s) => r.suites[s]?.score} label={`Score per suite for ${order.join(', ')}`} />,
      foot(SUITE_SCORE_CAPTION),
    ),
  );
  push(
    2,
    card(
      /speed/,
      'Speed vs quality',
      `gen tok/s (filtered mean) vs Crucible Score · thinking ${m}`,
      <Scatter rows={rows} order={order} speed={(l) => eff.find((e) => e.label === l)?.genTokS ?? rows.find((r) => r.label === l)?.tokS ?? null} />,
      foot(`Mean generation throughput from filtered records${engine ? ` · same engine ${engine}` : ''}`),
    ),
  );
  push(
    0,
    comps.length
      ? card(/paired|compar/, 'Paired differences by comparison', forestCaption.sub, <CompareForest comps={comps} />, (
          <>
            {comps
              .map((c) => c.rows.find((r) => r.metric === 'crucible_score'))
              .filter((r) => r && r.ci && (r.ci[0] > 0 || r.ci[1] < 0) && r.pHolm !== null && r.pHolm >= 0.05)
              .map((r) => (
                <p key={r!.metric + r!.pHolm} className="t-small t-secondary" style={{ margin: 0 }}>
                  * CI excludes 0 but p Holm = {r!.pHolm!.toFixed(3)} → not significant
                </p>
              ))}
            {foot(forestCaption.foot)}
          </>
        ), SUITE_COMPARISON_DOWNLOAD)
      : null,
  );
  push(
    1,
    onRows.length && offRows.length
      ? card(
          /thinking/,
          `Thinking on ${MINUS} off`,
          `mean difference · bars ${order.join(', ')}`,
          <GroupedBars
            rows={rows}
            suites={suites}
            order={order}
            width={344}
            plotH={150}
            barW={12}
            L={30}
            domain={deltaAxis.domain}
            height={180}
            ticks={deltaAxis.ticks}
            legendById={false}
            value={(r, s) => {
              const d = modeMeanDiff(r.label, s);
              return d === null ? null : Math.round(d * 10) / 10;
            }}
            label={`Unpaired difference of mean suite scores, thinking on minus off, for ${order.join(', ')}`}
          />,
          foot('Positive = higher mean with thinking on · unpaired means', THINKING_UNPAIRED_NOTE),
        )
      : null,
  );
  push(
    2,
    effRows.some((e) => e.peakVramGb !== null)
      ? card(
          /vram/,
          `Peak VRAM vs ${vramCap ?? '—'} GB card`,
          `S6 · thinking ${m}${ctx ? ` · ctx ${String(ctx.ctx_len)}` : ''}`,
          <VramBars rows={effRows.filter((e) => e.peakVramGb !== null).sort((x, y) => x.peakVramGb! - y.peakVramGb!)} order={order} cap={vramCap} />,
          foot(`Red line = ${vramCap ?? '—'} GB card${offload.length ? ` · ${offload.map((o) => `* ${o.label} needs ${o.offloadLayers} layers on CPU (offload) to fit`).join(' · ')}` : ''}`),
        )
      : null,
  );

  return (
    <>
      <h1 className="sr-only">Charts</h1>
      {toolbar}
      {analysis.error ? <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Charts refresh" /> : null}
      {charts.length === 0 ? (
        <section className="card">
          <StateMessage icon="chart" title="No charts for this study">
            The analysis did not list any charts. Charts appear once the analysis engine renders them for a finished run.
          </StateMessage>
        </section>
      ) : (
        <div className="chart-gallery">{[0, 1].flatMap((row) => cols.map((c) => c[row]).filter(Boolean))}</div>
      )}
    </>
  );
}

function Scatter({ rows, order, speed }: { rows: ModelRow[]; order: string[]; speed: (label: string) => number | null }) {
  const pts = rows.map((r) => ({ r, x: speed(r.label), y: r.crucible.score })).filter((p): p is { r: ModelRow; x: number; y: number } => p.x !== null && p.y !== null);
  if (!pts.length) return <p className="t-secondary">No speed data in the analysis payload.</p>;
  const W = 344;
  const L = 34;
  const P = 286;
  const H = 150;
  const xMax = Math.max(100, Math.ceil(Math.max(...pts.map((p) => p.x)) / 25) * 25);
  const [yMin, yMax] = scoreDomain(pts.map((p) => p.y));
  const x = (v: number) => L + (v / xMax) * P;
  const y = (v: number) => H - ((v - yMin) / (yMax - yMin)) * H;
  return (
    <svg className="chart-svg score-chart" viewBox={`0 -8 ${W} 188`} width={W} height={188} style={{ marginTop: -8 }} role="img" aria-label={`Speed vs quality: ${pts.map((p) => `${p.r.label} ${p.x} tok/s, ${p.y}`).join('; ')}`}>
      {scoreTicks([yMin, yMax]).map((t) => (
        <g key={t}>
          <rect x={L} y={y(t)} width={P} height={1} fill="var(--color-chart-grid)" />
          <text x={28} y={y(t) + 4} textAnchor="end" className="tick">
            {t}
          </text>
        </g>
      ))}
      {[0, 0.25, 0.5, 0.75, 1].map((f) => (
        <text key={f} x={x(f * xMax)} y={H + 18} textAnchor="middle" className="tick">
          {f * xMax}
        </text>
      ))}
      {pts.map((p) => (
        <g key={p.r.label}>
          <circle cx={x(p.x)} cy={y(p.y)} r={6} fill={seriesColor(order, p.r.label)} />
          <text x={x(p.x) - 6} y={y(p.y) + 4} textAnchor="end">
            {p.r.label}
          </text>
        </g>
      ))}
    </svg>
  );
}

export function signedAxis(values: number[]): { domain: [number, number]; ticks: number[] } {
  if (!values.length) return { domain: [-5, 5], ticks: [-5, 0, 5] };
  const extent = Math.max(Math.abs(Math.min(0, ...values)), Math.abs(Math.max(0, ...values)));
  const step = Math.max(1, Math.ceil(extent / 15) * 5);
  const bound = Math.max(step, Math.ceil(extent / step) * step);
  const ticks: number[] = [];
  for (let tick = -bound; tick <= bound; tick += step) ticks.push(tick);
  return { domain: [-bound, bound], ticks };
}

export function scoreDomain(values: number[]): [number, number] {
  if (!values.length) return [0, 100];
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const margin = Math.max(2, Math.ceil((hi - lo) * 0.1));
  return [Math.max(0, Math.floor(lo - margin)), Math.min(100, Math.ceil(hi + margin))];
}

/**
 * Y ticks for a score domain: its bounds plus the rounded midpoint, de-duplicated, so every
 * tick lies inside the domain however narrow scoreDomain makes it (a fixed `min + 5` offset
 * would fall outside a domain such as [90, 94]).
 */
export function scoreTicks([min, max]: [number, number]): number[] {
  return Array.from(new Set([min, Math.round((min + max) / 2), max])).sort((a, b) => a - b);
}

/**
 * Forest-plot axis snapped to 4-point steps. When every interval collapses onto one
 * multiple of 4 (for example all CIs [0, 0]) the snapped extent has zero width, which
 * would divide by zero; pad one step on each side so positions stay finite.
 */
export function forestAxis(lo: number, hi: number): { min: number; max: number; ticks: number[] } {
  let min = Math.floor(lo / 4) * 4;
  let max = Math.ceil(hi / 4) * 4;
  if (!(max > min)) {
    min -= 4;
    max += 4;
  }
  const ticks: number[] = [];
  for (let t = min; t <= max; t += 4) ticks.push(t);
  return { min, max, ticks };
}

function CompareForest({ comps }: { comps: ReturnType<typeof analysisComparisons> }) {
  const rows = comps.map((c) => ({ c, r: c.rows.find((x) => x.metric === 'crucible_score') })).filter((x) => x.r && x.r.ci && x.r.diff !== null);
  if (!rows.length) return <p className="t-secondary">No paired differences in the payload.</p>;
  const lo = Math.min(...rows.map((x) => x.r!.ci![0]));
  const hi = Math.max(...rows.map((x) => x.r!.ci![1]));
  const { min, max, ticks } = forestAxis(lo, hi);
  const L = 70;
  const P = 154;
  const plotH = rows.length * 28;
  const x = (v: number) => L + ((v - min) / (max - min)) * P;
  return (
    <svg className="chart-svg score-chart" viewBox={`0 0 344 ${plotH + 24}`} width={344} height={plotH + 24} role="img" aria-label={`Paired differences: ${rows.map((x) => `${x.c.id} ${x.r!.diff}`).join(', ')}`}>
      {ticks.map((t) => (
        <g key={t}>
          <rect x={x(t)} y={0} width={1} height={plotH} fill={t === 0 ? 'var(--color-chart-axis)' : 'var(--color-chart-grid)'} />
          <text x={x(t) + 0.5} y={plotH + 18} textAnchor="middle" className="tick">
            {fmtSignedTick(t)}
          </text>
        </g>
      ))}
      {rows.map(({ c, r }, i) => {
        const y = i * 28;
        const sig = isNotSignificant(r!.ci, r!.pHolm) === false;
        const star = !sig && (r!.ci![0] > 0 || r!.ci![1] < 0);
        return (
          <g key={c.id}>
            <text x={0} y={y + 18}>
              {c.id} {c.a}
              {MINUS}
              {c.b}
            </text>
            <rect x={x(r!.ci![0])} y={y + 13} width={x(r!.ci![1]) - x(r!.ci![0])} height={2} fill="var(--color-text-primary)" />
            {sig ? (
              <rect x={x(r!.diff!) - 5} y={y + 9} width={10} height={10} fill="var(--color-bg-accent)" />
            ) : (
              <rect x={x(r!.diff!) - 4.25} y={y + 9.75} width={8.5} height={8.5} fill="var(--color-bg-surface-raised)" stroke="var(--color-text-primary)" strokeWidth={1.5} />
            )}
            <text x={L + P + 8} y={y + 18} className="value">
              {r!.diff! > 0 ? '+' : ''}
              {fmtPlain(r!.diff!)} [{fmtPlain(r!.ci![0])}, {fmtPlain(r!.ci![1])}]{star ? '*' : ''}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function VramBars({ rows, order, cap }: { rows: ReturnType<typeof analysisEfficiency>; order: string[]; cap: number | null }) {
  const W = 344;
  const L = 30;
  const P = 204;
  const top = Math.max(cap ?? 0, ...rows.map((r) => r.peakVramGb!));
  const step = top <= 32 ? 8 : 16;
  const max = Math.ceil(top / step) * step + step / 2;
  const x = (v: number) => L + (v / max) * P;
  const plotH = rows.length * 30;
  const ticks: number[] = [];
  for (let t = 0; t <= top; t += step) ticks.push(t);
  return (
    <svg className="chart-svg score-chart" viewBox={`0 0 ${W} ${plotH + 24}`} width={W} height={plotH + 24} role="img" aria-label={`Peak VRAM: ${rows.map((r) => `${r.label} ${r.peakVramGb} GB`).join(', ')}`}>
      {ticks.map((t) => (
        <g key={t}>
          <rect x={x(t)} y={0} width={1} height={plotH} fill="var(--color-chart-grid)" />
          <text x={x(t) + 0.5} y={plotH + 18} textAnchor="middle" className="tick">
            {t}
          </text>
        </g>
      ))}
      {rows.map((r, i) => {
        const y = i * 30 + 8;
        return (
          <g key={r.label}>
            <text x={0} y={y + 11}>
              {r.label}
            </text>
            <rect x={L} y={y} width={x(r.peakVramGb!) - L} height={14} fill={seriesColor(order, r.label)} rx={2} />
            <text x={L + P + 8} y={y + 11} className="value">
              {r.peakVramGb!.toFixed(1)} GB{(r.offloadLayers ?? 0) > 0 ? ' *' : ''}
            </text>
          </g>
        );
      })}
      {cap ? <rect x={x(cap)} y={0} width={2} height={plotH} fill="var(--color-bg-danger)" /> : null}
    </svg>
  );
}
