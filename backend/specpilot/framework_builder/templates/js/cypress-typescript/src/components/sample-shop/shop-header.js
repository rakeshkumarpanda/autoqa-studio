const { ui } = require('../../actions/ui-actions');

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the selectors for one part of the screen, so pages share it
 * instead of repeating the same selectors.
 */
class ShopHeader {
  ui = ui;
  searchBox = '[data-testid="header-search"]';
  searchButton = '[data-testid="header-search-button"]';
  cartLink = '[data-testid="cart-link"]';
  cartCount = '[data-testid="cart-count"]';
  userName = '[data-testid="user-name"]';

  search(term) {
    this.ui.type(this.searchBox, term);
    return this.ui.click(this.searchButton);
  }

  openCart() {
    return this.ui.click(this.cartLink);
  }
}

module.exports = { ShopHeader };
