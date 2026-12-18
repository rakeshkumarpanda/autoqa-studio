const { By } = require('selenium-webdriver');
const { BasePage } = require('../base-page');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses UiActions (src/actions) for each step.
 * UiActions waits for every element before it acts, so tests never need fixed waits.
 */
class ShopLoginPage extends BasePage {
  path = shopUrl();

  usernameInput = By.css('[data-testid="username"]');
  passwordInput = By.css('[data-testid="password"]');
  loginButton = By.css('[data-testid="login-button"]');

  async signIn(username, password) {
    await this.open();
    await this.ui.type(this.usernameInput, username);
    await this.ui.type(this.passwordInput, password);
    await this.ui.click(this.loginButton);
  }
}

module.exports = { ShopLoginPage };
