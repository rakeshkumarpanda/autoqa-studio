import { ui } from '../../actions/ui-actions';

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the selectors for one part of the screen, so pages share it
 * instead of repeating the same selectors.
 */
export class ShopHeader {
  readonly ui = ui;
  readonly searchBox = '[data-testid="header-search"]';
  readonly searchButton = '[data-testid="header-search-button"]';
  readonly cartLink = '[data-testid="cart-link"]';
  readonly cartCount = '[data-testid="cart-count"]';
  readonly userName = '[data-testid="user-name"]';

  search(term: string) {
    this.ui.type(this.searchBox, term);
    return this.ui.click(this.searchButton);
  }

  openCart() {
    return this.ui.click(this.cartLink);
  }
}
