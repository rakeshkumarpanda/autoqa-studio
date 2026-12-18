import { BasePage } from '../base-page';
import { shopUrl } from './shop-url';

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses the ui helpers (src/actions) for each step,
 * so every action shows as a named step in the Cypress command log.
 */
export class ShopLoginPage extends BasePage {
  protected readonly path = shopUrl();

  readonly usernameInput = '[data-testid="username"]';
  readonly passwordInput = '[data-testid="password"]';
  readonly loginButton = '[data-testid="login-button"]';

  signIn(username: string, password: string) {
    this.open();
    this.ui.type(this.usernameInput, username);
    this.ui.type(this.passwordInput, password, { secret: true });
    return this.ui.click(this.loginButton);
  }
}
