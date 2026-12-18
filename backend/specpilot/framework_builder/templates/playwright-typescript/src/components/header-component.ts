import type { Locator, Page } from '@playwright/test';

/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same locators are never written twice.
 */
export class HeaderComponent {
  readonly page: Page;
  readonly root: Locator;

  constructor(page: Page) {
    this.page = page;
    this.root = page.locator('header, [role=banner], nav').first();
  }

  link(name: string | RegExp): Locator {
    return this.root.getByRole('link', { name });
  }

  async openMenu(name: string | RegExp): Promise<void> {
    await this.link(name).click();
  }
}
