/**
 * Minimal YAML emitter for the client-rendered live preview (S04/S07). The preview is
 * built from current form state; the server parses and validates the submitted object.
 */
type Json = string | number | boolean | null | Json[] | { [k: string]: Json };

const PLAIN = /^[A-Za-z0-9_][A-Za-z0-9_./-]*$/;
const RESERVED = /^(true|false|null|yes|no|on|off|~|-?\d+(\.\d+)?)$/i;

function scalar(v: Json): string {
  if (v === null) return 'null';
  if (typeof v === 'boolean' || typeof v === 'number') return String(v);
  const s = String(v);
  if (s === '') return '""';
  if (PLAIN.test(s) && !RESERVED.test(s)) return s;
  return JSON.stringify(s);
}

function key(k: string): string {
  return PLAIN.test(k) && !RESERVED.test(k) ? k : JSON.stringify(k);
}

function isScalar(v: Json): boolean {
  return v === null || typeof v !== 'object';
}

function emit(v: Json, indent: number): string[] {
  const pad = '  '.repeat(indent);
  if (Array.isArray(v)) {
    if (v.length === 0) return [];
    if (v.every(isScalar)) return [`${pad}[${v.map(scalar).join(', ')}]`];
    const out: string[] = [];
    for (const item of v) {
      if (isScalar(item)) out.push(`${pad}- ${scalar(item)}`);
      else {
        const lines = emit(item, indent + 1);
        out.push(`${pad}- ${lines[0]?.trimStart() ?? '{}'}`, ...lines.slice(1));
      }
    }
    return out;
  }
  if (v !== null && typeof v === 'object') {
    const out: string[] = [];
    for (const [k, val] of Object.entries(v)) {
      if (isScalar(val)) out.push(`${pad}${key(k)}: ${scalar(val)}`);
      else if (Array.isArray(val)) {
        if (val.length === 0) out.push(`${pad}${key(k)}: []`);
        else if (val.every(isScalar)) out.push(`${pad}${key(k)}: [${val.map(scalar).join(', ')}]`);
        else out.push(`${pad}${key(k)}:`, ...emit(val, indent + 1));
      } else if (val && Object.keys(val).length === 0) out.push(`${pad}${key(k)}: {}`);
      else out.push(`${pad}${key(k)}:`, ...emit(val, indent + 1));
    }
    return out;
  }
  return [`${pad}${scalar(v)}`];
}

export function toYaml(v: unknown): string {
  return emit(JSON.parse(JSON.stringify(v ?? null)) as Json, 0).join('\n') + '\n';
}
