import { Link, useParams } from 'react-router-dom';
import { call, client } from '../../api/client';
import { analysisEfficiency, analysisRows, analysisScope, scopeLabel, efficiencyCsvName, efficiencyScope, toStudy, type EfficiencyRow } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { useApi } from '../../lib/useApi';
import { Banner, Busy, Card, ErrorBanner, SkeletonCard, Stat, StateMessage, StatusBadge } from '../../components/ui';
import { Icon } from '../../components/Icon';
import { fmtFixed, fmtInt } from '../../lib/format';
import { downloadText, toCsv } from '../../lib/csv';
import { ModeSegment, RunSelect, useAnalysisQuery } from '../common/analysis';
import { seriesColor } from '../common/ScoreChart';
import { ChartLinks } from '../common/ChartLinks';
import { analysisCharts } from '../../api/adapters';

export function Efficiency() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Efficiency' }]);
  const { analysis, runId, mode, modes, set } = useAnalysisQuery(study);
  const detail = useApi((signal) => call(client.GET('/api/studies/{name}', { params: { path: { name: study } }, signal })), [study]);
  const a = analysis.data;
  const spec = detail.data ? toStudy(detail.data.study as Record<string, unknown> & { name: string }) : null;
  const hasEfficiencySuite = spec ? spec.suites.some((s) => /efficiency/.test(s)) : true;
  const rows = a ? analysisEfficiency(a, mode) : [];
  const scope = a ? efficiencyScope(a, mode) : 'all';
  const shell = useShellData();
  const modelRows = a ? analysisRows(a, mode) : [];
  const order = modelRows.map((r) => r.label);
  // Short name: the display name's base and the quant tag (e.g. "<base> · <quant>").
  const names = Object.fromEntries(
    modelRows.map((r) => {
      const reg = r.modelId ? shell.models?.find((x) => x.id === r.modelId) : undefined;
      const dn = r.displayName && r.displayName !== r.label ? r.displayName : reg?.display_name ?? r.modelId ?? '';
      const quant = (Object.keys(r.tags).length ? r.tags : ((reg?.tags ?? {}) as Record<string, string>)).quant;
      return [r.label, quant ? `${dn.split(' · ')[0]} · ${quant}` : dn.replace(/\s*\([^)]*\)$/, '')];
    }),
  );
  const offload = rows.filter((r) => (r.offloadLayers ?? 0) > 0);
  const withheld = rows.filter((r) => r.withheld);
  const engines = [...new Set(rows.map((r) => r.engineLabel).filter(Boolean))];

  const vramCap = Number((a?.efficiency as Record<string, Record<string, unknown>> | undefined)?.[rows[0]?.label ?? '']?.vram_total_gb) || null;
  const charts = a ? analysisCharts(a) : [];
  const toolbar = (
    <div className="row-between toolbar charts-toolbar">
      <div className="row toolbar-row">
        <RunSelect study={study} value={runId} onChange={(v) => set('run', v)} />
        <ModeSegment modes={modes} value={mode} onChange={(m) => set('thinking', m)} />
        {a ? (
          <span className="t-small t-secondary charts-note">
            Showing {a ? scopeLabel(analysisScope(a)) : 'scope not recorded'} · Mean throughput{engines.length ? ` · engine ${engines.join(' · ')}` : ''}
          </span>
        ) : null}
      </div>
      <button
        type="button"
        className="btn"
        disabled={!rows.length}
        onClick={() =>
          downloadText(
            // Named after the payload on screen, not the run newly selected in the URL.
            efficiencyCsvName(study, a ? analysisScope(a) : { kind: 'unrecorded' }, scope),
            toCsv([
              ['label', 'thinking', 'gen_tok_per_s', 'ttft_s', 'peak_vram_gb', 'offload_layers', 'tokens_per_correct', 'runs', 'engine_label'],
              ...rows.map((r) => [r.label, scope, r.genTokS, r.ttftS, r.peakVramGb, r.offloadLayers, r.tokensPerCorrect, r.runs, r.engineLabel]),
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

  const ranked = (k: 'genTokS' | 'ttftS' | 'peakVramGb' | 'tokensPerCorrect', dir: 1 | -1) =>
    rows.filter((r) => r[k] !== null).sort((p, q) => (q[k]! - p[k]!) * dir);
  const bySpeed = ranked('genTokS', 1);
  const byTtft = ranked('ttftS', -1);
  const byTokens = ranked('tokensPerCorrect', -1);
  const byVram = ranked('peakVramGb', 1);
  const rest = (xs: EfficiencyRow[], f: (r: EfficiencyRow) => string) => xs.slice(1).map((r) => `${r.label} ${f(r)}`).join(' · ');
  const slowest = bySpeed[bySpeed.length - 1];
  const peak = byVram[0];

  return (
    <>
      <h1 className="sr-only">Efficiency</h1>
      {toolbar}
      {analysis.error ? <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Efficiency refresh" /> : null}
      {!hasEfficiencySuite ? (
        <Banner tone="info" title="This study has no efficiency suite">
          Speed below comes from per-task timings of the quality suites. Peak VRAM, offload and controlled speed runs need an efficiency suite (for example s6_efficiency) in the study.
        </Banner>
      ) : null}
      {offload.map((r) => (
        <Banner key={r.label} tone="warning" title={`${r.label} did not fit in ${vramCap ?? '—'} GB VRAM`}>
          {r.offloadLayers} layers ran on CPU (offload). Its speed is lower than a full-GPU run would be. Compare speed with care; quality scores are unaffected.
        </Banner>
      ))}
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
            <Stat label="Fastest generation" value={bySpeed[0] ? `${bySpeed[0].label} · ${fmtFixed(bySpeed[0].genTokS, 1)} tok/s` : '—'} sub={bySpeed[0] && slowest && slowest !== bySpeed[0] ? `${(bySpeed[0].genTokS! / slowest.genTokS!).toFixed(2)}× ${slowest.label} (${fmtFixed(slowest.genTokS, 1)})` : 'not in payload'} />
            <Stat label="Lowest TTFT" value={byTtft[0] ? `${byTtft[0].label} · ${fmtFixed(byTtft[0].ttftS, 2)} s` : '—'} sub={byTtft.length ? rest(byTtft, (r) => fmtFixed(r.ttftS, 2)) : 'not in payload'} />
            <Stat label="Fewest tokens per correct" value={byTokens[0] ? `${byTokens[0].label} · ${fmtInt(byTokens[0].tokensPerCorrect)}` : '—'} sub={byTokens.length ? rest(byTokens, (r) => fmtInt(r.tokensPerCorrect)) : 'not in payload'} />
            <Stat label="Peak VRAM" value={peak ? `${peak.label} · ${fmtFixed(peak.peakVramGb, 1)} GB` : '—'} sub={peak ? `of ${vramCap ?? '—'} GB${(peak.offloadLayers ?? 0) > 0 ? ` · ${peak.offloadLayers} layers offloaded` : ''}` : hasEfficiencySuite ? 'no VRAM telemetry in this run' : 'needs an efficiency suite'} />
          </div>
          <Card title="Per model" sub={`GET /api/analysis/${study} → efficiency (proposed shape, see contract gaps)`}>
            <div className="table-wrap">
              <table className="data fixed rows-41">
                <caption className="sr-only">Efficiency per model</caption>
                <colgroup>
                  <col />
                  <col style={{ width: 100 }} />
                  <col style={{ width: 90 }} />
                  <col style={{ width: 120 }} />
                  <col style={{ width: 120 }} />
                  <col style={{ width: 100 }} />
                  <col style={{ width: 140 }} />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col" className="num">Gen tok/s</th>
                    <th scope="col" className="num">TTFT s</th>
                    <th scope="col" className="num">Peak VRAM GB</th>
                    <th scope="col" className="num">Offload layers</th>
                    <th scope="col">Fit</th>
                    <th scope="col" className="num">Tokens / correct</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.label}>
                      <td className="model-cell">
                        <code>{r.label}</code>
                        {names[r.label] ?? ''}
                      </td>
                      <td className="num mono">{fmtFixed(r.genTokS, 1)}</td>
                      <td className="num mono">{fmtFixed(r.ttftS, 2)}</td>
                      <td className="num mono">{fmtFixed(r.peakVramGb, 1)}</td>
                      <td className="num mono">{r.offloadLayers ?? '—'}</td>
                      <td>{r.offloadLayers === null ? '—' : r.offloadLayers > 0 ? <StatusBadge status="warning" tone="warning" icon="alert" label="Offload" /> : <StatusBadge status="pass" label="Fits" />}</td>
                      <td className="num mono">{fmtInt(r.tokensPerCorrect)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <div className="grid grid-2">
            <Card className="chart-wide" title="Generation speed" sub="mean tok/s · filtered records" actions={charts.find((c) => /speed/.test(c.id)) ? <ChartLinks study={study} id={charts.find((c) => /speed/.test(c.id))!.id} /> : undefined}>
              <HBars
                rows={rows.filter((r) => r.genTokS !== null).map((r) => ({ label: r.label, value: r.genTokS!, text: `${fmtFixed(r.genTokS, 1)}${(r.offloadLayers ?? 0) > 0 ? ' *' : ''}` }))}
                order={order}
                step={25}
              />
              <p className="t-small t-secondary" style={{ margin: 0 }}>
                {offload.map((r) => `* ${r.offloadLayers} layers on CPU`).join(' · ')}
                {engines.length === 1 ? `${offload.length ? ' · ' : ''}same engine for all ${rows.length === 3 ? 'three' : rows.length}` : ''}
              </p>
            </Card>
            <Card className="chart-wide" title="Tokens per correct answer" sub="completion + reasoning tokens ÷ passed tasks" actions={charts.find((c) => /token/.test(c.id)) ? <ChartLinks study={study} id={charts.find((c) => /token/.test(c.id))!.id} /> : undefined}>
              <HBars
                rows={byTokens.map((r) => ({ label: r.label, value: r.tokensPerCorrect!, text: fmtInt(r.tokensPerCorrect) }))}
                order={order}
                step={500}
              />
              <p className="t-small t-secondary" style={{ margin: 0 }}>
                Lower is better · thinking {mode ?? 'n/a'}
              </p>
            </Card>
          </div>
        </>
      )}
    </>
  );
}

/** Horizontal bars on a 4-interval axis from 0; series colors follow study label order. */
function HBars({ rows, order, step, width = 538 }: { rows: { label: string; value: number; text: string }[]; order: string[]; step: number; width?: number }) {
  const L = 30;
  const P = 400;
  const max = Math.max(4 * step, Math.ceil(Math.max(...rows.map((r) => r.value)) / step) * step);
  const x = (v: number) => L + (v / max) * P;
  const plotH = rows.length * 30;
  const ticks: number[] = [];
  for (let t = 0; t <= max; t += step) ticks.push(t);
  return (
    <svg className="chart-svg score-chart" viewBox={`0 0 ${width} ${plotH + 24}`} width={width} height={plotH + 24} role="img" aria-label={rows.map((r) => `${r.label} ${r.text}`).join(', ')}>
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
            <rect x={L} y={y} width={x(r.value) - L} height={14} fill={seriesColor(order, r.label)} rx={2} />
            <text x={L + P + 8} y={y + 11} className="value">
              {r.text}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
