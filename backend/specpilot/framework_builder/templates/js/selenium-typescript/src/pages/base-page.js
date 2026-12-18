const { UiActions } = require('../actions/ui-actions');

/**
 * Shared base for page objects. Keep it small: navigation and the action helper only.
 * Page objects hold locators and user actions. Assertions stay in the tests.
 */
class BasePage {
  driver;
  ui;

  /** Path of this page relative to BASE_URL, for example 'login'. */
  

  constructor(driver) {
    this.driver = driver;
    this.ui = new UiActions(driver);
  }

  async open() {
    await this.ui.open(this.path);
  }

  title() {
    return this.ui.title();
  }
}

module.exports = { BasePage };
