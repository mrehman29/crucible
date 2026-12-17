import { pairedDifferencesCaption, SUITE_COMPARISON_DOWNLOAD } from '../../src/features/charts/Charts';
import { comparisonForestSub, rowVerdict } from '../../src/features/comparisons/Comparisons';
import { chartLinkLabel } from '../../src/features/common/ChartLinks';
import { REPORT_EXPORT_NOTE } from '../../src/features/reports/Reports';
import { describe, expect, it } from 'vitest';
import { analysisSeedSets, type Analysis } from '../../src/api/adapters';
import { comparisonHref, LEADERBOARD_EXPORT_LABEL, resultsScoreScope, resultsToolbarControls } from '../../src/features/results/Results';

describe('Results score scope labels', () => {
  it('labels pooled data with the seed sets the analysis actually covers', () => {
    expect(resultsScoreScope({ seedSets: ['public', 'private'] })).toBe('all runs pooled · public + private seed sets');
    // A pooled analysis of public runs only must not claim private seeds.
    expect(resultsScoreScope({ seedSets: ['public'] })).toBe('all runs pooled · public seed set');
    // Without seed-set metadata nothing is inferred from the missing run selector.
    expect(resultsScoreScope({ seedSets: null })).toBe('all runs pooled · all available seed sets');
    expect(resultsScoreScope({})).toBe('all runs pooled · all available seed sets');
  });

  it('labels a selected run with its own coverage', () => {
    expect(resultsScoreScope({ runId: 'r-pub', seedSets: ['public'] })).toBe('public seed set');
    expect(resultsScoreScope({ runId: 'r-priv', seedSets: ['private'] })).toBe('private seed set');
    // The analysis payload wins over the run list; the run list is only a fallback.
    expect(resultsScoreScope({ runId: 'r1', seedSets: ['public'], runSeedSet: 'private' })).toBe('public seed set');
    expect(resultsScoreScope({ runId: 'r1', seedSets: null, runSeedSet: 'private' })).toBe('private seed set');
    expect(resultsScoreScope({ runId: 'r1' })).toBe('all available seed sets');
  });

  it('reads and orders seed_sets from the analysis payload', () => {
    expect(analysisSeedSets({ seed_sets: ['private', 'public', 'public'] } as unknown as Analysis)).toEqual(['public', 'private']);
    expect(analysisSeedSets({ seed_sets: [] } as unknown as Analysis)).toBeNull();
    expect(analysisSeedSets({} as unknown as Analysis)).toBeNull();
  });

  it('hides thinking, tag and leaderboard-export controls in the private-records view', () => {
    expect(resultsToolbarControls(true)).toEqual({ thinking: false, tags: false, exportLeaderboard: false });
    expect(resultsToolbarControls(false)).toEqual({ thinking: true, tags: true, exportLeaderboard: true });
    // The accessible name keeps the visible text and states the exported scope.
    expect(LEADERBOARD_EXPORT_LABEL).toContain('Export CSV');
    expect(LEADERBOARD_EXPORT_LABEL).toContain('leaderboard');
  });

  it('opens a comparison under the run and thinking mode currently shown', () => {
    const href = comparisonHref('quant duel', 'C1', { runId: 'run-7', mode: 'off' });
    const [path, query] = href.split('?');
    expect(path).toBe('/comparisons/quant%20duel');
    const q = new URLSearchParams(query);
    expect(q.get('run')).toBe('run-7');
    expect(q.get('thinking')).toBe('off');
    expect(q.get('c')).toBe('C1');
    // Pooled latest analysis: no run parameter, mode still carried.
    const pooled = new URLSearchParams(comparisonHref('s', 'C2', { runId: undefined, mode: 'on' }).split('?')[1]);
    expect(pooled.has('run')).toBe(false);
    expect(pooled.get('thinking')).toBe('on');
    expect(comparisonHref('s', 'C3', {})).toBe('/comparisons/s?c=C3');
  });
});

