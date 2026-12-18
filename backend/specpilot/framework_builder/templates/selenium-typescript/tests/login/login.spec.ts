import assert from 'node:assert/strict';
import { useBrowser } from '../../src/fixtures/test-hooks';
import { LoginPage } from '../../src/pages/login-page';
import { config } from '../../src/config/config';

/**
 * Example tests. They show the pattern: hooks give the browser, page objects do the actions,
 * the test does the checks. Replace them with your own.
 * Tags in titles choose suites: npm run test:smoke
 */
describe('Login', function () {
  const browser = useBrowser();

  it('home page opens @smoke', async function () {
    await browser.ui.open('');
    assert.notEqual(await browser.ui.title(), '');
  });

  it('user can sign in with a valid account @smoke @regression', async function () {
    if (!config.username) this.skip();
    const loginPage = new LoginPage(browser.driver);
    await loginPage.open();
    await loginPage.login(config.username, config.password);
    await browser.ui.waitForHidden(loginPage.passwordInput);
  });

  it('wrong password shows an error @regression', async function () {
    if (!config.username) this.skip();
    const loginPage = new LoginPage(browser.driver);
    await loginPage.open();
    await loginPage.login(config.username, 'wrong-password-123');
    assert.ok((await browser.ui.text(loginPage.errorMessage)).length > 0, 'An error message should be shown');
  });
});
