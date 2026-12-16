import { describe, expect, it } from 'vitest';
import { LEADERBOARD_EXPORT_LABEL, resultsScoreScope, resultsToolbarControls } from '../../src/features/results/Results';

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
});
