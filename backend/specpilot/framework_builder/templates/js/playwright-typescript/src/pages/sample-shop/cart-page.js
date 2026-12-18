const { BasePage } = require('../base-page');
const { parseAmount } = require('../../utils/string-utils');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values return plain data (numbers, text) so tests can compare them.
 */
class CartPage extends BasePage {
  path = shopUrl('cart.html');

  emptyCartMessage;

  constructor(page) {
    super(page);
    this.emptyCartMessage = page.getByTestId('empty-cart');
  }

  row(id) { return this.page.getByTestId(`cart-item-${id}`); }
  itemName(id) { return this.page.getByTestId(`cart-item-name-${id}`); }
  quantity(id) { return this.page.getByTestId(`qty-value-${id}`); }

  async unitPrice(id) {
    return parseAmount(await this.ui.text(this.page.getByTestId(`cart-item-price-${id}`)));
  }

  async lineTotal(id) {
    return parseAmount(await this.ui.text(this.page.getByTestId(`line-total-${id}`)));
  }

  async increaseQuantity(id) {
    await this.ui.click(this.page.getByTestId(`qty-increase-${id}`), 'Increase quantity');
  }

  async remove(id) {
    await this.ui.click(this.page.getByTestId(`remove-${id}`), 'Remove item');
  }
}

module.exports = { CartPage };
