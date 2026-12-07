import { expect, test } from './fixtures';

test('mock-backed console opens the setup and analysis workflow', async ({ page }) => {
  await page.goto('/?fixture=st02#/');
  await expect(page.getByText('Welcome to Crucible')).toBeVisible();
  await page.getByRole('link', { name: /add model/i }).click();
  await expect(page).toHaveURL(/#\/models\/new$/);
  await expect(page.getByRole('heading', { name: /new model/i })).toBeVisible();
  await page.goto('/?fixture=st02#/studies');
  await expect(page.getByText('No studies yet')).toBeVisible();
  await page.goto('/?fixture=st02#/results');
  await expect(page.getByText('No studies yet')).toBeVisible();
});
