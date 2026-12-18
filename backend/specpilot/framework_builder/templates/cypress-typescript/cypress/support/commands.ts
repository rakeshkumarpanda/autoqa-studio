import { LoginPage } from '../../src/pages/login-page';

/**
 * Custom commands. cy.signIn() signs in once and reuses the session in later tests,
 * which keeps runs fast and stable.
 */
declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Cypress {
    interface Chainable {
      signIn(): Chainable<void>;
    }
  }
}

Cypress.Commands.add('signIn', () => {
  cy.env(['TEST_USERNAME', 'TEST_PASSWORD']).then(({ TEST_USERNAME, TEST_PASSWORD }) => {
    cy.session([TEST_USERNAME], () => {
      const loginPage = new LoginPage();
      loginPage.open();
      loginPage.login(TEST_USERNAME, TEST_PASSWORD);
      cy.get(loginPage.passwordInput).should('not.exist');
    });
  });
});

export {};
