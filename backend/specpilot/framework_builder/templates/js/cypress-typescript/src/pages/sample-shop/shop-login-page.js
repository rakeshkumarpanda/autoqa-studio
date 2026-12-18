const { BasePage } = require('../base-page');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses the ui helpers (src/actions) for each step,
 * so every action shows as a named step in the Cypress command log.
 */
class ShopLoginPage extends BasePage {
  path = shopUrl();

  usernameInput = '[data-testid="username"]';
  passwordInput = '[data-testid="password"]';
  loginButton = '[data-testid="login-button"]';

  signIn(username, password) {
    this.open();
    this.ui.type(this.usernameInput, username);
    this.ui.type(this.passwordInput, password, { secret: true });
    return this.ui.click(this.loginButton);
  }
}

module.exports = { ShopLoginPage };
