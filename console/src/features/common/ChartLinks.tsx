import { useId } from 'react';
import { apiUrl } from '../../api/client';

/**
 * Why the downloads can differ from the preview: each chart download is rendered on demand
 * from the persisted analysis summary (the ZIP packs the files saved with that analysis),
 * whatever run scope it was computed for. The chart endpoint takes no run or mode parameter,
 * so downloads do not follow the page's run/thinking selection.
 */
export const PERSISTED_CHART_NOTE =
  'Downloads are rendered on demand from the persisted analysis (the ZIP holds the chart files saved with it); they do not follow the run or thinking-mode selection shown in the preview.';

/** Accessible name for one download link; it starts with the visible format label. */
export function chartLinkLabel(format: string, subject = 'analysis chart'): string {
  return `${format} · persisted ${subject} (does not follow the current run or thinking-mode selection)`;
}

/** Engine-rendered chart files (A8): PNG, SVG and the 1080² PNG. */
export function ChartLinks({ study, id, subject }: { study: string; id: string; subject?: string }) {
  const noteId = useId();
  const links: { format: string; ext: 'png' | 'svg'; size?: number }[] = [
    { format: 'PNG', ext: 'png' },
    { format: 'SVG', ext: 'svg' },
    { format: '1080²', ext: 'png', size: 1080 },
  ];
  return (
    <div className="chart-actions" role="group" aria-label="Download persisted analysis chart" aria-describedby={noteId}>
      <span id={noteId} className="sr-only">
        {PERSISTED_CHART_NOTE}
      </span>
      {links.map((l) => (
        <a
          key={l.format}
          className="btn btn-ghost"
          href={apiUrl('/api/analysis/{study}/charts/{chart_id}.{ext}', { study, chart_id: id, ext: l.ext }, l.size ? { size: l.size } : undefined)}
          download
          aria-label={chartLinkLabel(l.format, subject)}
          title={subject ? `Persisted ${subject}. ${PERSISTED_CHART_NOTE}` : PERSISTED_CHART_NOTE}
        >
          {l.format}
        </a>
      ))}
    </div>
  );
}
