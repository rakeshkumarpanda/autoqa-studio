const { test: base, expect } = require('./test-fixtures');
const { ShopLoginPage } = require('../pages/sample-shop/shop-login-page');
const { ProductsPage } = require('../pages/sample-shop/products-page');
const { CartPage } = require('../pages/sample-shop/cart-page');

/**
 * Sample only. Adds the sample shop page objects to the standard fixtures.
 * Every test gets a new browser context, so each test has its own session and its own cart.
 */

  
  
  

const test = base.extend ({
  shopLogin: async ({ page }, use) => { await use(new ShopLoginPage(page)); },
  products: async ({ page }, use) => { await use(new ProductsPage(page)); },
  cart: async ({ page }, use) => { await use(new CartPage(page)); },
});

module.exports = { test, expect };
