import { test as base, expect } from '@playwright/test';

export const ROUTES = [
  '/', '/models', '/models/new', '/hosts', '/studies', '/runs', '/runs/new',
  '/results', '/comparisons', '/charts', '/inspect', '/efficiency', '/reports',
] as const;

const json = (body: unknown) => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });

export const test = base.extend({
  page: async ({ page }, use) => {
    page.on('pageerror', (error) => console.error(`browser error: ${error.message}`));
    page.on('console', (message) => {
      if (message.type() === 'error') console.error(`browser console: ${message.text()} (${message.location().url})`);
    });
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url());
      const path = url.pathname;
      if (!path.startsWith('/api/')) return route.continue();
      if (path.endsWith('/health')) return route.fulfill(json({ version: 'test', status: 'ok' }));
      if (path.endsWith('/models')) return route.fulfill(json({ items: [] }));
      if (path.endsWith('/studies')) return route.fulfill(json({ items: [] }));
      if (path.endsWith('/runs')) return route.fulfill(json({ items: [] }));
      if (path.endsWith('/env')) return route.fulfill(json({ hosts: [], env_vars: [], gpu_lock: { configured: false, locked: false } }));
      if (path.includes('/analysis/')) return route.fulfill(json({ models: {}, charts: [], comparisons: [], hypotheses: [], errors: {}, efficiency: {} }));
      if (path.includes('/outputs/')) return route.fulfill(json({ ref: 'masked', content_masked: true, messages: [], detail: {} }));
      return route.fulfill(json({ items: [], valid: true, errors: [], warnings: [] }));
    });
    // Playwright fixture callbacks are not React components; this is a test fixture API.
    // eslint-disable-next-line react-hooks/rules-of-hooks
    await use(page);
  },
});

export { expect };