describe('paired-difference captions', () => {
  it('describes CI-only rows without implying Holm evidence', () => {
    const c = pairedDifferencesCaption([{ pHolm: null }]);
    expect(c.sub).toContain('CI-only verdict');
    expect(c.foot).toContain('Filled = CI excludes 0 (CI-only).');
    expect(c.foot).toContain('persisted suite-comparison chart');
  });
  it('keeps the Holm rule for older overall rows', () => {
    const c = pairedDifferencesCaption([{ pHolm: 0.2 }]);
    expect(c.sub).toContain('Holm-adjusted verdict (older analysis)');
    expect(c.foot).toContain('Filled = CI excludes 0 and Holm p < 0.05');
    expect(c.foot).toContain('Holm p ≥ 0.05');
    expect(c.foot).not.toContain('(CI-only).');
    expect(pairedDifferencesCaption([{ pHolm: 0.01 }, { pHolm: null }]).sub).toContain('CI-only and Holm-adjusted rows');
  });
  it('labels the comparisons subtitle by the overall row it actually shows', () => {
    expect(comparisonForestSub({ pHolm: null })).toContain('Crucible Score row: CI only.');
    expect(comparisonForestSub({ pHolm: 0.3 })).toContain('(older analysis): same Holm rule');
    expect(comparisonForestSub(undefined)).not.toContain('Crucible Score');
  });
  it('names the persisted download as the suite-comparison chart', () => {
    expect(chartLinkLabel('PNG', SUITE_COMPARISON_DOWNLOAD)).toContain('suite-comparison chart');
    expect(chartLinkLabel('PNG')).toContain('persisted analysis chart');
  });
  it('states that the Markdown export carries no chart files', () => {
    expect(REPORT_EXPORT_NOTE).toMatch(/Markdown only/);
    // It points at the selected-report bundle, never at archiving the whole folder.
    expect(REPORT_EXPORT_NOTE).toContain('report bundle tool');
    expect(REPORT_EXPORT_NOTE).not.toMatch(/share the folder/);
  });
});

describe('Results error scope', () => {
  it('labels error counts as pooled when the view shows one of several thinking modes', async () => {
    const { errorsScope } = await import('../../src/features/results/Results');
    expect(errorsScope(['on', 'off'])).toEqual({
      pooled: true,
      note: 'Error counts pooled across thinking modes',
      csvColumn: 'errors_all_thinking_modes',
    });
    // One mode (or none): the pooled counts are that mode's counts; no label needed.
    for (const modes of [['off'], []]) {
      expect(errorsScope(modes)).toEqual({ pooled: false, note: null, csvColumn: 'errors' });
    }
  });
});

describe('comparison row verdicts', () => {
  const row = { metric: 's5_ifeval', diff: 2.0, ci: [1.0, 3.0] as [number, number], p: 0.001, pHolm: 0.004 };
  it('names the server direction when it agrees', () => {
    expect(rowVerdict({ ...row, verdict: 'a_higher', reason: null }, 'M1', 'M3')).toEqual({ status: 'pass', text: 'M1 better' });
  });
  it('never re-creates a winner the server withheld', () => {
    const v = rowVerdict({ ...row, verdict: 'no_significant_difference', reason: 'direction withheld: disagree' }, 'M1', 'M3');
    expect(v.status).toBe('inconclusive');
    expect(v.text).toContain('direction withheld');
    expect(v.title).toBe('direction withheld: disagree');
    expect(rowVerdict({ ...row, verdict: 'no_significant_difference', reason: null }, 'M1', 'M3').status).toBe('inconclusive');
  });
  it('keeps the conservative client gates for payloads without a verdict', () => {
    expect(rowVerdict({ ...row, verdict: null, reason: null }, 'M1', 'M3').text).toBe('M1 better');
    expect(rowVerdict({ ...row, ci: [-1, 3], verdict: null, reason: null }, 'M1', 'M3').status).toBe('inconclusive');
  });
});
