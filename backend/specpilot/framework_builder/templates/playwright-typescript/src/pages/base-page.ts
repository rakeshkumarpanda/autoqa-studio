import type { Page } from '@playwright/test';
import { UiActions } from '../actions/ui-actions';

/**
 * Shared base for page objects. Keep it small: navigation and the action helper only.
 * Page objects hold locators and user actions. Assertions stay in the tests.
 */
export abstract class BasePage {
  readonly page: Page;
  readonly ui: UiActions;

  /** Path of this page relative to BASE_URL, for example 'login'. */
  protected abstract readonly path: string;

  constructor(page: Page) {
    this.page = page;
    this.ui = new UiActions(page);
  }

  async open(): Promise<void> {
    await this.ui.open(this.path);
  }

  title(): Promise<string> {
    return this.page.title();
  }
}
