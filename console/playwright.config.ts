import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI ? [['line'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: 'http://127.0.0.1:5174',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    ...devices['Desktop Chrome'],
  },
  projects: [
    { name: 'journey', testMatch: /journey\.spec\.ts/ },
    { name: 'a11y', testMatch: /a11y\.spec\.ts/ },
    {
      name: 'screens',
      testMatch: /screens\.spec\.ts/,
      // Grayscale, unhinted text matches the Figma raster exports used by compare:design.
      use: { contextOptions: { reducedMotion: 'reduce' }, launchOptions: { args: ['--disable-lcd-text', '--font-render-hinting=none'] } },
    },
  ],
  webServer: {
    command: 'npm run dev',
    url: 'http://127.0.0.1:5174',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
