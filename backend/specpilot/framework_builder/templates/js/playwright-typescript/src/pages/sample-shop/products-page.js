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
  productGrid;
  resultCount;

  constructor(page) {
    super(page);
    this.header = new ShopHeader(page);
    this.productGrid = page.getByTestId('product-grid');
    this.resultCount = page.getByTestId('result-count');
  }

  productCard(id) {
    return this.page.getByTestId(`product-card-${id}`);
  }

  productName(id) {
    return this.page.getByTestId(`product-name-${id}`);
  }

  async addToCart(id) {
    await this.ui.click(this.page.getByTestId(`add-to-cart-${id}`), `Add to cart (product ${id})`);
  }
}

module.exports = { ProductsPage };
