import type { Locator, Page } from '@playwright/test';
import { BasePage } from '../base-page';
import { ShopHeader } from '../../components/sample-shop/shop-header';
import { shopUrl } from './shop-url';

/**
 * Sample only. The product list shown after sign in.
 * The page owns its locators and actions. It does not check results: the test does that.
 */
export class ProductsPage extends BasePage {
  protected readonly path = shopUrl('products.html');

  readonly header: ShopHeader;
  readonly productGrid: Locator;
  readonly resultCount: Locator;

  constructor(page: Page) {
    super(page);
    this.header = new ShopHeader(page);
    this.productGrid = page.getByTestId('product-grid');
    this.resultCount = page.getByTestId('result-count');
  }

  productCard(id: string): Locator {
    return this.page.getByTestId(`product-card-${id}`);
  }

  productName(id: string): Locator {
    return this.page.getByTestId(`product-name-${id}`);
  }

  async addToCart(id: string): Promise<void> {
    await this.ui.click(this.page.getByTestId(`add-to-cart-${id}`), `Add to cart (product ${id})`);
  }
}
