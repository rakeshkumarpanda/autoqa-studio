import type { Locator, Page } from '@playwright/test';
import { BasePage } from '../base-page';
import { parseAmount } from '../../utils/string-utils';
import { shopUrl } from './shop-url';

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values return plain data (numbers, text) so tests can compare them.
 */
export class CartPage extends BasePage {
  protected readonly path = shopUrl('cart.html');

  readonly emptyCartMessage: Locator;

  constructor(page: Page) {
    super(page);
    this.emptyCartMessage = page.getByTestId('empty-cart');
  }

  row(id: string): Locator { return this.page.getByTestId(`cart-item-${id}`); }
  itemName(id: string): Locator { return this.page.getByTestId(`cart-item-name-${id}`); }
  quantity(id: string): Locator { return this.page.getByTestId(`qty-value-${id}`); }

  async unitPrice(id: string): Promise<number> {
    return parseAmount(await this.ui.text(this.page.getByTestId(`cart-item-price-${id}`)));
  }

  async lineTotal(id: string): Promise<number> {
    return parseAmount(await this.ui.text(this.page.getByTestId(`line-total-${id}`)));
  }

  async increaseQuantity(id: string): Promise<void> {
    await this.ui.click(this.page.getByTestId(`qty-increase-${id}`), 'Increase quantity');
  }

  async remove(id: string): Promise<void> {
    await this.ui.click(this.page.getByTestId(`remove-${id}`), 'Remove item');
  }
}
