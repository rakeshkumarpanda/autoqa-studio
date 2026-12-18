import { By } from 'selenium-webdriver';
import { BasePage } from '../base-page';
import { shopUrl } from './shop-url';

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses UiActions (src/actions) for each step.
 * UiActions waits for every element before it acts, so tests never need fixed waits.
 */
export class ShopLoginPage extends BasePage {
  protected readonly path = shopUrl();

  readonly usernameInput = By.css('[data-testid="username"]');
  readonly passwordInput = By.css('[data-testid="password"]');
  readonly loginButton = By.css('[data-testid="login-button"]');

  async signIn(username: string, password: string): Promise<void> {
    await this.open();
    await this.ui.type(this.usernameInput, username);
    await this.ui.type(this.passwordInput, password);
    await this.ui.click(this.loginButton);
  }
}
