import { FIVE_STUDY, INSPECT_ROUTES, LIVE_RUN, SAMPLE_MODEL, SAMPLE_STUDY, UI_INPUTS, expect, test } from './fixtures';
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
    if (INSPECT_ROUTES[state]) return INSPECT_ROUTES[state];
    if (state === 'st09') return `/results/${encodeURIComponent(SAMPLE_STUDY)}`;
     if (state === 'st10' || state === 'st11' || state === 'st12' || state === 'st15') return `/runs/${encodeURIComponent(LIVE_RUN)}`;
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
  if (screen && INSPECT_ROUTES[screen]) return INSPECT_ROUTES[screen];
  if (screen === 's03') return `/models/${encodeURIComponent(SAMPLE_MODEL)}`;
  if (screen === 's07' || screen === 's08') return `/studies/${encodeURIComponent(SAMPLE_STUDY)}/edit`;
  if (screen === 's09') return '/runs/new';
   if (screen === 's10') return `/runs/${encodeURIComponent(LIVE_RUN)}`;
  if (screen === 's11') return `/results/${encodeURIComponent(SAMPLE_STUDY)}`;
  if (screen === 's12') return `/results/${encodeURIComponent(FIVE_STUDY)}`;
  return routes[screen ?? ''] ?? '/';
}

function fixtureFor(frame: string): string {
  const state = frame.match(/st\d+/)?.[0];
  if (state === 'st09') return 'fixture=st09&seed=private';
  if (state) return `fixture=${state}`;
  const screen = frame.match(/s\d+/)?.[0];
  if (screen && INSPECT_ROUTES[screen]) return `fixture=${screen}`;
  return screen === 's12' ? `study=${encodeURIComponent(FIVE_STUDY)}` : '';
}

function frameSize(name: string): { width: number; height: number } {
  const png = PNG.sync.read(readFileSync(join(framesDir, name)));
  return { width: png.width, height: png.height };
}

async function prepareState(page: Page, state: string | undefined) {
  if (state === 'st13') await page.getByRole('button', { name: /validate/i }).click().catch(() => undefined);
  if (state === 'st14') await page.getByRole('button', { name: /validate/i }).click().catch(() => undefined);
  if (state === 'st15') await page.getByRole('button', { name: /cancel run/i }).dispatchEvent('click').catch(() => undefined);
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
    const route = routeFor(frame);
    await page.goto(`/#${route}${query ? `${route.includes('?') ? '&' : '?'}${query}` : ''}`);
    console.log(`route ${page.url()}`);
    await page.evaluate((mode) => {
      document.documentElement.dataset.theme = mode;
      localStorage.setItem('crucible-theme', mode);
    }, dark ? 'dark' : 'light');
    const state = frame.match(/st\d+/)?.[0];
    if (frame.includes('s10') || ['st10', 'st11', 'st12', 'st15'].includes(state ?? '')) {
      await page.addStyleTag({ content: '.banner-info { display: none !important; }' });
    }
    if (state !== 'st06') await page.waitForTimeout(600);
    await prepareState(page, state);
    // Values the design shows as typed by the user.
    await applyInputs(page, UI_INPUTS[frame.match(/__(st?\d+)/)?.[1] ?? '']);
    await expect(page.locator('body')).toBeVisible();
    await page.screenshot({ path: `test-results/${name}`, clip: { x: 0, y: 0, width, height } });
  }
});

type Step = { fill?: string; select?: string; click?: string; press?: string; focus?: string; value?: string };

/** Replays the input the design shows as entered by the user: a selector map, or an ordered list of steps. */
async function applyInputs(page: Page, inputs: Record<string, string> | Step[] | undefined): Promise<void> {
  if (!inputs) return;
  const steps: Step[] = Array.isArray(inputs) ? inputs : Object.entries(inputs).map(([fill, value]) => ({ fill, value }));
  for (const st of steps) {
    if (st.fill) {
      await page.fill(st.fill, st.value ?? '');
      if (!st.press) await page.locator(st.fill).blur();
      else await page.locator(st.fill).press(st.press);
    } else if (st.select) await page.selectOption(st.select, st.value ?? '');
    else if (st.click) await page.click(st.click);
    else if (st.focus) await page.focus(st.focus);
    else if (st.press) await page.keyboard.press(st.press);
  }
  await page.waitForTimeout(150);
}
