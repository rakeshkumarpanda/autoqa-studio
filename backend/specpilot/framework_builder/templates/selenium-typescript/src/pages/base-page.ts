import type { WebDriver } from 'selenium-webdriver';
import { UiActions } from '../actions/ui-actions';

/**
 * Shared base for page objects. Keep it small: navigation and the action helper only.
 * Page objects hold locators and user actions. Assertions stay in the tests.
 */
export abstract class BasePage {
  readonly driver: WebDriver;
  readonly ui: UiActions;

  /** Path of this page relative to BASE_URL, for example 'login'. */
  protected abstract readonly path: string;

  constructor(driver: WebDriver) {
    this.driver = driver;
    this.ui = new UiActions(driver);
  }

  async open(): Promise<void> {
    await this.ui.open(this.path);
  }

  title(): Promise<string> {
    return this.ui.title();
  }
}
