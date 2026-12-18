import type { Locator, Page } from '@playwright/test';
import { BasePage } from './base-page';

/**
 * Example page object for a sign-in screen.
 * Locators prefer what the user sees (label, role, text), then data-testid, then CSS.
 * Change the path and locators to match your application.
 */
export class LoginPage extends BasePage {
  /** Where the sign-in form is, relative to BASE_URL. Set LOGIN_PATH when it is not the start page. */
  protected readonly path = process.env.LOGIN_PATH ?? '';

  readonly usernameInput: Locator;
  readonly passwordInput: Locator;
  readonly loginButton: Locator;
  readonly errorMessage: Locator;

  constructor(page: Page) {
    super(page);
    this.usernameInput = page.getByLabel(/user ?name|email/i).first();
    this.passwordInput = page.getByLabel(/password/i).first();
    this.loginButton = page.getByRole('button', { name: /log ?in|sign ?in/i }).first();
    this.errorMessage = page.getByRole('alert').first();
  }

  async login(username: string, password: string): Promise<void> {
    await this.ui.fill(this.usernameInput, username, 'username');
    await this.ui.fill(this.passwordInput, password, 'password');
    await this.ui.click(this.loginButton, 'Login button');
  }
}
