import { describe, expect, it } from 'vitest';
import { chartLinkLabel, PERSISTED_CHART_NOTE } from '../../src/features/common/ChartLinks';
import { chartModes, forestAxis, scoreDomain, scoreTicks, signedAxis, SUITE_SCORE_CAPTION, THINKING_UNPAIRED_NOTE } from '../../src/features/charts/Charts';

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

  it('keeps every scatter y tick distinct and inside the score domain', () => {
    // A narrow domain used to get a fixed min + 5 tick (95) above its top bound.
    expect(scoreTicks(scoreDomain([92]))).toEqual([90, 92, 94]);
    expect(scoreTicks([85, 98])).toEqual([85, 92, 98]);
    expect(scoreTicks([0, 100])).toEqual([0, 50, 100]);
    expect(scoreTicks([98, 99])).toEqual([98, 99]);
    for (const values of [[92], [87.0, 92.7, 95.4], [99.5, 100], [0, 0.4], [10, 90], []]) {
      const domain = scoreDomain(values);
      const ticks = scoreTicks(domain);
      expect(new Set(ticks).size).toBe(ticks.length);
      expect(ticks.length).toBeGreaterThanOrEqual(2);
      for (const t of ticks) {
        expect(t).toBeGreaterThanOrEqual(domain[0]);
        expect(t).toBeLessThanOrEqual(domain[1]);
      }
    }
  });

  it('pads a zero-width forest axis so differences map to finite positions', () => {
    for (const [lo, hi] of [[0, 0], [4, 4], [-8, -8]]) {
      const axis = forestAxis(lo, hi);
      expect(axis.max - axis.min).toBeGreaterThan(0);
      const pos = 70 + ((lo - axis.min) / (axis.max - axis.min)) * 154;
      expect(Number.isFinite(pos)).toBe(true);
      expect(axis.min).toBeLessThanOrEqual(lo);
      expect(axis.max).toBeGreaterThanOrEqual(hi);
    }
    expect(forestAxis(0, 0)).toEqual({ min: -4, max: 4, ticks: [-4, 0, 4] });
    // Non-degenerate extents keep the existing 4-point snapping.
    expect(forestAxis(-6.8, 1.4)).toEqual({ min: -8, max: 4, ticks: [-8, -4, 0, 4] });
  });
});

describe('persisted chart download labels', () => {
  it('names each download as a persisted analysis artifact while keeping the visible format first', () => {
    for (const format of ['PNG', 'SVG', '1080²']) {
      const label = chartLinkLabel(format);
      expect(label.startsWith(format)).toBe(true);
      expect(label).toContain('persisted analysis');
      expect(label).toMatch(/does not follow the current run or thinking-mode selection/);
      expect(label).not.toMatch(/pooled/);
    }
    expect(PERSISTED_CHART_NOTE).toContain('persisted analysis');
    expect(PERSISTED_CHART_NOTE).toMatch(/do not follow the run or thinking-mode selection/);
    // A persisted analysis may be run-specific, so no blanket pooled-across-runs claim.
    expect(PERSISTED_CHART_NOTE).not.toMatch(/pooled/);
  });
});

describe('thinking card disclosure', () => {
  it('describes an unpaired difference of mode means, not a matched effect', () => {
    expect(THINKING_UNPAIRED_NOTE).toContain('thinking-on suite mean minus the thinking-off suite mean');
    expect(THINKING_UNPAIRED_NOTE).toContain('not a matched-pair effect');
    expect(THINKING_UNPAIRED_NOTE).not.toMatch(/helps/);
  });
});
