const { LoginPage } = require('../../../src/pages/login-page');
const { ui } = require('../../../src/actions/ui-actions');

/**
 * Example tests. They show the pattern: page objects do the actions, the test does the checks.
 * Tags in titles choose suites: npx cypress run --expose grep=@smoke
 */
describe('Login', () => {
  const loginPage = new LoginPage();
  const hasAccount = () => Boolean(Cypress.expose('HAS_TEST_ACCOUNT'));

  it('home page opens @smoke', () => {
    ui.open('');
    cy.title().should('not.be.empty');
  });

  it('user can sign in with a valid account @smoke @regression', function () {
    if (!hasAccount()) this.skip();
    cy.env(['TEST_USERNAME', 'TEST_PASSWORD']).then(({ TEST_USERNAME, TEST_PASSWORD }) => {
      loginPage.open();
      loginPage.login(TEST_USERNAME, TEST_PASSWORD);
    });
    cy.get(loginPage.passwordInput).should('not.exist');
  });

  it('wrong password shows an error @regression', function () {
    if (!hasAccount()) this.skip();
    cy.env(['TEST_USERNAME']).then(({ TEST_USERNAME }) => {
      loginPage.open();
      loginPage.login(TEST_USERNAME, 'wrong-password-123');
    });
    cy.get(loginPage.errorMessage).should('be.visible');
  });
});
