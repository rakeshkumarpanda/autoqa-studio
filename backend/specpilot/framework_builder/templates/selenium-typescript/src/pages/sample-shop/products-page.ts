import { By, type WebDriver } from 'selenium-webdriver';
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
  readonly productGrid = By.css('[data-testid="product-grid"]');
  readonly resultCount = By.css('[data-testid="result-count"]');

  constructor(driver: WebDriver) {
    super(driver);
    this.header = new ShopHeader(driver);
  }

  productName(id: string) { return By.css(`[data-testid="product-name-${id}"]`); }

  async waitUntilLoaded(): Promise<void> {
    await this.ui.waitForVisible(this.productGrid);
  }

  async addToCart(id: string): Promise<void> {
    await this.ui.click(By.css(`[data-testid="add-to-cart-${id}"]`));
  }
}
