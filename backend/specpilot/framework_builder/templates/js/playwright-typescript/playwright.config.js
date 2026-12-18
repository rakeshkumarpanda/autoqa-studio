const { defineConfig } = require('@playwright/test');
const { config } = require('./src/config/config');
const { browserProjects, remoteConnection } = require('./src/browser/browser-factory');

/**
 * Playwright settings. Change values in environments/<env>.env or with environment variables,
 * not here. Examples:
 *   ENV=staging npx playwright test
 *   BROWSER=firefox npx playwright test
 *   BROWSER=all npx playwright test --grep @smoke
 */
module.exports = defineConfig({
  testDir: './tests',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: config.retries,
  workers: config.workers,
  outputDir: 'test-results',
  reporter: [
    ['list'],
    ['./src/reporting/playwright-reporter.js'],
  ],
  use: {
    baseURL: config.baseUrl || undefined,
    headless: config.headless,
    actionTimeout: config.timeoutMs,
    navigationTimeout: config.timeoutMs,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    // VIDEO=off turns videos off, for machines without ffmpeg.
    video: (process.env.VIDEO) || 'retain-on-failure',
    connectOptions: remoteConnection(),
  },
  projects: browserProjects(config.browser),
});
