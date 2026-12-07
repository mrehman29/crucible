import AxeBuilder from '@axe-core/playwright';
import { ROUTES, expect, test } from './fixtures';

test.describe('route accessibility', () => {
  for (const route of ROUTES) {
    test(`${route} has no serious or critical violations`, async ({ page }) => {
      await page.goto(`/#${route}`);
      await expect(page.locator('main, [role="main"], .offline-page').first()).toBeVisible();
      const results = await new AxeBuilder({ page }).analyze();
      const serious = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
      expect(serious, serious.map((v) => `${v.id}: ${v.help}`).join('\n')).toEqual([]);
    });
  }
});
