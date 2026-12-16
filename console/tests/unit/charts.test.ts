import { describe, expect, it } from 'vitest';
import { chartModes, scoreDomain, signedAxis, SUITE_SCORE_CAPTION } from '../../src/features/charts/Charts';

describe('analysis chart scales', () => {
  it('offers explicit modes only and describes partial-credit mean scores accurately', () => {
    expect(chartModes(['on', 'off'])).toEqual(['on', 'off']);
    expect(chartModes(['off'])).toEqual(['off']);
    expect(SUITE_SCORE_CAPTION).toContain('Mean task score');
    expect(SUITE_SCORE_CAPTION).toContain('partial credit');
  });
  it('keeps the observed thinking deltas, including negative effects, inside a symmetric axis', () => {
    const axis = signedAxis([-12.3, -6.82, 11.75]);
    expect(axis.domain).toEqual([-15, 15]);
    expect(axis.ticks).toEqual([-15, -10, -5, 0, 5, 10, 15]);
    expect(axis.domain[0]).toBeLessThanOrEqual(-12.3);
    expect(axis.domain[1]).toBeGreaterThanOrEqual(11.75);
  });

  it('includes every quality point in the speed-versus-quality axis', () => {
    const domain = scoreDomain([87.0, 92.7, 95.4]);
    expect(domain).toEqual([85, 98]);
    expect(domain[0]).toBeLessThanOrEqual(87.0);
    expect(domain[1]).toBeGreaterThanOrEqual(95.4);
  });

  it('provides usable axes for empty and single-value data', () => {
    expect(signedAxis([])).toEqual({ domain: [-5, 5], ticks: [-5, 0, 5] });
    expect(scoreDomain([])).toEqual([0, 100]);
    expect(scoreDomain([92])).toEqual([90, 94]);
  });
});
