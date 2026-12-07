import { expect, test } from './fixtures';
import { readdirSync } from 'node:fs';
import { join } from 'node:path';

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
    return routes[state] ?? '/';
  }
  const screen = frame.match(/s\d+/)?.[0];
  const routes: Record<string, string> = {
    s01: '/', s02: '/models', s03: '/models', s04: '/models/new', s05: '/hosts', s06: '/studies',
    s07: '/studies', s08: '/studies', s09: '/runs/new', s10: '/runs', s11: '/results', s12: '/results',
    s13: '/comparisons', s14: '/charts', s15: '/inspect', s16: '/inspect', s17: '/inspect',
    s18: '/efficiency', s19: '/reports',
  };
  return routes[screen ?? ''] ?? '/';
}

// Capture every approved PNG with its route/state inventory name. State-specific API payloads
// remain an upstream fixture concern; this harness never embeds a model or study identifier.
test('capture the Console reference harness', async ({ page }) => {
  const frames = readdirSync(framesDir).filter((name) => name.endsWith('.png')).sort();
  for (const name of frames) {
    const dark = name.endsWith('-dark.png');
    const width = name.includes('-1024') ? 1024 : 1440;
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`/#${routeFor(name.replace(/\.png$/, ''))}`);
    if (dark) await page.evaluate(() => { document.documentElement.dataset.theme = 'dark'; });
    await expect(page.locator('.reference-board, .shell, .offline-page').first()).toBeVisible();
    await page.screenshot({ path: `test-results/${name}`, fullPage: true });
  }
});
