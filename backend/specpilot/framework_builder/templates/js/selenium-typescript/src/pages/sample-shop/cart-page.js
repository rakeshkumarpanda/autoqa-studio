const { By } = require('selenium-webdriver');
const { BasePage } = require('../base-page');
const { parseAmount } = require('../../utils/string-utils');
const { shopUrl } = require('./shop-url');

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values return plain data (numbers, text) so tests can compare them.
 */
class CartPage extends BasePage {
  path = shopUrl('cart.html');

  emptyCartMessage = By.css('[data-testid="empty-cart"]');

  itemName(id) { return By.css(`[data-testid="cart-item-name-${id}"]`); }
  quantity(id) { return By.css(`[data-testid="qty-value-${id}"]`); }

  async unitPrice(id) {
    return parseAmount(await this.ui.text(By.css(`[data-testid="cart-item-price-${id}"]`)));
  }

  async lineTotal(id) {
    return parseAmount(await this.ui.text(By.css(`[data-testid="line-total-${id}"]`)));
  }

  async increaseQuantity(id) {
    await this.ui.click(By.css(`[data-testid="qty-increase-${id}"]`));
  }

  async remove(id) {
    await this.ui.click(By.css(`[data-testid="remove-${id}"]`));
  }
}

module.exports = { CartPage };
