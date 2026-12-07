#!/usr/bin/env node
// Copies console/dist into crucible/console_dist (served by `crucible ui` from the wheel; no Node needed).
// Refuses to copy assets containing secrets-like strings or model names.
import { cpSync, existsSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { MODEL_NAME_RE } from './name-pattern.mjs';

const root = fileURLToPath(new URL('..', import.meta.url));
const src = join(root, 'dist');
const dst = join(root, '../crucible/console_dist');
if (!existsSync(join(src, 'index.html'))) {
  console.error('console/dist/index.html missing: run npm run build first');
  process.exit(1);
}
const BAD = [
  MODEL_NAME_RE,
  /sk-[A-Za-z0-9]{20,}/,
  /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
  /ghp_[A-Za-z0-9]{30,}/,
];
const files = [];
const walk = (p) => (statSync(p).isDirectory() ? readdirSync(p).forEach((f) => walk(join(p, f))) : files.push(p));
walk(src);
for (const f of files) {
  if (/\.(woff2?|png|ico)$/.test(f)) continue;
  const t = readFileSync(f, 'utf8');
  for (const re of BAD) {
    if (re.test(t)) {
      console.error(`Refusing to package ${f}: matches ${re}`);
      process.exit(1);
    }
  }
}
rmSync(dst, { recursive: true, force: true });
cpSync(src, dst, { recursive: true });
writeFileSync(join(dst, '.gitattributes'), '* -diff linguist-generated=true\n');
console.log(`Copied ${files.length} files to crucible/console_dist`);
