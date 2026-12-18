const { BasePage } = require('../base-page');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses UiActions (src/actions) for each step,
 * so every click and fill shows as a named step in the report.
 */
class ShopLoginPage extends BasePage {
  path = shopUrl();

  usernameInput;
  passwordInput;
  loginButton;
  errorMessage;

  constructor(page) {
    super(page);
    this.usernameInput = page.getByTestId('username');
    this.passwordInput = page.getByTestId('password');
    this.loginButton = page.getByTestId('login-button');
    this.errorMessage = page.getByRole('alert');
  }

  async signIn(username, password) {
    await this.open();
    await this.ui.fill(this.usernameInput, username, 'username');
    await this.ui.fill(this.passwordInput, password, 'password');
    await this.ui.click(this.loginButton, 'Login button');
  }
}

module.exports = { ShopLoginPage };
