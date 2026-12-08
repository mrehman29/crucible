import type { ModelRow } from '../../api/adapters';
import { fmtCIBracket, fmtScore } from '../../lib/format';

const seriesColor = (order: string[], label: string) => `var(--color-chart-series-${(Math.max(0, order.indexOf(label)) % 8) + 1})`;

/** Short model name from its id: the part before the source tag (and a trailing arch tag). */
export function shortModelId(r: ModelRow): string {
  const id = r.modelId ?? r.label;
  const source = r.tags?.source;
  let out = source && id.includes(`-${source}`) ? id.slice(0, id.indexOf(`-${source}`)) : id;
  const arch = r.tags?.arch;
  if (arch && out.endsWith(`-${arch}`)) out = out.slice(0, -arch.length - 1);
  return out;
}

/** Legend name: the label and its quant tag (or short model id), else its display name. */
export function legendName(r: ModelRow, byId = false): string {
  if (byId && r.modelId) return `${r.label} · ${shortModelId(r)}`;
  const quant = r.tags?.quant;
  return quant ? `${r.label} · ${quant}` : r.displayName ? `${r.label} · ${r.displayName}` : r.label;
}

/** Axis: 4 intervals of a round step that cover the CIs with a little headroom. */
export function scoreAxis(lo: number, hi: number): { min: number; step: number } {
  for (const step of [1, 2, 4, 5, 6, 8, 10, 20, 25]) {
    const min = Math.max(0, Math.floor((lo - 3) / step) * step);
    if (min + 4 * step >= Math.min(100, hi + 1)) return { min, step };
  }
  return { min: 0, step: 25 };
}

/**
 * Horizontal score + CI bar chart drawn from analysis payload values (no invented data).
 * Series colors follow study label order (series identity is the same in light and dark).
 * Renders the chart, its legend and its footnote as siblings so the card's gap spaces them.
 */
export function ScoreChart({ rows, order, legend, source, width = 426, compact = false }: { rows: ModelRow[]; order: string[]; legend?: ModelRow[]; source?: string; width?: number; compact?: boolean }) {
  const pts = rows.filter((r) => r.crucible.score !== null);
  if (!pts.length) return <p className="t-secondary">No scores in the analysis payload.</p>;
  const lo = Math.min(...pts.map((r) => r.crucible.ci?.[0] ?? r.crucible.score!));
  const hi = Math.max(...pts.map((r) => r.crucible.ci?.[1] ?? r.crucible.score!));
  const { min, step } = scoreAxis(lo, hi);
  const max = min + 4 * step;
  const W = width;
  const L = 16 + 14 * Math.max(...pts.map((r) => r.label.length));
  const R = compact ? 130 : 120;
  const rowH = 30;
  const plotH = pts.length * rowH;
  const H = plotH + 24;
  const x = (v: number) => L + ((v - min) / Math.max(1, max - min)) * (W - L - R);
  const ticks = Array.from({ length: 5 }, (_, i) => min + step * i);
  return (
    <>
      <svg className="chart-svg score-chart" viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={`Crucible Score by model: ${pts.map((r) => `${r.label} ${fmtScore(r.crucible.score)}`).join(', ')}`}>
        {ticks.map((t) => (
          <g key={t}>
            <rect x={Math.round(x(t) * 2) / 2} y={0} width={1} height={plotH} fill="var(--color-chart-grid)" />
            <text x={x(t)} y={H - 4} textAnchor="middle" className="tick">
              {Math.round(t)}
            </text>
          </g>
        ))}
        {pts.map((r, i) => {
          const y = i * rowH + 8;
          return (
            <g key={r.label}>
              <text x={0} y={y + 11} className="label">
                {r.label}
              </text>
              <rect x={L} y={y} width={Math.max(0, x(r.crucible.score!) - L)} height={14} fill={seriesColor(order, r.label)} rx={2} />
              {r.crucible.ci ? (
                <g fill="var(--color-text-primary)">
                  <rect x={x(r.crucible.ci[0]) - 1} y={y + 6} width={x(r.crucible.ci[1]) - x(r.crucible.ci[0]) + 2} height={2} />
                  <rect x={x(r.crucible.ci[0]) - 1} y={y + 1} width={2} height={12} />
                  <rect x={x(r.crucible.ci[1]) - 1} y={y + 1} width={2} height={12} />
                </g>
              ) : null}
              <text x={W - R + 8} y={y + 11} className="value">
                {fmtScore(r.crucible.score)} {fmtCIBracket(r.crucible.ci)}
              </text>
            </g>
          );
        })}
      </svg>
      {compact ? null : <><div className="legend chart-legend">
        {(legend ?? pts).map((r) => (
          <span key={r.label}>
            <span className="legend-dot" style={{ background: seriesColor(order, r.label) }} />
            {legendName(r)}
          </span>
        ))}
      </div>
      <p className="t-small t-secondary" style={{ margin: 0 }}>
        Axis starts at {min}.{pts.some((r) => !r.crucible.ci) ? ' Some models have no CI in the payload.' : ''}
        {source ? ` ${source}` : ''}
      </p></>}
    </>
  );
}

/** Grouped bars: one group per suite, one bar per model in study label order (0–100). */
export function SuiteChart({ rows, suites, order, width = 590 }: { rows: ModelRow[]; suites: string[]; order: string[]; width?: number }) {
  const W = width;
  const L = 36;
  const plotH = 200;
  const gw = (W - L) / Math.max(1, suites.length);
  const inner = rows.length * 17 - 3;
  const y = (v: number) => plotH - (Math.max(0, Math.min(100, v)) / 100) * plotH;
  return (
    <>
      <svg className="chart-svg score-chart" viewBox={`0 -8 ${W} 248`} width={W} height={248} style={{ marginTop: -8 }} role="img" aria-label={`Score per suite for ${rows.map((r) => r.label).join(', ')}`}>
        {[0, 25, 50, 75, 100].map((t) => (
          <g key={t}>
            <rect x={L} y={y(t)} width={W - L} height={1} fill="var(--color-chart-grid)" />
            <text x={30} y={y(t) + 4} textAnchor="end" className="tick">
              {t}
            </text>
          </g>
        ))}
        {suites.map((s, gi) => {
          const x0 = L + gi * gw + (gw - inner) / 2;
          return (
            <g key={s}>
              {rows.map((r, i) => {
                const v = r.suites[s]?.score;
                return typeof v === 'number' ? <rect key={r.label} x={x0 + i * 17} y={y(v)} width={14} height={plotH - y(v)} fill={seriesColor(order, r.label)} /> : null;
              })}
              <text x={L + gi * gw + gw / 2} y={220} textAnchor="middle" className="tick">
                {(s.split('_')[0] ?? s).toUpperCase()}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="legend chart-legend">
        {rows.map((r) => (
          <span key={r.label}>
            <span className="legend-dot" style={{ background: seriesColor(order, r.label) }} />
            {legendName(r, true)}
          </span>
        ))}
      </div>
    </>
  );
}
