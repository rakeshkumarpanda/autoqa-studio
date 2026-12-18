import { By, type WebDriver } from 'selenium-webdriver';
import { UiActions } from '../../actions/ui-actions';

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the locators for one part of the screen, so pages share it
 * instead of repeating the same locators.
 */
export class ShopHeader {
  readonly ui: UiActions;
  readonly searchBox = By.css('[data-testid="header-search"]');
  readonly searchButton = By.css('[data-testid="header-search-button"]');
  readonly cartLink = By.css('[data-testid="cart-link"]');
  readonly cartCount = By.css('[data-testid="cart-count"]');
  readonly userName = By.css('[data-testid="user-name"]');

  constructor(driver: WebDriver) {
    this.ui = new UiActions(driver);
  }

  async search(term: string): Promise<void> {
    await this.ui.type(this.searchBox, term);
    await this.ui.click(this.searchButton);
  }

  async openCart(): Promise<void> {
    await this.ui.click(this.cartLink);
  }

  /** Waits for the cart badge to show the expected number and returns it. */
  waitForCartCount(expected: string): Promise<string> {
    return this.ui.waitForText(this.cartCount, expected);
  }
}
