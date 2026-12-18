const { By } = require('selenium-webdriver');
const { BasePage } = require('../base-page');
const { ShopHeader } = require('../../components/sample-shop/shop-header');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. The product list shown after sign in.
 * The page owns its locators and actions. It does not check results: the test does that.
 */
class ProductsPage extends BasePage {
  path = shopUrl('products.html');

  header;
  productGrid = By.css('[data-testid="product-grid"]');
  resultCount = By.css('[data-testid="result-count"]');

  constructor(driver) {
    super(driver);
    this.header = new ShopHeader(driver);
  }

  productName(id) { return By.css(`[data-testid="product-name-${id}"]`); }

  async waitUntilLoaded() {
    await this.ui.waitForVisible(this.productGrid);
  }

  async addToCart(id) {
    await this.ui.click(By.css(`[data-testid="add-to-cart-${id}"]`));
  }
}

module.exports = { ProductsPage };
