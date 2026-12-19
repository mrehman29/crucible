import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { analysisCharts, analysisComparisons, analysisErrors, analysisRows, analysisScope, analysisSeedSets, isStub, modelTags, overallRow, scopeLabel, scopeRunId, scopeToken, type DisplayedScope, type ModelRow } from '../../api/adapters';
import { usePageMeta, useShellData } from '../../app/shellData';
import { Banner, Busy, Card, ErrorBanner, Segment, SkeletonCard, StateMessage, StatusBadge, TabPanel, Tabs } from '../../components/ui';
import { call, client } from '../../api/client';
import { useApi } from '../../lib/useApi';
import { Icon } from '../../components/Icon';
import { fmtCIBracket, fmtCIRange, fmtFixed, fmtInt, fmtScore, fmtSigned, fmtCISigned, isNotSignificant } from '../../lib/format';
import { toCsv, downloadText } from '../../lib/csv';
import { ModeSegment, RunSelect, TagFilters, matchesTags, useAnalysisQuery, useStudyRuns } from '../common/analysis';
import { ScoreChart, SuiteChart } from '../common/ScoreChart';
import { ChartLinks } from '../common/ChartLinks';

type Tab = 'leaderboard' | 'suites' | 'errors';

/**
 * The analysis reports error counts pooled over every thinking mode. When the study has more
 * than one mode, the view shows one of them, so the error counts are labelled as pooled
 * instead of reading as the selected mode's errors.
 */
export function errorsScope(modes: readonly string[]): { pooled: boolean; note: string | null; csvColumn: string } {
  const pooled = modes.length > 1;
  return {
    pooled,
    note: pooled ? 'Error counts pooled across thinking modes' : null,
    csvColumn: pooled ? 'errors_all_thinking_modes' : 'errors',
  };
}

/**
 * Run and seed-set coverage of the scores shown, from the displayed payload: its recorded
 * scope and `seed_sets`, else (run scope only) that run's own seed set. Never the run newly
 * selected in the URL (its refetch may be pending or have failed) and never the run that
 * supplied the data. A payload without a recorded scope reads "scope not recorded".
 */
export function resultsScoreScope(scope: { scope: DisplayedScope; seedSets?: string[] | null; runSeedSet?: string | null }): string {
  const run = scopeRunId(scope.scope);
  const sets = scope.seedSets?.length ? scope.seedSets : run && scope.runSeedSet ? [scope.runSeedSet] : [];
  const setText = sets.length ? `${sets.join(' + ')} seed set${sets.length > 1 ? 's' : ''}` : 'all available seed sets';
  // A run scope's id is shown by the chart source line.
  return run ? setText : `${scopeLabel(scope.scope)} · ${setText}`;
}

/**
 * Leaderboard CSV header. A suite may be named like a fixed column (for example
 * `crucible_score`): that suite's columns then use the qualified form `suite:<id>`,
 * `suite:<id>:ci_lo`, ... so no header repeats and the overall score column keeps its name.
 * If plain suite columns still collide with each other (`x_n` beside `x`'s n column), every
 * suite uses the qualified form, which cannot collide (suite ids contain no colon).
 */
export function leaderboardCsvHead(suites: string[], errColumn: string): string[] {
  const fixed = ['label', 'model_id', 'display_name', 'crucible_score', 'ci_lo', 'ci_hi'];
  const tail = ['tok_per_s', errColumn];
  const reserved = new Set([...fixed, ...tail]);
  const plain = (s: string) => [s, `${s}_ci_lo`, `${s}_ci_hi`, `${s}_n`];
  const qualified = (s: string) => [`suite:${s}`, `suite:${s}:ci_lo`, `suite:${s}:ci_hi`, `suite:${s}:n`];
  const build = (all: boolean) => [
    ...fixed,
    ...suites.flatMap((s) => (all || plain(s).some((c) => reserved.has(c)) ? qualified(s) : plain(s))),
    ...tail,
  ];
  const head = build(false);
  return new Set(head).size === head.length ? head : build(true);
}

