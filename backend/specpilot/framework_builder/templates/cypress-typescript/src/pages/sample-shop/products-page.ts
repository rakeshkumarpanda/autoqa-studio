import { BasePage } from '../base-page';
import { ShopHeader } from '../../components/sample-shop/shop-header';
import { shopUrl } from './shop-url';

/**
 * Sample only. The product list shown after sign in.
 * The page owns its selectors and actions. It does not check results: the test does that.
 */
export class ProductsPage extends BasePage {
  protected readonly path = shopUrl('products.html');

  readonly header = new ShopHeader();
  readonly productGrid = '[data-testid="product-grid"]';
  readonly resultCount = '[data-testid="result-count"]';

  productName(id: string) { return `[data-testid="product-name-${id}"]`; }

  addToCart(id: string) {
    return this.ui.click(`[data-testid="add-to-cart-${id}"]`);
  }
}
