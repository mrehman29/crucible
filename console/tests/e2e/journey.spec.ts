import { expect, test } from './fixtures';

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