/** Whether the displayed evidence is private-seed only: its payload seed sets, else its run's. */
export function displayedPrivate(seedSets: string[] | null, runSeedSet: string | null | undefined): boolean {
  return seedSets?.length ? seedSets.every((s) => s === 'private') : runSeedSet === 'private';
}

/**
 * Toolbar controls that apply to the selected data view. The private-records view lists
 * hashed-seed records straight from /api/results, which ignores the thinking-mode and tag
 * filters and has no leaderboard to export, so those controls are hidden there.
 */
/** Accessible name and tooltip for the CSV button; it exports only the leaderboard table. */
export const LEADERBOARD_EXPORT_LABEL = 'Export CSV (leaderboard table)';

export function resultsToolbarControls(privateRecords: boolean): { thinking: boolean; tags: boolean; exportLeaderboard: boolean } {
  return { thinking: !privateRecords, tags: !privateRecords, exportLeaderboard: !privateRecords };
}

/**
 * Link from a Results callout to one comparison. It carries the run and the thinking mode the
 * callout was computed under, so Comparisons opens the same scope instead of its defaults.
 */
export function comparisonHref(study: string, comparisonId: string, scope: { runId?: string | null; mode?: string | null }): string {
  const q = new URLSearchParams();
  if (scope.runId) q.set('run', scope.runId);
  if (scope.mode) q.set('thinking', scope.mode);
  q.set('c', comparisonId);
  return `/comparisons/${encodeURIComponent(study)}?${q.toString()}`;
}

