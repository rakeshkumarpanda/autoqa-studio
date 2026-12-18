const { defineConfig } = require('cypress');
const { config } = require('./src/config/config');
const { applyLaunchOptions } = require('./src/browser/browser-factory');
const { fileTasks } = require('./src/reporting/file-tasks');
const { writeCypressReport } = require('./src/reporting/cypress-reporter');
const { plugin: cypressGrepPlugin } = require('@cypress/grep/plugin');

/**
 * Cypress settings. Change values in environments/<env>.env or with environment variables, not here.
 * Examples:
 *   ENV=staging npx cypress run
 *   npx cypress run --browser firefox
 *   npx cypress run --expose grep=@smoke
 */
module.exports = defineConfig({
  retries: { runMode: config.retries, openMode: 0 },
  defaultCommandTimeout: config.timeoutMs,
  pageLoadTimeout: config.timeoutMs * 2,
  viewportWidth: 1440,
  viewportHeight: 900,
  video: false,
  screenshotOnRunFailure: true,
  screenshotsFolder: 'cypress/screenshots',
  downloadsFolder: 'downloads',
  // Secret values. Tests read them with cy.env(['TEST_USERNAME']). They come from .env or CI secrets.
  env: {
    TEST_USERNAME: config.username,
    TEST_PASSWORD: config.password,
  },
  // Public values. Tests read them with Cypress.expose('LOGIN_PATH').
  expose: {
    LOGIN_PATH: process.env.LOGIN_PATH ?? '',
    HAS_TEST_ACCOUNT: Boolean(config.username),
    grepFilterSpecs: true,
    grepOmitFiltered: true,
  },
  e2e: {
    baseUrl: config.baseUrl || undefined,
    specPattern: 'cypress/e2e/**/*.cy.js',
    supportFile: 'cypress/support/e2e.js',
    setupNodeEvents(on, cypressConfig) {
      on('task', fileTasks);
      on('before:browser:launch', applyLaunchOptions);
      on('after:run', (results) => writeCypressReport(results));
      // Runs only the tests that match --expose grep=@smoke (or any text in the title).
      cypressGrepPlugin(cypressConfig);
      return cypressConfig;
    },
  },
});
