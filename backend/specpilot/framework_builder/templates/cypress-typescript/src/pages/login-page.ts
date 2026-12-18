import { BasePage } from './base-page';

/**
 * Example page object for a sign-in screen. Change the path and selectors to match your application.
 * Selectors prefer data-testid or data-cy, then id and name, then CSS.
 */
export class LoginPage extends BasePage {
  /** Where the sign-in form is, relative to the base URL. Set LOGIN_PATH when it is not the start page. */
  protected readonly path = String(Cypress.expose('LOGIN_PATH') ?? '');

  readonly usernameInput = '[data-testid="username"], #username, input[name="username"], input[type="email"]';
  readonly passwordInput = '[data-testid="password"], #password, input[type="password"]';
  readonly loginButton = '[data-testid="login-button"], button[type="submit"], input[type="submit"]';
  readonly errorMessage = '[role="alert"]:not(.hidden), .error, .alert-error';

  login(username: string, password: string) {
    this.ui.type(this.usernameInput, username);
    this.ui.type(this.passwordInput, password, { secret: true });
    return this.ui.click(this.loginButton);
  }
}