export function Results() {
  const { study = '' } = useParams();
  usePageMeta([{ label: study, to: `/studies/${encodeURIComponent(study)}/edit` }, { label: 'Results' }]);
  const shell = useShellData();
  const { analysis, runId, mode, modes, seedSet, tagFilters, set } = useAnalysisQuery(study);
  const runs = useStudyRuns(study);
  const [tab, setTab] = useState<Tab>('leaderboard');
  const a = analysis.data;

  const allRows = useMemo(() => (a ? analysisRows(a, mode) : []), [a, mode]);
  // Tags: from the analysis payload when present, otherwise from GET /api/models by model id.
  const rows: (ModelRow & { tagsResolved: Record<string, string> })[] = useMemo(
    () =>
      allRows.map((r) => {
        const m = r.modelId ? shell.models?.find((x) => x.id === r.modelId) : undefined;
        return { ...r, tagsResolved: Object.keys(r.tags).length ? r.tags : m ? modelTags(m) : {}, displayName: r.displayName ?? m?.display_name ?? null };
      }),
    [allRows, shell.models],
  );
  const order = rows.map((r) => r.label);
  const shown = rows.filter((r) => matchesTags(r.tagsResolved, tagFilters)).sort((x, y) => (y.crucible.score ?? -1) - (x.crucible.score ?? -1));
  const suites = useMemo(() => [...new Set(rows.flatMap((r) => Object.keys(r.suites)))], [rows]);
  const errs = a ? analysisErrors(a) : { byModel: null, totals: {} };
  const errScope = errorsScope(modes);
  const comps = a ? analysisComparisons(a, mode) : [];
  const charts = a ? analysisCharts(a) : [];
  const scoreChart = charts.find((c) => /score/.test(c.id));
  // Everything below describes the payload on screen, which may still be the previous one
  // while a newly selected run loads (or after that request failed).
  const shownScope: DisplayedScope = a ? analysisScope(a) : { kind: 'unrecorded' };
  const shownRunId = scopeRunId(shownScope);
  const shownRun = shownRunId ? runs.find((r) => r.run_id === shownRunId) : undefined;
  const seedSets = a ? analysisSeedSets(a) : null;
  const privateView = seedSet === 'private' || (a ? displayedPrivate(seedSets, shownRun?.seed_set) : false);
  const nsComp = comps.find((c) => {
    const row = overallRow(c);
    return row && isNotSignificant(row.ci, row.pHolm) === true;
  });
  const overlapping = !nsComp && shown.some((r, i) => {
    const n = shown[i + 1];
    return n && r.crucible.ci && n.crucible.ci && r.crucible.ci[0] <= n.crucible.ci[1];
  });

  const studyItem = shell.studies?.find((x) => x.name === study) as Record<string, unknown> | undefined;
  const scoreScope = resultsScoreScope({ scope: shownScope, seedSets, runSeedSet: shownRun?.seed_set ?? null });
  const graded = rows[0] ? Object.values(rows[0].suites).reduce((p, q) => p + (q?.n ?? 0), 0) : 0;
  // More than three models: the wide layout (tags column, grouped suite chart, no per-suite table).
  const wide = rows.length > 3;
  const hasTokS = shown.some((r) => r.tokS !== null && r.tokS !== undefined);
  const families = new Set(rows.map((r) => r.tagsResolved.family).filter(Boolean)).size;
  const suiteChart = charts.find((c) => /suite/.test(c.id));
  const leaderSub = a && isStub(a)
    ? `Crucible Score · thinking ${mode ?? 'n/a'} · ${scopeLabel(shownScope)} · ${shown.length} of ${rows.length} models`
    : [
        wide ? `${study} · ${rows.length} models from ${families} families` : `Crucible Score = mean of ${suiteRanges(suites)} (${studyItem?.weights ? 'study weights' : 'default weights'})`,
        `thinking ${mode ?? 'n/a'}${modes.length === 1 ? ' (study setting)' : ''}`,
        scoreScope,
        graded ? `${fmtInt(graded)} graded tasks per model` : null,
        '95% bootstrap CI',
      ].filter(Boolean).join(' · ');

  const exportCsv = () => {
    const head = leaderboardCsvHead(suites, errScope.csvColumn);
    const body = shown.map((r) => [
      r.label,
      r.modelId,
      r.displayName,
      r.crucible.score,
      r.crucible.ci?.[0],
      r.crucible.ci?.[1],
      ...suites.flatMap((s) => [r.suites[s]?.score, r.suites[s]?.ci?.[0], r.suites[s]?.ci?.[1], r.suites[s]?.n]),
      r.tokS,
      errs.byModel ? Object.values(errs.byModel[r.label] ?? {}).reduce((p, q) => p + q, 0) : '',
    ]);
    downloadText(`${study}-${scopeToken(shownScope)}-${mode ?? 'all'}-leaderboard.csv`, toCsv([head, ...body]));
  };

  const controls = resultsToolbarControls(seedSet === 'private');
  const toolbar = (
    <div className="row-between toolbar">
      <div className="row toolbar-row">
        <RunSelect study={study} value={runId} onChange={(v) => set('run', v)} />
        {controls.thinking ? <ModeSegment modes={modes} value={mode} onChange={(m) => set('thinking', m)} /> : null}
        <Segment
          label="data view"
          options={[
            // The label names the evidence on screen; before any payload, the request.
            { id: 'public', label: (a ? shownScope.kind === 'run' : Boolean(runId)) ? 'run scores' : 'pooled scores' },
            { id: 'private', label: 'private records' },
          ]}
          value={seedSet === 'private' ? 'private' : 'public'}
          onChange={(v) => set('seed', v === 'public' ? null : v)}
        />
        {controls.tags ? <TagFilters compact tagRows={rows.map((r) => r.tagsResolved)} value={tagFilters} onChange={(k, v) => set(`tag.${k}`, v)} /> : null}
      </div>
      {controls.exportLeaderboard ? (
        <button type="button" className="btn" onClick={exportCsv} disabled={!shown.length} aria-label={LEADERBOARD_EXPORT_LABEL} title={LEADERBOARD_EXPORT_LABEL}>
          <Icon name="download" /> Export CSV
        </button>
      ) : null}
    </div>
  );

  if (analysis.error && !a) {
    return (
      <>
        <h1 className="sr-only">Results</h1>
        {toolbar}
        <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Analysis" />
      </>
    );
  }
  if (!a) {
    return (
      <Busy busy={analysis.slow} label="results">
        <h1 className="sr-only">Results</h1>
        {analysis.slow ? (
          <div className="grid" data-testid="results-skeleton">
            {toolbar}
            <SkeletonCard rows={4} />
            <div className="grid grid-2">
              <SkeletonCard rows={4} />
              <SkeletonCard rows={4} />
            </div>
          </div>
        ) : null}
      </Busy>
    );
  }

  const total = typeof (a as Record<string, unknown>).total_results === 'number' ? ((a as Record<string, unknown>).total_results as number) : null;
  if (!rows.length || total === 0) {
    return (
      <>
        <h1 className="sr-only">Results</h1>
        {toolbar}
        <section className="card">
          <StateMessage icon="table" title="No finished results for this study" action={<Link className="btn btn-primary" to={`/runs/new?study=${encodeURIComponent(study)}`}><Icon name="play" /> Open run launcher</Link>}>
            Results appear when a run of {study} has graded tasks.
          </StateMessage>
        </section>
      </>
    );
  }

  if (seedSet === 'private') return <><h1 className="sr-only">Results</h1>{toolbar}<PrivateRecords study={study} runId={runId} privateEnv={(studyItem?.seeds as Record<string, unknown> | undefined)?.private_env as string | undefined} /></>;

  return (
    <>
      <h1 className="sr-only">Results</h1>
      {toolbar}
      {analysis.error ? <ErrorBanner error={analysis.error} onRetry={analysis.reload} what="Analysis refresh" /> : null}
      {isStub(a) ? (
        <Banner tone="info" title="Summary analysis (no confidence intervals yet)">
          The service returned its built-in summary (stub: true): scores are 100 × mean task score with no bootstrap CIs or paired statistics. CI columns show “—” until the analysis engine provides them.
        </Banner>
      ) : null}
      {privateView ? (
        <Banner tone="info" title="Private seed set">
          Scores are shown; seeds appear only as hashes and prompts/answers stay masked (never requested).
        </Banner>
      ) : null}
      <Tabs<Tab>
        label="Results views"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'leaderboard', label: 'Leaderboard' },
          { id: 'suites', label: 'Per suite' },
          { id: 'errors', label: 'Errors' },
        ]}
      />
      {tab === 'leaderboard' ? (
        <TabPanel id="leaderboard">
          <Card title="Leaderboard" sub={leaderSub}>
            <div className="table-wrap">
              <table className="data fixed leaderboard">
                <caption className="sr-only">Leaderboard</caption>
                <colgroup>
                  <col />
                  {wide ? <col style={{ width: 170 }} /> : null}
                  <col style={{ width: 110 }} />
                  {suites.map((s) => <col key={s} style={{ width: wide ? 66 : 62 }} />)}
                  {hasTokS ? <col style={{ width: 84 }} /> : null}
                  {errs.byModel ? <col style={{ width: 70 }} /> : null}
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    {wide ? <th scope="col">Tags</th> : null}
                    <th scope="col" className="num">
                      Score · CI
                    </th>
                    {suites.map((s) => (
                      <th key={s} scope="col" className="num" title={s}>
                        {suiteCode(s)}
                      </th>
                    ))}
                    {hasTokS ? (
                      <th scope="col" className="num">
                        Gen tok/s mean
                      </th>
                    ) : null}
                    {errs.byModel ? (
                      <th scope="col" className="num" title={errScope.note ?? undefined}>
                        Errors
                        {errScope.note ? <span className="sr-only"> ({errScope.note})</span> : null}
                      </th>
                    ) : null}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.label}>
                      <td className="model-cell">
                        <code>{r.label}</code>
                        {r.displayName && r.displayName !== r.label ? shortName(r.displayName) : <span className="model-id">{r.modelId ?? ''}</span>}
                      </td>
                      {wide ? (
                        <td>
                          <span className="cell-tags">
                            {['family', 'arch'].filter((k) => r.tagsResolved[k]).map((k) => (
                              <span key={k} className="tag">
                                {r.tagsResolved[k]}
                              </span>
                            ))}
                          </span>
                        </td>
                      ) : null}
                      <td className="score-cell">
                        <strong>{fmtScore(r.crucible.score)}</strong>
                        <span className="mono">{fmtCIRange(r.crucible.ci)}</span>
                      </td>
                      {suites.map((s) => (
                        <td key={s} className="num mono-cell">
                          {fmtScore(r.suites[s]?.score)}
                        </td>
                      ))}
                      {hasTokS ? <td className="num mono-cell">{fmtFixed(r.tokS, 1)}</td> : null}
                      {errs.byModel ? <td className="num mono-cell">{fmtInt(errorTotal(errs.byModel[r.label]))}</td> : null}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {nsComp ? (
              <Banner
                tone="info"
                title="Overlapping intervals"
                action={
                  <Link className="btn" to={comparisonHref(study, nsComp.id, { runId: shownRunId, mode })}>
                    Open {nsComp.id}
                  </Link>
                }
              >
                {(() => {
                  const row = overallRow(nsComp)!;
                  const holm = comps
                    .filter((c) => c !== nsComp)
                    .map((c) => ({ c, r: overallRow(c) }))
                    .filter(({ r }) => r && r.p !== null && r.p < 0.05 && r.pHolm !== null && r.pHolm >= 0.05)
                    .map(({ c, r }) => ` ${c.a} vs ${c.b}: ${fmtSigned(r!.diff)} (${fmtCIRange(r!.ci).replace('–', ' to ')}), not significant after Holm correction.`)
                    .join('');
                  return `${nsComp.a} vs ${nsComp.b}: ${fmtSigned(row.diff)} points, 95% CI ${fmtCISigned(row.ci)} → no significant difference.${holm}${holm ? ' See Comparisons.' : ''}`;
                })()}
              </Banner>
            ) : overlapping && !wide ? (
              <Banner tone="info" title="Overlapping intervals">
                Adjacent models have overlapping CIs; see Comparisons for paired tests.
              </Banner>
            ) : null}
          </Card>
          <div className={`grid ${wide ? 'grid-charts-wide' : 'grid-chart-errors'}`}>
            <Card
              title="Crucible Score by model"
              sub={`thinking ${mode ?? 'n/a'} · ${scoreScope} · 95% CI`}
              actions={scoreChart ? <ChartLinks study={study} id={scoreChart.id} /> : undefined}
            >
              <ScoreChart rows={shown} order={order} legend={rows} width={wide ? 486 : 426} compact={wide} source={`Source: /api/analysis/${study} · ${scopeLabel(shownScope)}${scoreChart ? '' : ' · no engine-rendered score chart is available for export'}`} />
            </Card>
            {wide && !errs.byModel ? (
              <Card
                title="Score per suite"
                sub={`${shown.length} series · bars in study label order ${order[0]}→${order[order.length - 1]} · same palette up to 8 models`}
                actions={suiteChart ? <ChartLinks study={study} id={suiteChart.id} /> : undefined}
              >
                <SuiteChart rows={rows.filter((r) => shown.includes(r))} suites={suites} order={order} />
              </Card>
            ) : (
              <ErrorsCard rows={rows.filter((r) => shown.includes(r))} errs={errs} scopeNote={errScope.note} />
            )}
          </div>
          {wide ? (
            <Banner tone="info" title={`Layout scales from 2 to 8 models`}>
              Tables keep one row per model; charts use series 1–8 in label order. Above 8 models the study validator refuses the study (proposed limit — see contract gaps).
            </Banner>
          ) : (
            <SuitesCard rows={rows.filter((r) => shown.includes(r))} suites={suites} mode={mode} />
          )}
        </TabPanel>
      ) : null}
      {tab === 'suites' ? (
        <TabPanel id="suites">
          <SuitesCard rows={rows.filter((r) => shown.includes(r))} suites={suites} mode={mode} />
        </TabPanel>
      ) : null}
      {tab === 'errors' ? (
        <TabPanel id="errors">
          <ErrorsCard rows={shown} errs={errs} study={study} runId={shownRunId} scopeNote={errScope.note} />
        </TabPanel>
      ) : null}
    </>
  );
}

