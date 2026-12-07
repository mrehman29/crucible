import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { apiUrl } from '../../api/client';
import { analysisCharts, type ChartView } from '../../api/adapters';
import { usePageMeta } from '../../app/shellData';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, StateMessage } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { humanize } from '../../lib/format';
import { ModeSegment, RunSelect, useAnalysisQuery } from '../common/analysis';

export function Charts() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Charts' }]);
  const { analysis, runId, mode, modes, set } = useAnalysisQuery(study);
  const a = analysis.data;
  const charts = a ? analysisCharts(a) : [];
  const zip = apiUrl('/api/analysis/{study}/charts.zip', { study });

  const toolbar = (
    <div className="row-between">
      <div className="row">
        <RunSelect study={study} value={runId} onChange={(v) => set('run', v)} />
        <ModeSegment modes={modes} value={mode} onChange={(m) => set('thinking', m)} />
      </div>
      <a className={`btn${charts.length ? '' : ' disabled'}`} href={charts.length ? zip : undefined} aria-disabled={!charts.length} download>
        <Icon name="zip" /> Export all (ZIP)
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

  return (
    <>
      <h1 className="sr-only">Charts</h1>
      {toolbar}
      {analysis.error ? <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Charts refresh" /> : null}
      <p className="t-small t-secondary" style={{ margin: 0 }}>
        Charts are rendered by the analysis engine and served as files (GET /api/analysis/{study}/charts/&lt;id&gt;.png|svg), so the Console and the report use the same images.
      </p>
      {charts.length === 0 ? (
        <section className="card">
          <StateMessage icon="chart" title="No charts for this study">
            The analysis did not list any charts. Charts appear once the analysis engine renders them for a finished run.
          </StateMessage>
        </section>
      ) : (
        <div className="grid grid-2 stack-md">
          {charts.map((c) => (
            <ChartCard key={c.id} c={c} study={study} />
          ))}
        </div>
      )}
    </>
  );
}

function ChartCard({ c, study }: { c: ChartView; study: string }) {
  const [failed, setFailed] = useState(false);
  const src = (ext: string, size?: number) => apiUrl('/api/analysis/{study}/charts/{chart_id}.{ext}', { study, chart_id: c.id, ext }, size ? { size } : undefined);
  const unavailable = !c.available || failed;
  return (
    <Card
      title={c.title ?? humanize(c.id)}
      sub={c.subtitle ?? <code>{c.id}</code>}
      actions={
        unavailable ? undefined : (
          <>
            {c.kinds.includes('png') ? (
              <a className="btn btn-ghost" href={src('png')} download aria-label={`Download ${c.id} PNG`}>
                PNG
              </a>
            ) : null}
            {c.kinds.includes('svg') ? (
              <a className="btn btn-ghost" href={src('svg')} download aria-label={`Download ${c.id} SVG`}>
                SVG
              </a>
            ) : null}
            {c.kinds.includes('png') ? (
              <a className="btn btn-ghost" href={src('png', 1080)} download aria-label={`Download ${c.id} 1080 by 1080 PNG`}>
                1080²
              </a>
            ) : null}
          </>
        )
      }
    >
      <div className="chart-img">
        {unavailable ? (
          <Banner tone="info" title="Chart not available for this study">
            {c.reason ?? (failed ? 'The chart endpoint returned an error (not rendered for this study).' : 'Not rendered.')}
          </Banner>
        ) : (
          <img src={src(c.kinds.includes('svg') ? 'svg' : 'png')} alt={`${c.title ?? humanize(c.id)} chart`} loading="lazy" onError={() => setFailed(true)} />
        )}
      </div>
      {c.footnote ? <p className="t-small t-secondary" style={{ margin: 0 }}>{c.footnote}</p> : null}
    </Card>
  );
}
