const { test: base, expect } = require('@playwright/test');
const { UiActions } = require('../actions/ui-actions');
const { LoginPage } = require('../pages/login-page');
const { HeaderComponent } = require('../components/header-component');
const { config } = require('../config/config');

/**
 * Fixtures give each test what it needs, fresh for every test.
 * Add a fixture here for each new page object, then ask for it by name in the test:
 *   test('...', async ({ loginPage }) => { ... })
 */

  
  
  
  

const test = base.extend ({
  settings: async ({}, use) => { await use(config); },
  ui: async ({ page }, use) => { await use(new UiActions(page)); },
  loginPage: async ({ page }, use) => { await use(new LoginPage(page)); },
  header: async ({ page }, use) => { await use(new HeaderComponent(page)); },
});

module.exports = { test, expect };