/** ST09: private seed set. Records list hashed seeds only; prompt/answer content is never requested. */
function PrivateRecords({ study, runId, privateEnv }: { study: string; runId?: string; privateEnv?: string }) {
  const res = useApi(
    (signal) => call(client.GET('/api/results', { params: { query: { study, seed_set: 'private', run_id: runId, cursor: 0, limit: 50 } as never }, signal })),
    [study, runId],
  );
  const items = (res.data?.items ?? []) as Record<string, unknown>[];
  const first = items[0];
  const firstRun = (first?.run_id as string | undefined) ?? runId;
  return (
    <>
      <h1 className="sr-only">Results</h1>
      <Banner tone="info" title="Private seed set">
        Scores are shown. Prompts, answers and seed values from {privateEnv ?? 'the private seed file'} (env) · values hidden never leave this machine. Seeds show as a keyed hash.
      </Banner>
      <Card title="Records · seed set private" sub={`GET /api/results?study=${study}&seed_set=private (proposed filter)`}>
        {res.error ? <ErrorBanner error={res.error} onRetry={res.reload} what="Records" /> : null}
        <div className="table-wrap">
          <table className="data fixed">
            <caption className="sr-only">Private seed records</caption>
            <colgroup>
              <col style={{ width: 220 }} />
              <col style={{ width: 160 }} />
              <col style={{ width: 120 }} />
              <col />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Task</th>
                <th scope="col">Seed (hashed)</th>
                <th scope="col">Result</th>
                <th scope="col">Content</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r, i) => (
                <tr key={String(r.output_ref ?? i)} className="private-row">
                  <td className="mono">{String(r.task_id ?? '')}</td>
                  <td className="mono">{typeof r.seed === 'string' ? r.seed : 'hashed'}</td>
                  <td>
                    <StatusBadge status={r.passed ? 'passed' : 'failed'} />
                  </td>
                  <td>
                    <span className="masked-note">
                      <Icon name="eyeOff" /> Prompt and answer hidden
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {first ? (
        <Card title={`Output inspector · ${String(first.task_id ?? '')}`}>
          <StateMessage icon="eyeOff" title="Content hidden for private seeds" tone="warning" align="start">
            Open the files on this machine if you need to read them: outputs/{firstRun ?? ''}/. The Console will not render them.
          </StateMessage>
        </Card>
      ) : null}
    </>
  );
}

