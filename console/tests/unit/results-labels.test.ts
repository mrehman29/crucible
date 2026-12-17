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
