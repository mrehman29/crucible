import { Link, useParams } from 'react-router-dom';
import { call, client } from '../../api/client';
import { analysisEfficiency, analysisRows, toStudy } from '../../api/adapters';
import { usePageMeta } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, Stat, StateMessage, StatusBadge } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtFixed, fmtInt } from '../../lib/format';
import { downloadText, toCsv } from '../../lib/csv';
import { ModeSegment, RunSelect, useAnalysisQuery } from '../common/analysis';

export function Efficiency() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Efficiency' }]);
  const { analysis, runId, mode, modes, set } = useAnalysisQuery(study);
  const detail = useApi((signal) => call(client.GET('/api/studies/{name}', { params: { path: { name: study } }, signal })), [study]);
  const a = analysis.data;
  const spec = detail.data ? toStudy(detail.data.study as Record<string, unknown> & { name: string }) : null;
  const hasEfficiencySuite = spec ? spec.suites.some((s) => /efficiency/.test(s)) : true;
  const rows = a ? analysisEfficiency(a) : [];
  const names = a ? Object.fromEntries(analysisRows(a, mode).map((r) => [r.label, r.displayName ?? r.modelId ?? ''])) : {};
  const offload = rows.filter((r) => (r.offloadLayers ?? 0) > 0);
  const withheld = rows.filter((r) => r.withheld);
  const engines = [...new Set(rows.map((r) => r.engineLabel).filter(Boolean))];

  const toolbar = (
    <div className="row-between">
      <div className="row">
        <RunSelect study={study} value={runId} onChange={(v) => set('run', v)} />
            <ModeSegment modes={modes} value={mode} onChange={(m) => set('thinking', m)} />
        {engines.length ? <span className="tag">engine: {engines.join(' · ')}</span> : null}
      </div>
      <button
        type="button"
        className="btn"
        disabled={!rows.length}
        onClick={() =>
          downloadText(
            `${study}-${runId ?? 'latest'}-efficiency.csv`,
            toCsv([
              ['label', 'gen_tok_per_s', 'ttft_s', 'peak_vram_gb', 'offload_layers', 'tokens_per_correct', 'runs', 'engine_label'],
              ...rows.map((r) => [r.label, r.genTokS, r.ttftS, r.peakVramGb, r.offloadLayers, r.tokensPerCorrect, r.runs, r.engineLabel]),
            ]),
          )
        }
      >
        <Icon name="download" /> Export CSV
      </button>
    </div>
  );

  if (analysis.error && !a) return (<>{toolbar}<ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Efficiency" /></>);
  if (!a) return <Busy busy={analysis.slow} label="efficiency">{analysis.slow ? <SkeletonCard rows={5} /> : <div aria-busy="true" />}</Busy>;

  const best = (k: 'genTokS' | 'ttftS' | 'peakVramGb', dir: 1 | -1) => {
    const xs = rows.filter((r) => r[k] !== null);
    if (!xs.length) return null;
    return xs.reduce((p, q) => ((q[k]! - p[k]!) * dir > 0 ? q : p));
  };
  const fastest = best('genTokS', 1);
  const quickest = best('ttftS', -1);
  const smallest = best('peakVramGb', -1);

  return (
    <>
      <h1 className="sr-only">Efficiency</h1>
      {toolbar}
      {!hasEfficiencySuite ? (
        <Banner tone="info" title="This study has no efficiency suite">
          Speed below comes from per-task timings of the quality suites. Peak VRAM, offload and controlled speed runs need an efficiency suite (for example s6_efficiency) in the study.
        </Banner>
      ) : null}
      {offload.length ? (
        <Banner tone="warning" title="CPU offload detected">
          {offload.map((r) => `${r.label}: ${r.offloadLayers} layers offloaded`).join(' · ')}. Offloaded models run slower; speed is not comparable to fully-on-GPU models.
        </Banner>
      ) : null}
      {withheld.length ? (
        <Banner tone="warning" title="Speed comparison withheld">
          {withheld.map((r) => `${r.label}: ${r.withheld}`).join(' · ')}
        </Banner>
      ) : null}
      {rows.length === 0 ? (
        <section className="card">
          <StateMessage icon="gauge" title="No efficiency data" action={<Link className="btn" to={`/studies/${encodeURIComponent(study)}/edit`}>Open study builder</Link>}>
            {hasEfficiencySuite ? 'No finished run has efficiency measurements yet.' : 'This study has no s6_efficiency suite.'}
          </StateMessage>
        </section>
      ) : (
        <>
          <div className="grid grid-4">
            <Stat label="Fastest generation" value={fastest ? `${fmtFixed(fastest.genTokS, 1)} tok/s` : '—'} sub={fastest ? fastest.label : 'not in payload'} />
            <Stat label="Lowest TTFT" value={quickest ? `${fmtFixed(quickest.ttftS, 2)} s` : '—'} sub={quickest ? quickest.label : 'not in payload'} />
            <Stat label="Fewest tokens per correct" value={smallest ? fmtInt(rows.reduce((p, q) => (q.tokensPerCorrect !== null && (p === null || q.tokensPerCorrect < p) ? q.tokensPerCorrect : p), null as number | null)) : '—'} sub="completion + reasoning tokens" />
            <Stat label="Smallest peak VRAM" value={smallest ? `${fmtFixed(smallest.peakVramGb, 1)} GB` : '—'} sub={smallest ? smallest.label : 'needs an efficiency suite'} />
          </div>
          <Card title="Per model" sub="From the analysis efficiency block">
            <div className="table-wrap">
              <table className="data">
                <caption className="sr-only">Efficiency per model</caption>
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col" className="num">Gen tok/s</th>
                    <th scope="col" className="num">TTFT (s)</th>
                    <th scope="col" className="num">Peak VRAM (GB)</th>
                    <th scope="col">Fit</th>
                    <th scope="col" className="num">Tokens / correct</th>
                    <th scope="col" className="num">Runs</th>
                    <th scope="col">Engine</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.label}>
                      <td>
                        <code>{r.label}</code> {names[r.label] ?? ''}
                      </td>
                      <td className="num mono">{r.withheld ? 'withheld' : fmtFixed(r.genTokS, 1)}</td>
                      <td className="num mono">{fmtFixed(r.ttftS, 2)}</td>
                      <td className="num mono">{fmtFixed(r.peakVramGb, 1)}</td>
                      <td>
                        {r.offloadLayers === null && r.fitsVram === null ? (
                          <span className="t-secondary">—</span>
                        ) : (r.offloadLayers ?? 0) > 0 || r.fitsVram === false ? (
                          <StatusBadge status="warn" label={`Offload ${r.offloadLayers ?? '?'} layers`} />
                        ) : (
                          <StatusBadge status="pass" label="On GPU" />
                        )}
                      </td>
                      <td className="num mono">{fmtInt(r.tokensPerCorrect)}</td>
                      <td className="num mono">{fmtInt(r.runs)}</td>
                      <td>{r.engineLabel ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <div className="grid grid-2">
            <EfficiencyChart title="Generation speed" subtitle="median tok/s · S6" rows={rows} value={(r) => r.genTokS} unit="tok/s" />
            <EfficiencyChart title="Tokens per correct answer" subtitle="completion + reasoning tokens · passed tasks" rows={rows} value={(r) => r.tokensPerCorrect} unit="" reverse />
          </div>
        </>
      )}
    </>
  );
}

function EfficiencyChart({ title, subtitle, rows, value, unit, reverse = false }: { title: string; subtitle: string; rows: ReturnType<typeof analysisEfficiency>; value: (r: ReturnType<typeof analysisEfficiency>[number]) => number | null; unit: string; reverse?: boolean }) {
  const values = rows.map(value).filter((v): v is number => v !== null);
  const max = Math.max(...values, 1);
  return <Card title={title} sub={subtitle}>
    <div className="eff-chart" aria-label={title}>
      {rows.map((r) => {
        const n = value(r) ?? 0;
        return <div className="eff-chart-row" key={r.label}><span className="mono">{r.label}</span><span className={`eff-bar${reverse ? ' eff-bar-alt' : ''}`} style={{ width: `${(n / max) * 100}%` }} /><span className="mono">{fmtFixed(n, reverse ? 0 : 1)}{unit ? ` ${unit}` : ''}</span></div>;
      })}
    </div>
  </Card>;
}
