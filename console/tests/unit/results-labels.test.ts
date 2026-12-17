import { describe, expect, it } from 'vitest';
import { comparisonHref, LEADERBOARD_EXPORT_LABEL, resultsScoreScope, resultsToolbarControls } from '../../src/features/results/Results';

describe('Results score scope labels', () => {
  it('labels pooled data as pooled across public and private seed sets', () => {
    expect(resultsScoreScope(false, false)).toBe('pooled public + private seeds');
  });

  it('labels a selected run with its own seed set', () => {
    expect(resultsScoreScope(true, false)).toBe('public run seeds');
    expect(resultsScoreScope(true, true)).toBe('private run seeds');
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
