import type { Locator, Page } from '@playwright/test';
import { BasePage } from '../base-page';
import { shopUrl } from './shop-url';

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses UiActions (src/actions) for each step,
 * so every click and fill shows as a named step in the report.
 */
export class ShopLoginPage extends BasePage {
  protected readonly path = shopUrl();

  readonly usernameInput: Locator;
  readonly passwordInput: Locator;
  readonly loginButton: Locator;
  readonly errorMessage: Locator;

  constructor(page: Page) {
    super(page);
    this.usernameInput = page.getByTestId('username');
    this.passwordInput = page.getByTestId('password');
    this.loginButton = page.getByTestId('login-button');
    this.errorMessage = page.getByRole('alert');
  }

  async signIn(username: string, password: string): Promise<void> {
    await this.open();
    await this.ui.fill(this.usernameInput, username, 'username');
    await this.ui.fill(this.passwordInput, password, 'password');
    await this.ui.click(this.loginButton, 'Login button');
  }
}
