import { expect, SAMPLE_STUDY, test } from './fixtures';

test('mock-backed console opens the setup and analysis workflow', async ({ page }) => {
  await page.goto('/?fixture=st02#/');
  await expect(page.getByText('Welcome to Crucible')).toBeVisible();
  await expect(page.getByRole('button', { name: /add model/i })).toBeDisabled();
  await page.goto('/?fixture=st02#/models/new');
  await expect(page.getByRole('heading', { name: /add model/i })).toBeVisible();
  await page.goto('/?fixture=st02#/studies');
  await expect(page.getByRole('heading', { name: /studies/i })).toBeVisible();
  await page.goto('/?fixture=st02#/results');
  await expect(page.getByRole('heading', { name: /results/i })).toBeVisible();
});

// PR8 (P7): while a newly selected run's analysis is pending or has failed, the page still
// shows the previous payload, so every label, link and export must describe that payload.
const PRIVATE_RUN = '2026-12-12T09-30Z_private';

for (const view of ['results', 'efficiency', 'comparisons', 'charts'] as const) {
  for (const direction of ['pooled-to-run', 'run-to-pooled'] as const) {
    test(`${view} independently retains scope through held, failed and recovered ${direction}`, async ({ page }) => {
      const initialRun = direction === 'run-to-pooled' ? PRIVATE_RUN : null;
      const nextRun = initialRun ? null : PRIVATE_RUN;
      await page.goto(`/#/${view}/${SAMPLE_STUDY}${initialRun ? `?run=${encodeURIComponent(initialRun)}` : ''}`);
      const initialLabel = initialRun ? `run ${initialRun}` : 'all runs pooled';
      const nextLabel = nextRun ? `run ${nextRun}` : 'all runs pooled';
      const scope = (label: string) => page.getByRole('main').getByText(new RegExp(label)).filter({ visible: true }).first();
      await expect(scope(initialLabel)).toBeVisible();
      const content = page.getByRole('main').locator(view === 'charts' ? 'svg.chart-svg' : 'table').first();
      await expect(content).toBeVisible();
      const before = await content.textContent();
      let release!: () => void;
      const held = new Promise<void>((resolve) => { release = resolve; });
      let fail = true;
      await page.route('**/api/analysis/**', async (route) => {
        if (new URL(route.request().url()).searchParams.get('run_id') !== nextRun || !fail) return route.fallback();
        await held;
        return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'controlled refresh failure' }) });
      });
      const request = page.waitForRequest((req) => req.url().includes('/api/analysis/') && new URL(req.url()).searchParams.get('run_id') === nextRun);
      await page.evaluate((run) => {
        window.location.hash = `${window.location.hash.split('?')[0]}${run ? `?run=${encodeURIComponent(run)}` : ''}`;
      }, nextRun);
      await request;
      await expect(scope(initialLabel)).toBeVisible();
      expect(await content.textContent()).toBe(before);
      const assertLinks = async () => {
        for (const href of await page.getByRole('main').locator('a[href*="/comparisons/"], a[href*="/efficiency/"]').evaluateAll((links) => links.map((link) => link.getAttribute('href') ?? ''))) {
          const url = new URL(href.replace(/^#/, ''), 'http://localhost');
          expect(url.searchParams.get('run')).toBe(initialRun);
        }
      };
      await assertLinks();
      release();
      await expect(page.getByRole('main').getByRole('alert').filter({ hasText: /refresh/ })).toBeVisible();
      await expect(scope(initialLabel)).toBeVisible();
      expect(await content.textContent()).toBe(before);
      await assertLinks();
      fail = false;
      await page.getByRole('main').getByRole('button', { name: 'Retry', exact: true }).click();
      await expect(scope(nextLabel)).toBeVisible();
      await expect(page.getByRole('main').getByRole('alert').filter({ hasText: /refresh/ })).toHaveCount(0);
    });
  }
}

