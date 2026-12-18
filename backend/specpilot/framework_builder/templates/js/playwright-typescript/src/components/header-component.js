/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same locators are never written twice.
 */
class HeaderComponent {
  page;
  root;

  constructor(page) {
    this.page = page;
    this.root = page.locator('header, [role=banner], nav').first();
  }

  link(name) {
    return this.root.getByRole('link', { name });
  }

  async openMenu(name) {
    await this.link(name).click();
  }
}

module.exports = { HeaderComponent };
