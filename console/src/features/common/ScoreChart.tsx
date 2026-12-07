import type { ModelRow } from '../../api/adapters';
import { fmtCIBracket, fmtScore } from '../../lib/format';

/**
 * Horizontal score + CI bar chart drawn from analysis payload values (no invented data).
 * Series colors follow study label order (series identity is the same in light and dark).
 */
export function ScoreChart({ rows, order }: { rows: ModelRow[]; order: string[] }) {
  const pts = rows.filter((r) => r.crucible.score !== null);
  if (!pts.length) return <p className="t-secondary">No scores in the analysis payload.</p>;
  const lo = Math.min(...pts.map((r) => r.crucible.ci?.[0] ?? r.crucible.score!));
  const hi = Math.max(...pts.map((r) => r.crucible.ci?.[1] ?? r.crucible.score!));
  const min = Math.max(0, Math.floor((lo - 4) / 4) * 4);
  const max = Math.min(100, Math.ceil((hi + 2) / 4) * 4);
  const W = 420;
  const L = 44;
  const R = 150;
  const rowH = 30;
  const H = pts.length * rowH + 28;
  const x = (v: number) => L + ((v - min) / Math.max(1, max - min)) * (W - L - R);
  const ticks = Array.from({ length: 5 }, (_, i) => min + ((max - min) * i) / 4);
  return (
    <figure style={{ margin: 0 }}>
      <svg className="chart-svg" viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`Crucible Score by model: ${pts.map((r) => `${r.label} ${fmtScore(r.crucible.score)}`).join(', ')}`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={0} y2={H - 22} stroke="var(--color-chart-grid)" />
            <text x={x(t)} y={H - 6} textAnchor="middle">
              {Math.round(t)}
            </text>
          </g>
        ))}
        {pts.map((r, i) => {
          const y = i * rowH + 6;
          const color = `var(--color-chart-series-${(Math.max(0, order.indexOf(r.label)) % 8) + 1})`;
          return (
            <g key={r.label}>
              <text x={0} y={y + 14}>
                {r.label}
              </text>
              <rect x={L} y={y} width={Math.max(0, x(r.crucible.score!) - L)} height={18} fill={color} rx={2} />
              {r.crucible.ci ? (
                <g stroke="var(--color-text-primary)" strokeWidth={1.5}>
                  <line x1={x(r.crucible.ci[0])} x2={x(r.crucible.ci[1])} y1={y + 9} y2={y + 9} />
                  <line x1={x(r.crucible.ci[0])} x2={x(r.crucible.ci[0])} y1={y + 3} y2={y + 15} />
                  <line x1={x(r.crucible.ci[1])} x2={x(r.crucible.ci[1])} y1={y + 3} y2={y + 15} />
                </g>
              ) : null}
              <text x={W - R + 10} y={y + 14}>
                {fmtScore(r.crucible.score)} {fmtCIBracket(r.crucible.ci)}
              </text>
            </g>
          );
        })}
      </svg>
      <figcaption className="legend" style={{ marginTop: 8 }}>
        {pts.map((r) => (
          <span key={r.label}>
            <span className="legend-swatch" style={{ background: `var(--color-chart-series-${(Math.max(0, order.indexOf(r.label)) % 8) + 1})` }} />
            {r.label}
            {r.displayName ? ` · ${r.displayName}` : ''}
          </span>
        ))}
      </figcaption>
      <p className="t-small t-secondary" style={{ margin: '4px 0 0' }}>
        Axis starts at {min}.{pts.some((r) => !r.crucible.ci) ? ' Some models have no CI in the payload.' : ''}
      </p>
    </figure>
  );
}
