import { FIVE_STUDY, SAMPLE_MODEL, SAMPLE_RUN, SAMPLE_STUDY, UI_INPUTS, expect, test } from './fixtures';
import { readdirSync } from 'node:fs';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { PNG } from 'pngjs';
import type { Page } from '@playwright/test';

const framesDir = join(process.cwd(), '..', 'design', 'frames');

function routeFor(frame: string): string {
  if (frame.startsWith('00-cover')) return '/design/00-cover';
  if (frame.startsWith('01-design-system__')) return `/design/${frame.slice('01-design-system__'.length)}`;
  if (frame.startsWith('02-flows__')) return '/design/f01-main-user-flow';
  const state = frame.match(/st\d+/)?.[0];
  if (state) {
    const routes: Record<string, string> = {
      st01: '/models', st02: '/', st03: '/results', st04: '/results', st05: '/hosts', st06: '/',
      st07: '/runs/new', st08: '/inspect', st09: '/results', st10: '/runs', st11: '/runs',
      st12: '/runs', st13: '/models/new', st14: '/studies', st15: '/runs', st16: '/',
    };
    if (state === 'st08') return '/inspect/sample-ref';
    if (state === 'st09') return `/results/${encodeURIComponent(SAMPLE_STUDY)}`;
    if (state === 'st10' || state === 'st11' || state === 'st12' || state === 'st15') return `/runs/${encodeURIComponent(SAMPLE_RUN)}`;
    if (state === 'st14') return `/studies/${encodeURIComponent(SAMPLE_STUDY)}/edit`;
    return routes[state] ?? '/';
  }
  const screen = frame.match(/s\d+/)?.[0];
  const routes: Record<string, string> = {
    s01: '/', s02: '/models', s03: '/models', s04: '/models/new', s05: '/hosts', s06: '/studies',
    s07: '/studies', s08: '/studies', s09: '/runs/new', s10: '/runs', s11: '/results', s12: '/results',
    s13: `/comparisons/${SAMPLE_STUDY}`, s14: `/charts/${SAMPLE_STUDY}`, s15: '/inspect/sample-ref', s16: '/inspect/sample-ref', s17: '/inspect/sample-ref',
    s18: `/efficiency/${SAMPLE_STUDY}`, s19: `/reports/${SAMPLE_STUDY}`,
  };
  if (screen === 's03') return `/models/${encodeURIComponent(SAMPLE_MODEL)}`;
  if (screen === 's07' || screen === 's08') return `/studies/${encodeURIComponent(SAMPLE_STUDY)}/edit`;
  if (screen === 's09') return '/runs/new';
  if (screen === 's10') return `/runs/${encodeURIComponent(SAMPLE_RUN)}`;
  if (screen === 's11') return `/results/${encodeURIComponent(SAMPLE_STUDY)}`;
  if (screen === 's12') return `/results/${encodeURIComponent(FIVE_STUDY)}`;
  return routes[screen ?? ''] ?? '/';
}

function fixtureFor(frame: string): string {
  const state = frame.match(/st\d+/)?.[0];
  if (state) return `fixture=${state}`;
  const screen = frame.match(/s\d+/)?.[0];
  return screen === 's12' ? `study=${encodeURIComponent(FIVE_STUDY)}` : '';
}

function frameSize(name: string): { width: number; height: number } {
  const png = PNG.sync.read(readFileSync(join(framesDir, name)));
  return { width: png.width, height: png.height };
}

async function prepareState(page: Page, state: string | undefined) {
  if (state === 'st13') await page.getByRole('button', { name: /validate/i }).click().catch(() => undefined);
  if (state === 'st14') await page.getByRole('button', { name: /validate/i }).click().catch(() => undefined);
  if (state === 'st15') await page.getByRole('button', { name: /cancel run/i }).click().catch(() => undefined);
}

// Capture every approved PNG with its route/state inventory name. State-specific API payloads
// remain an upstream fixture concern; this harness never embeds a model or study identifier.
test('capture the Console reference harness', async ({ page }) => {
  test.setTimeout(120_000);
  const frames = readdirSync(framesDir).filter((name) => name.endsWith('.png'))
    .filter((name) => !process.env.FRAMES || process.env.FRAMES.split(',').some((f) => name.includes(f)))
    .sort();
  for (const name of frames) {
    console.log(`capturing ${name}`);
    const dark = name.endsWith('-dark.png');
    const { width, height } = frameSize(name);
    await page.setViewportSize({ width, height });
    const frame = name.replace(/\.png$/, '');
    const query = fixtureFor(frame);
    // Fresh document per frame: hash-only navigation would reuse the previous frame's data.
    await page.goto('about:blank');
    await page.goto(`/#${routeFor(frame)}${query ? `?${query}` : ''}`);
    console.log(`route ${page.url()}`);
    await page.evaluate((mode) => {
      document.documentElement.dataset.theme = mode;
      localStorage.setItem('crucible-theme', mode);
    }, dark ? 'dark' : 'light');
    const state = frame.match(/st\d+/)?.[0];
    if (state !== 'st06') await page.waitForTimeout(600);
    await prepareState(page, state);
    // Values the design shows as typed by the user.
    for (const [sel, value] of Object.entries(UI_INPUTS[frame.match(/s\d+/)?.[0] ?? ''] ?? {})) {
      await page.fill(sel, value);
      await page.locator(sel).blur();
    }
    await expect(page.locator('.reference-board, .shell, .offline-page').first()).toBeVisible();
    await page.screenshot({ path: `test-results/${name}`, clip: { x: 0, y: 0, width, height } });
  }
});
