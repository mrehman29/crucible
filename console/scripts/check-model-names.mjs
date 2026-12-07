#!/usr/bin/env node
// Model-name / study-label integrity check for the Console (same pattern as the Python CI step).
// Scans console/src and console/tests by default; pass directories to override.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, extname, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { MODEL_NAME_RE as PAT } from './name-pattern.mjs';

const root = fileURLToPath(new URL('..', import.meta.url));
const SKIP_EXT = new Set(['.png', '.jpg', '.woff', '.woff2', '.ico']);
const dirs = process.argv.slice(2).length ? process.argv.slice(2) : ['src', 'tests', 'scripts', 'index.html', 'README.md'];

const hits = [];
function walk(p) {
  let st;
  try {
    st = statSync(p);
  } catch {
    return;
  }
  if (st.isDirectory()) {
    const base = p.split(/[\\/]/).pop();
    if (['node_modules', '.workspace', '__diff__', 'test-results', 'playwright-report'].includes(base)) return;
    for (const f of readdirSync(p)) walk(join(p, f));
    return;
  }
  if (SKIP_EXT.has(extname(p))) return;
  if (p.endsWith('name-pattern.mjs')) return; // the pattern itself
  readFileSync(p, 'utf8')
    .split('\n')
    .forEach((line, i) => {
      if (PAT.test(line)) hits.push(`${relative(root, p)}:${i + 1}: ${line.trim().slice(0, 160)}`);
    });
}
for (const d of dirs) walk(join(root, d));
if (hits.length) {
  console.error(hits.join('\n'));
  console.error(`\nModel-name integrity check FAILED: ${hits.length} hit(s).`);
  process.exit(1);
}
console.log(`Model-name integrity check passed (${dirs.join(', ')}).`);