const META_ERRORS = ['total', 'failures', 'tasks'];
function errorTotal(m: Record<string, number> | undefined): number {
  if (!m) return 0;
  return typeof m.total === 'number' ? m.total : Object.entries(m).filter(([k]) => !META_ERRORS.includes(k)).reduce((p, [, q]) => p + q, 0);
}
/** `s1_coding` → `S1`. */
function suiteCode(s: string): string {
  return (s.split('_')[0] ?? s).toUpperCase();
}
/** `S1–S5, S7` from suite ids; runs of consecutive numbers collapse to a range. */
function suiteRanges(suites: string[]): string {
  const nums = suites.map((s) => Number(/^s(\d+)/.exec(s)?.[1])).filter((n) => Number.isFinite(n)).sort((x, y) => x - y);
  if (!nums.length) return suites.join(', ');
  const parts: string[] = [];
  for (let i = 0; i < nums.length; ) {
    let j = i;
    while (j + 1 < nums.length && nums[j + 1] === nums[j] + 1) j++;
    parts.push(j > i ? `S${nums[i]}–S${nums[j]}` : `S${nums[i]}`);
    i = j + 1;
  }
  return parts.join(', ');
}
/** Display name without a trailing source note such as “(official)”. */
function shortName(n: string): string {
  return n.replace(/\s*\([^)]*\)$/, '');
}

