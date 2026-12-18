const { BasePage } = require('./base-page');

/**
 * Example page object for a sign-in screen. Change the path and selectors to match your application.
 * Selectors prefer data-testid or data-cy, then id and name, then CSS.
 */
class LoginPage extends BasePage {
  /** Where the sign-in form is, relative to the base URL. Set LOGIN_PATH when it is not the start page. */
  path = String(Cypress.expose('LOGIN_PATH') ?? '');

  usernameInput = '[data-testid="username"], #username, input[name="username"], input[type="email"]';
  passwordInput = '[data-testid="password"], #password, input[type="password"]';
  loginButton = '[data-testid="login-button"], button[type="submit"], input[type="submit"]';
  errorMessage = '[role="alert"]:not(.hidden), .error, .alert-error';

  login(username, password) {
    this.ui.type(this.usernameInput, username);
    this.ui.type(this.passwordInput, password, { secret: true });
    return this.ui.click(this.loginButton);
  }
}

module.exports = { LoginPage };
