import { By } from 'selenium-webdriver';
import { BasePage } from './base-page';

/**
 * Example page object for a sign-in screen. Change the path and locators to match your application.
 * Locators prefer data-testid, id and name, then CSS. XPath only when nothing else works.
 */
export class LoginPage extends BasePage {
  /** Where the sign-in form is, relative to BASE_URL. Set LOGIN_PATH when it is not the start page. */
  protected readonly path = process.env.LOGIN_PATH ?? '';

  readonly usernameInput = By.css('[data-testid="username"], #username, input[name="username"], input[type="email"]');
  readonly passwordInput = By.css('[data-testid="password"], #password, input[type="password"]');
  readonly loginButton = By.css('[data-testid="login-button"], button[type="submit"], input[type="submit"]');
  readonly errorMessage = By.css('[role="alert"]:not(.hidden), .error, .alert-error');

  async login(username: string, password: string): Promise<void> {
    await this.ui.type(this.usernameInput, username);
    await this.ui.type(this.passwordInput, password);
    await this.ui.click(this.loginButton);
  }

  isFormShown(): Promise<boolean> {
    return this.ui.isVisible(this.passwordInput);
  }
}
