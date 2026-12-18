import type { Locator, Page } from '@playwright/test';
import { UiActions } from '../../actions/ui-actions';

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the locators for one part of the screen, so pages share it
 * instead of repeating the same locators.
 */
export class ShopHeader {
  readonly ui: UiActions;
  readonly searchBox: Locator;
  readonly searchButton: Locator;
  readonly cartLink: Locator;
  readonly cartCount: Locator;
  readonly userName: Locator;

  constructor(page: Page) {
    this.ui = new UiActions(page);
    this.searchBox = page.getByTestId('header-search');
    this.searchButton = page.getByTestId('header-search-button');
    this.cartLink = page.getByTestId('cart-link');
    this.cartCount = page.getByTestId('cart-count');
    this.userName = page.getByTestId('user-name');
  }

  async search(term: string): Promise<void> {
    await this.ui.fill(this.searchBox, term, 'search box');
    await this.ui.click(this.searchButton, 'Search button');
  }

  async openCart(): Promise<void> {
    await this.ui.click(this.cartLink, 'Cart link');
  }
}
