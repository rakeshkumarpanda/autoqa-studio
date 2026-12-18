const { UiActions } = require('../actions/ui-actions');

/**
 * Shared base for page objects. Keep it small: navigation and the action helper only.
 * Page objects hold locators and user actions. Assertions stay in the tests.
 */
class BasePage {
  page;
  ui;

  /** Path of this page relative to BASE_URL, for example 'login'. */
  

  constructor(page) {
    this.page = page;
    this.ui = new UiActions(page);
  }

  async open() {
    await this.ui.open(this.path);
  }

  title() {
    return this.page.title();
  }
}

module.exports = { BasePage };
