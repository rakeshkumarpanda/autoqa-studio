import { test as base, expect } from '@playwright/test';
import { UiActions } from '../actions/ui-actions';
import { LoginPage } from '../pages/login-page';
import { HeaderComponent } from '../components/header-component';
import { config, type FrameworkConfig } from '../config/config';

/**
 * Fixtures give each test what it needs, fresh for every test.
 * Add a fixture here for each new page object, then ask for it by name in the test:
 *   test('...', async ({ loginPage }) => { ... })
 */
type Fixtures = {
  settings: FrameworkConfig;
  ui: UiActions;
  loginPage: LoginPage;
  header: HeaderComponent;
};

export const test = base.extend<Fixtures>({
  settings: async ({}, use) => { await use(config); },
  ui: async ({ page }, use) => { await use(new UiActions(page)); },
  loginPage: async ({ page }, use) => { await use(new LoginPage(page)); },
  header: async ({ page }, use) => { await use(new HeaderComponent(page)); },
});

export { expect };
