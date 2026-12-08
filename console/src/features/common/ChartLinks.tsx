import { apiUrl } from '../../api/client';

/** Engine-rendered chart files (A8): PNG, SVG and the 1080² PNG. */
export function ChartLinks({ study, id }: { study: string; id: string }) {
  return (
    <div className="chart-actions">
      <a className="btn btn-ghost" href={apiUrl('/api/analysis/{study}/charts/{chart_id}.{ext}', { study, chart_id: id, ext: 'png' })} download>
        PNG
      </a>
      <a className="btn btn-ghost" href={apiUrl('/api/analysis/{study}/charts/{chart_id}.{ext}', { study, chart_id: id, ext: 'svg' })} download>
        SVG
      </a>
      <a className="btn btn-ghost" href={apiUrl('/api/analysis/{study}/charts/{chart_id}.{ext}', { study, chart_id: id, ext: 'png' }, { size: 1080 })} download>
        1080²
      </a>
    </div>
  );
}
