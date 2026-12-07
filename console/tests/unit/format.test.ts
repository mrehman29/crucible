import { describe, expect, it } from 'vitest';
import { asCI, fmtCIBracket, fmtCIRange, fmtCISigned, fmtDuration, fmtInt, fmtP, fmtPercent, fmtScore, fmtSeed, fmtShortTime, fmtSigned, humanize, isNotSignificant, MINUS } from '../../src/lib/format';

describe('number formatting (spec: Shared rules → Numbers)', () => {
  it('scores use one decimal, missing values an em dash', () => {
    expect(fmtScore(68.46)).toBe('68.5');
    expect(fmtScore(null)).toBe('—');
    expect(fmtScore(Number.NaN)).toBe('—');
  });
  it('CIs use an en dash and brackets', () => {
    expect(fmtCIBracket([66.2, 70.8])).toBe('[66.2–70.8]');
    expect(fmtCIRange([66.2, 70.8])).toBe('66.2–70.8');
    expect(fmtCIRange(null)).toBe('—');
    expect(fmtCIBracket(null)).toBe('');
  });
  it('signed differences use a true minus sign', () => {
    expect(fmtSigned(0.24)).toBe('+0.2');
    expect(fmtSigned(-5)).toBe(`${MINUS}5.0`);
    expect(fmtSigned(-0.01)).toBe('0.0');
    expect(fmtCISigned([-2.1, 2.5])).toBe(`${MINUS}2.1 to +2.5`);
  });
  it('p values: three decimals, tiny values as <0.001', () => {
    expect(fmtP(0.0412)).toBe('0.041');
    expect(fmtP(0.0004)).toBe('<0.001');
    expect(fmtP(undefined)).toBe('—');
  });
  it('accepts CI tuples and lo/hi objects', () => {
    expect(asCI([1, 2])).toEqual([1, 2]);
    expect(asCI({ lo: 1, hi: 2 })).toEqual([1, 2]);
    expect(asCI({ low: 1, high: 2 })).toEqual([1, 2]);
    expect(asCI([1])).toBeNull();
    expect(asCI('x')).toBeNull();
  });
  it('integers, percent, durations, timestamps', () => {
    expect(fmtInt(1234.4)).toBe('1,234');
    expect(fmtPercent(1, 3)).toBe('33%');
    expect(fmtPercent(0, 0)).toBe('0%');
    expect(fmtDuration(9.84)).toBe('9.8 s');
    expect(fmtDuration(724)).toBe('12 m 4 s');
    expect(fmtDuration(20820)).toBe('5 h 47 m');
    expect(fmtDuration(null)).toBe('—');
    expect(fmtShortTime('2026-03-04T05:06:00Z')).toBe('03-04 05:06');
  });
  it('humanizes chart ids', () => {
    expect(humanize('score_by_model')).toBe('Score by model');
  });
});

describe('significance rule (never invent a verdict)', () => {
  it('CI including 0 → not significant', () => expect(isNotSignificant([-1, 2], 0.01)).toBe(true));
  it('Holm p ≥ 0.05 → not significant', () => expect(isNotSignificant([1, 2], 0.2)).toBe(true));
  it('CI excludes 0 and Holm p < 0.05 → significant', () => expect(isNotSignificant([1, 2], 0.01)).toBe(false));
  it('nothing in payload → undecidable (null)', () => expect(isNotSignificant(null, undefined)).toBeNull());
});

describe('private seeds are never shown', () => {
  it('shows only the server hash token', () => {
    expect(fmtSeed('#a1b2', 'private')).toBe('#a1b2 (private, hashed)');
    expect(fmtSeed(12345, 'private')).toBe('private (masked)');
    expect(fmtSeed('12345', 'private')).not.toContain('12345');
  });
  it('shows public seeds as-is', () => {
    expect(fmtSeed(7, 'public')).toBe('7');
    expect(fmtSeed(undefined, 'public')).toBe('—');
  });
});
