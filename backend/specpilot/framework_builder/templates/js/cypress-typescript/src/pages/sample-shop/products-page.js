const { BasePage } = require('../base-page');
const { ShopHeader } = require('../../components/sample-shop/shop-header');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. The product list shown after sign in.
 * The page owns its selectors and actions. It does not check results: the test does that.
 */
class ProductsPage extends BasePage {
  path = shopUrl('products.html');

  header = new ShopHeader();
  productGrid = '[data-testid="product-grid"]';
  resultCount = '[data-testid="result-count"]';

  productName(id) { return `[data-testid="product-name-${id}"]`; }

  addToCart(id) {
    return this.ui.click(`[data-testid="add-to-cart-${id}"]`);
  }
}

module.exports = { ProductsPage };
