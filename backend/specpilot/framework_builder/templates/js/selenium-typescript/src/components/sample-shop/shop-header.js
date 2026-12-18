const { By } = require('selenium-webdriver');
const { UiActions } = require('../../actions/ui-actions');

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the locators for one part of the screen, so pages share it
 * instead of repeating the same locators.
 */
class ShopHeader {
  ui;
  searchBox = By.css('[data-testid="header-search"]');
  searchButton = By.css('[data-testid="header-search-button"]');
  cartLink = By.css('[data-testid="cart-link"]');
  cartCount = By.css('[data-testid="cart-count"]');
  userName = By.css('[data-testid="user-name"]');

  constructor(driver) {
    this.ui = new UiActions(driver);
  }

  async search(term) {
    await this.ui.type(this.searchBox, term);
    await this.ui.click(this.searchButton);
  }

  async openCart() {
    await this.ui.click(this.cartLink);
  }

  /** Waits for the cart badge to show the expected number and returns it. */
  waitForCartCount(expected) {
    return this.ui.waitForText(this.cartCount, expected);
  }
}

module.exports = { ShopHeader };
