#!/usr/bin/env node
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import pixelmatch from 'pixelmatch';
import { PNG } from 'pngjs';

const consoleRoot = fileURLToPath(new URL('..', import.meta.url));
const repoRoot = join(consoleRoot, '..');
const frames = join(repoRoot, 'design', 'frames');
const captures = join(consoleRoot, 'test-results');
const tolerance = Number(process.env.SCREENSHOT_TOLERANCE ?? '0.01');

if (!existsSync(frames)) {
  console.warn('Screenshot comparison skipped: design/frames is not present in this checkout.');
  process.exit(0);
}

const baselines = readdirSync(frames).filter((name) => name.endsWith('.png'));
const missing = [];
let failed = 0;
for (const name of baselines) {
  const baselinePath = join(frames, name);
  const capturePath = join(captures, name);
  if (!existsSync(capturePath)) {
    missing.push(relative(repoRoot, capturePath));
    continue;
  }
  const a = PNG.sync.read(readFileSync(baselinePath));
  const b = PNG.sync.read(readFileSync(capturePath));
  if (a.width !== b.width || a.height !== b.height) {
    console.error(`${name}: dimension mismatch (${a.width}x${a.height} vs ${b.width}x${b.height})`);
    failed++;
    continue;
  }
  const diff = pixelmatch(a.data, b.data, null, a.width, a.height, { threshold: 0.1 });
  const ratio = diff / (a.width * a.height);
  if (ratio > tolerance) {
    console.error(`${name}: ${ratio.toFixed(4)} pixel difference exceeds ${tolerance}`);
    failed++;
  }
}
if (missing.length) console.error(`Missing captures: ${missing.join(', ')}`);
if (failed || missing.length) process.exit(1);
console.log(`Compared ${baselines.length} design frames with tolerance ${tolerance}.`);