function SuitesCard({ rows, suites, mode }: { rows: ModelRow[]; suites: string[]; mode: string | null }) {
  return (
    <Card title="Per suite" sub={`Score (0–100) with 95% CI · thinking ${mode ?? 'n/a'} · n = tasks per model`}>
      {suites.length === 0 ? (
        <p className="t-secondary" style={{ margin: 0 }}>
          The analysis payload has no per-suite scores for this selection.
        </p>
      ) : (
        <div className="table-wrap">
          <table className="data">
            <caption className="sr-only">Per-suite scores</caption>
            <thead>
              <tr>
                <th scope="col">Suite</th>
                <th scope="col" className="num">
                  n
                </th>
                {rows.map((r) => (
                  <th key={r.label} scope="col" className="num">
                    {r.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {suites.map((s) => (
                <tr key={s}>
                  <td className="mono-cell">{s}</td>
                  <td className="num mono-cell">{fmtInt(rows.map((r) => r.suites[s]?.n).find((n) => n !== null && n !== undefined))}</td>
                  {rows.map((r) => (
                    <td key={r.label} className="num mono-cell">
                      {fmtScore(r.suites[s]?.score)} {fmtCIBracket(r.suites[s]?.ci ?? null)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function ErrorsCard({
  rows,
  errs,
  study,
  runId,
  scopeNote,
}: {
  rows: ModelRow[];
  errs: { byModel: Record<string, Record<string, number>> | null; totals: Record<string, number> };
  study?: string;
  runId?: string;
  scopeNote?: string | null;
}) {
  const types = Object.keys(errs.totals).filter((t) => !['failures', 'tasks'].includes(t));
  const tasks = errs.byModel ? Object.values(errs.byModel).map((m) => m.tasks).find((n) => typeof n === 'number') : undefined;
  return (
    <Card
      title="Error breakdown"
      sub={`Errors score 0 and are counted here, not hidden${tasks ? ` · of ${fmtInt(tasks)} tasks per model` : ''}${scopeNote ? ` · ${scopeNote.replace(/^Error counts /, '')}` : ''}`}
    >
      {types.length === 0 ? (
        <p className="t-secondary" style={{ margin: 0 }}>
          No errors recorded.
        </p>
      ) : (
        <div className="table-wrap">
          <table className="data fixed">
            <caption className="sr-only">Errors by type</caption>
            <colgroup>
              <col />
              {(errs.byModel ? rows : [null]).map((r, i) => <col key={r?.label ?? i} style={{ width: 70 }} />)}
              {study ? <col style={{ width: 70 }} /> : null}
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Error</th>
                {errs.byModel ? (
                  rows.map((r) => (
                    <th key={r.label} scope="col" className="num">
                      {r.label}
                    </th>
                  ))
                ) : (
                  <th scope="col" className="num">
                    All models
                  </th>
                )}
                {study ? (
                  <th scope="col">
                    <span className="sr-only">Inspect</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {types.map((t) => (
                <tr key={t}>
                  <td className="mono-cell">{t}</td>
                  {errs.byModel ? (
                    rows.map((r) => (
                      <td key={r.label} className="num mono-cell">
                        {fmtInt(errs.byModel![r.label]?.[t] ?? 0)}
                      </td>
                    ))
                  ) : (
                    <td className="num mono-cell">{fmtInt(errs.totals[t])}</td>
                  )}
                  {study ? (
                    <td>
                      <Link to={`/inspect?study=${encodeURIComponent(study)}${runId ? `&run=${encodeURIComponent(runId)}` : ''}&error=${encodeURIComponent(t)}`}>View</Link>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
