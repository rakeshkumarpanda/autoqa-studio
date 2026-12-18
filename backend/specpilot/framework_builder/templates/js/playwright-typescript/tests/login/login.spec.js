const { test, expect } = require('../../src/fixtures/test-fixtures');

/**
 * Example tests. They show the pattern: fixtures give the page objects,
 * the test does the actions and the checks. Replace them with your own.
 * Tags (@smoke, @regression) choose suites: npx playwright test --grep @smoke
 */
test.describe('Login', () => {
  test('home page opens @smoke', async ({ page, ui }) => {
    await ui.open('');
    await expect(page).toHaveTitle(/.+/);
  });

  test('user can sign in with a valid account @smoke @regression', async ({ loginPage, settings }) => {
    test.skip(!settings.username, 'Set TEST_USERNAME and TEST_PASSWORD in .env to run this test');
    await loginPage.open();
    await loginPage.login(settings.username, settings.password);
    await expect(loginPage.passwordInput).toBeHidden();
  });

  test('wrong password shows an error @regression', async ({ loginPage, settings }) => {
    test.skip(!settings.username, 'Set TEST_USERNAME in .env to run this test');
    await loginPage.open();
    await loginPage.login(settings.username, 'wrong-password-123');
    await expect(loginPage.errorMessage).toBeVisible();
  });
});
