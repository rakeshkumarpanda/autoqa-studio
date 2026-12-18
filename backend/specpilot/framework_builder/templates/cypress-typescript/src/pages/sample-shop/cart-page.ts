import { BasePage } from '../base-page';
import { parseAmount } from '../../utils/string-utils';
import { shopUrl } from './shop-url';

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values yield plain data (numbers, text) so tests can compare them.
 */
export class CartPage extends BasePage {
  protected readonly path = shopUrl('cart.html');

  readonly emptyCartMessage = '[data-testid="empty-cart"]';

  itemName(id: string) { return `[data-testid="cart-item-name-${id}"]`; }
  quantity(id: string) { return `[data-testid="qty-value-${id}"]`; }

  unitPrice(id: string) {
    return this.ui.text(`[data-testid="cart-item-price-${id}"]`).then(parseAmount);
  }

  lineTotal(id: string) {
    return this.ui.text(`[data-testid="line-total-${id}"]`).then(parseAmount);
  }

  increaseQuantity(id: string) {
    return this.ui.click(`[data-testid="qty-increase-${id}"]`);
  }

  remove(id: string) {
    return this.ui.click(`[data-testid="remove-${id}"]`);
  }
}