for (const outcome of ['held', 'failed'] as const) {
  test(`retained pooled analysis keeps its own scope while a run refetch is ${outcome}`, async ({ page }) => {
    test.setTimeout(60_000);
    await page.goto(`/#/results/${SAMPLE_STUDY}`);
    const sub = page.getByText(/all runs pooled · /).first();
    await expect(sub).toBeVisible();
    let release: (() => void) | undefined;
    const pending = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/api/analysis/**', async (route) => {
      const url = new URL(route.request().url());
      if (!url.searchParams.get('run_id')) return route.fallback();
      if (outcome === 'held') await pending;
      return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'analysis unavailable' }) });
    });
    // Select the private-seed run: its request never succeeds.
    await page.getByRole('main').getByRole('combobox', { name: 'Run', exact: true }).selectOption(PRIVATE_RUN);
    await expect(page).toHaveURL(new RegExp(`run=${encodeURIComponent(PRIVATE_RUN)}|run=${PRIVATE_RUN}`));
    if (outcome === 'failed') await expect(page.getByText(/Analysis refresh/).first()).toBeVisible();
    // The pooled payload is still on screen and still labelled pooled, not private.
    await expect(page.getByText(/all runs pooled · /).first()).toBeVisible();
    await expect(page.getByText('Private seed set', { exact: true })).toHaveCount(0);
    await expect(page.getByText(/Source: \/api\/analysis\/.* · all runs pooled/).first()).toBeVisible();
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: /Export CSV \(leaderboard table\)/ }).click();
    const name = (await download).suggestedFilename();
    expect(name).toContain(`${SAMPLE_STUDY}-pooled-`);
    expect(name).not.toContain(PRIVATE_RUN);
    // Comparison links describe the shown payload: no run parameter.
    const compare = page.locator('a[href*="/comparisons/"]');
    if (await compare.count()) {
      for (const href of await compare.evaluateAll((els) => els.map((e) => e.getAttribute('href') ?? ''))) {
        expect(href).not.toContain('run=');
      }
    }
    // Efficiency exports name the retained payload too.
    await page.goto(`/#/efficiency/${SAMPLE_STUDY}?run=${encodeURIComponent(PRIVATE_RUN)}`);
    release?.();
    await page.goto(`/#/efficiency/${SAMPLE_STUDY}`);
    await expect(page.getByRole('button', { name: /Export CSV/ }).first()).toBeVisible();
    await page.getByRole('main').getByRole('combobox', { name: 'Run', exact: true }).selectOption(PRIVATE_RUN);
    const effDownload = page.waitForEvent('download');
    await page.getByRole('button', { name: /Export CSV/ }).first().click();
    const effName = (await effDownload).suggestedFilename();
    expect(effName).toContain(`${SAMPLE_STUDY}-pooled-thinking-`);
    expect(effName).not.toContain(PRIVATE_RUN);
    // Comparisons (no run selector: the run lives in the URL) and Charts keep rendering the
    // retained rows by identity while the run-scoped request is held or failed.
    for (const view of ['comparisons', 'charts'] as const) {
      await page.goto(`/#/${view}/${SAMPLE_STUDY}`);
      const shown = view === 'comparisons'
        ? page.getByRole('main').getByRole('table', { name: /^Paired differences/ }).first()
        : page.getByRole('main').locator('svg.chart-svg').first();
      await expect(shown).toBeVisible();
      const runRequest = page.waitForRequest((req) => req.url().includes('/api/analysis/') && new URL(req.url()).searchParams.get('run_id') === PRIVATE_RUN);
      await page.evaluate((run) => {
        window.location.hash = `${window.location.hash.split('?')[0]}?run=${encodeURIComponent(run)}`;
      }, PRIVATE_RUN);
      await runRequest; // the run-scoped request was really made (and answered 500)
      // Each view names its own refresh failure ("Analysis refresh" / "Charts refresh").
      await expect(page.getByRole('main').getByRole('alert').filter({ hasText: view === 'charts' ? 'Charts refresh' : 'Analysis refresh' })).toBeVisible();
      await expect(shown).toBeVisible();
    }
    release?.();
  });
}
