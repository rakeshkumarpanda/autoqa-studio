import { By } from 'selenium-webdriver';
import { BasePage } from '../base-page';
import { parseAmount } from '../../utils/string-utils';
import { shopUrl } from './shop-url';

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values return plain data (numbers, text) so tests can compare them.
 */
export class CartPage extends BasePage {
  protected readonly path = shopUrl('cart.html');

  readonly emptyCartMessage = By.css('[data-testid="empty-cart"]');

  itemName(id: string) { return By.css(`[data-testid="cart-item-name-${id}"]`); }
  quantity(id: string) { return By.css(`[data-testid="qty-value-${id}"]`); }

  async unitPrice(id: string): Promise<number> {
    return parseAmount(await this.ui.text(By.css(`[data-testid="cart-item-price-${id}"]`)));
  }

  async lineTotal(id: string): Promise<number> {
    return parseAmount(await this.ui.text(By.css(`[data-testid="line-total-${id}"]`)));
  }

  async increaseQuantity(id: string): Promise<void> {
    await this.ui.click(By.css(`[data-testid="qty-increase-${id}"]`));
  }

  async remove(id: string): Promise<void> {
    await this.ui.click(By.css(`[data-testid="remove-${id}"]`));
  }
}
