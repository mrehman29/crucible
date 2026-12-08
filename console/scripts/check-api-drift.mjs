#!/usr/bin/env node
// Fails when src/api/schema.gen.ts is not exactly what openapi-typescript generates from
// the frozen crucible/api/openapi.json (no hand-written endpoint types).
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const out = join(mkdtempSync(join(tmpdir(), 'crucible-api-')), 'schema.gen.ts');
execFileSync(process.execPath, [join(root, 'node_modules/openapi-typescript/bin/cli.js'), join(root, '../crucible/api/openapi.json'), '-o', out], { stdio: 'pipe' });
const want = readFileSync(out, 'utf8');
const have = readFileSync(join(root, 'src/api/schema.gen.ts'), 'utf8');
if (want !== have) {
  console.error('src/api/schema.gen.ts is stale or hand-edited. Run: npm run gen:api');
  process.exit(1);
}
console.log('Generated API client matches crucible/api/openapi.json.');
