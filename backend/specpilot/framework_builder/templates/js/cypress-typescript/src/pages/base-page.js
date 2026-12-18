const { ui } = require('../actions/ui-actions');

/**
 * Shared base for page objects. Keep it small: navigation and the action helper only.
 * Page objects hold selectors and user actions. Assertions stay in the tests.
 */
class BasePage {
  ui = ui;

  /** Path of this page relative to the base URL, for example 'login'. */
  

  open() {
    return this.ui.open(this.path);
  }
}

module.exports = { BasePage };
