import { describe, expect, it } from 'vitest';
import { resultsScoreScope } from '../../src/features/results/Results';

describe('Results score scope labels', () => {
  it('labels pooled data as pooled across public and private seed sets', () => {
    expect(resultsScoreScope(false, false)).toBe('pooled public + private seeds');
  });

  it('labels a selected run with its own seed set', () => {
    expect(resultsScoreScope(true, false)).toBe('public run seeds');
    expect(resultsScoreScope(true, true)).toBe('private run seeds');
  });
});
