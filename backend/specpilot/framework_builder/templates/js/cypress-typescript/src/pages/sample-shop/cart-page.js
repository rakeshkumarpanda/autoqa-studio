const { BasePage } = require('../base-page');
const { parseAmount } = require('../../utils/string-utils');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values yield plain data (numbers, text) so tests can compare them.
 */
class CartPage extends BasePage {
  path = shopUrl('cart.html');

  emptyCartMessage = '[data-testid="empty-cart"]';

  itemName(id) { return `[data-testid="cart-item-name-${id}"]`; }
  quantity(id) { return `[data-testid="qty-value-${id}"]`; }

  unitPrice(id) {
    return this.ui.text(`[data-testid="cart-item-price-${id}"]`).then(parseAmount);
  }

  lineTotal(id) {
    return this.ui.text(`[data-testid="line-total-${id}"]`).then(parseAmount);
  }

  increaseQuantity(id) {
    return this.ui.click(`[data-testid="qty-increase-${id}"]`);
  }

  remove(id) {
    return this.ui.click(`[data-testid="remove-${id}"]`);
  }
}

module.exports = { CartPage };
