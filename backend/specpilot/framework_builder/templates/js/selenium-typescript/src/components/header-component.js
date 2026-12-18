const { By } = require('selenium-webdriver');
const { UiActions } = require('../actions/ui-actions');

/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same locators are never written twice.
 */
class HeaderComponent {
  ui;
  root = By.css('header, [role="banner"], nav');

  constructor(driver) {
    this.ui = new UiActions(driver);
  }

  async openMenu(linkText) {
    await this.ui.click(By.xpath(`//header//a[normalize-space()="${linkText}"] | //nav//a[normalize-space()="${linkText}"]`));
  }
}

module.exports = { HeaderComponent };
