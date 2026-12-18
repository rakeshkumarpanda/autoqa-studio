import { test as base, expect } from './test-fixtures';
import { ShopLoginPage } from '../pages/sample-shop/shop-login-page';
import { ProductsPage } from '../pages/sample-shop/products-page';
import { CartPage } from '../pages/sample-shop/cart-page';

/**
 * Sample only. Adds the sample shop page objects to the standard fixtures.
 * Every test gets a new browser context, so each test has its own session and its own cart.
 */
type SampleFixtures = {
  shopLogin: ShopLoginPage;
  products: ProductsPage;
  cart: CartPage;
};

export const test = base.extend<SampleFixtures>({
  shopLogin: async ({ page }, use) => { await use(new ShopLoginPage(page)); },
  products: async ({ page }, use) => { await use(new ProductsPage(page)); },
  cart: async ({ page }, use) => { await use(new CartPage(page)); },
});

export { expect };
