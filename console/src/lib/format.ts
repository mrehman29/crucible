/** Number formatting rules from design/spec.md "Shared rules → Numbers". */

export const MINUS = '−';
export const EN_DASH = '–';

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

/** Score 0-100 with one decimal. Missing → em dash. */
export function fmtScore(v: unknown): string {
  return isNum(v) ? v.toFixed(1) : '—';
}

export type CI = readonly [number, number];

export function asCI(v: unknown): CI | null {
  if (Array.isArray(v) && v.length === 2 && isNum(v[0]) && isNum(v[1])) return [v[0], v[1]];
  if (v && typeof v === 'object') {
    const o = v as Record<string, unknown>;
    if (isNum(o.lo) && isNum(o.hi)) return [o.lo, o.hi];
    if (isNum(o.low) && isNum(o.high)) return [o.low, o.high];
  }
  return null;
}

/** `[lo–hi]` bracket form. */
export function fmtCIBracket(ci: CI | null, digits = 1): string {
  if (!ci) return '';
  return `[${fmtNum(ci[0], digits)}${EN_DASH}${fmtNum(ci[1], digits)}]`;
}

/** `lo–hi` plain range. */
export function fmtCIRange(ci: CI | null, digits = 1): string {
  if (!ci) return '—';
  return `${fmtNum(ci[0], digits)}${EN_DASH}${fmtNum(ci[1], digits)}`;
}

/** Signed CI for differences: `−2.1 to +2.5`. */
export function fmtCISigned(ci: CI | null, digits = 1): string {
  if (!ci) return '—';
  return `${fmtSigned(ci[0], digits)} to ${fmtSigned(ci[1], digits)}`;
}

function fmtNum(v: number, digits: number): string {
  const s = Math.abs(v).toFixed(digits);
  return v < 0 && Number(s) !== 0 ? `${MINUS}${s}` : s;
}

/** Signed difference: `+0.2`, `−5.0`, `0.0`. */
export function fmtSigned(v: unknown, digits = 1): string {
  if (!isNum(v)) return '—';
  const s = Math.abs(v).toFixed(digits);
  if (Number(s) === 0) return s;
  return v > 0 ? `+${s}` : `${MINUS}${s}`;
}

/** p value to three decimals; tiny values as `<0.001`. */
export function fmtP(v: unknown): string {
  if (!isNum(v)) return '—';
  if (v < 0.001) return '<0.001';
  return v.toFixed(3);
}

/**
 * Not significant when the CI includes 0 or the Holm-adjusted p is ≥ 0.05.
 * Returns null when neither is available (cannot decide; never invent a verdict).
 */
export function isNotSignificant(ci: CI | null, pHolm: unknown): boolean | null {
  const ciIncludesZero = ci ? ci[0] <= 0 && ci[1] >= 0 : null;
  const holmNs = isNum(pHolm) ? pHolm >= 0.05 : null;
  if (ciIncludesZero === null && holmNs === null) return null;
  return Boolean(ciIncludesZero) || Boolean(holmNs);
}

export function fmtInt(v: unknown): string {
  return isNum(v) ? Math.round(v).toLocaleString('en-US') : '—';
}

export function fmtFixed(v: unknown, digits = 1, unit = ''): string {
  return isNum(v) ? `${v.toFixed(digits)}${unit}` : '—';
}

export function fmtPercent(done: number, total: number): string {
  if (!total) return '0%';
  return `${Math.floor((100 * done) / total)}%`;
}

/** Seconds → `5 h 47 m`, `12 m 4 s`, `9.8 s`. */
export function fmtDuration(s: unknown): string {
  if (!isNum(s) || s < 0) return '—';
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} s`;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h} h ${m} m`;
  return `${m} m ${Math.floor(s % 60)} s`;
}

/** ISO timestamp → `MM-DD HH:MM` (UTC unless the string has no zone). */
export function fmtShortTime(iso: unknown): string {
  if (typeof iso !== 'string' || !iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (n: number) => String(n).padStart(2, '0');
  return `${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
}

export function fmtClock(iso: unknown): string {
  if (typeof iso !== 'string' || !iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const p = (n: number) => String(n).padStart(2, '0');
  return `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}`;
}

/**
 * Private seeds: show only the server-provided masked token. A seed value that is not
 * already a hash token is never shown for a private seed set.
 */
export function fmtSeed(seed: unknown, seedSet: string | undefined): string {
  if (seedSet === 'private') {
    if (typeof seed === 'string' && seed.startsWith('#')) return `${seed} (private, hashed)`;
    return 'private (masked)';
  }
  if (seed === null || seed === undefined || seed === '') return '—';
  return String(seed);
}

/** `chart_id_like_this` → `Chart id like this`. */
export function humanize(id: string): string {
  const s = id.replace(/[_-]+/g, ' ').trim();
  return s ? s[0].toUpperCase() + s.slice(1) : id;
}
