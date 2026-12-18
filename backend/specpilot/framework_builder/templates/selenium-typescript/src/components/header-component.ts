import { By, type WebDriver } from 'selenium-webdriver';
import { UiActions } from '../actions/ui-actions';

/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same locators are never written twice.
 */
export class HeaderComponent {
  readonly ui: UiActions;
  readonly root = By.css('header, [role="banner"], nav');

  constructor(driver: WebDriver) {
    this.ui = new UiActions(driver);
  }

  async openMenu(linkText: string): Promise<void> {
    await this.ui.click(By.xpath(`//header//a[normalize-space()="${linkText}"] | //nav//a[normalize-space()="${linkText}"]`));
  }
}
