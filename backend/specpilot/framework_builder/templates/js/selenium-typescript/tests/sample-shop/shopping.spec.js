const assert = require('node:assert/strict');
const { useBrowser } = require('../../src/fixtures/test-hooks');
const { setting } = require('../../src/config/config');
const { ShopLoginPage } = require('../../src/pages/sample-shop/shop-login-page');
const { ProductsPage } = require('../../src/pages/sample-shop/products-page');
const { CartPage } = require('../../src/pages/sample-shop/cart-page');
const { readCsv } = require('../../src/utils/files/csv-utils');
const { lineTotal } = require('../../src/utils/math-utils');

/**
 * SAMPLE TESTS. Read these first to see how the framework fits together, then delete the
 * sample-shop folders (tests, pages, components) and the SAMPLE_* settings.
 *
 * How one test runs, start to finish:
 *  1. .mocharc.js loads the tests and the reporter. src/config/config.ts reads the settings.
 *  2. useBrowser() (src/fixtures/test-hooks.ts) starts a new browser for each test through
 *     src/browser/browser-factory.ts, and closes it afterwards.
 *  3. Page objects (src/pages/sample-shop) hold the locators and call UiActions
 *     (src/actions/ui-actions.ts), which waits for each element before it acts.
 *  4. The test checks the result with assert. Page objects never assert.
 *  5. On failure the hook saves a screenshot. src/reporting/mocha-reporter.ts writes
 *     reports/report.html, reports/results.json and reports/junit.xml.
 *
 * Run only these tests: npm run test:sample
 */

const shopUser = setting('SAMPLE_USERNAME');
const shopPassword = setting('SAMPLE_PASSWORD');

// Data-driven example: one test per row of test-data/sample-shop-products.csv
const productRows = readCsv('test-data/sample-shop-products.csv');

describe('Sample shop', function () {
  const browser = useBrowser();
  let products;
  let cart;

  beforeEach(async function () {
    if (!shopUser || !shopPassword) this.skip();
    // Every sample test starts signed in on the product list.
    products = new ProductsPage(browser.driver);
    cart = new CartPage(browser.driver);
    await new ShopLoginPage(browser.driver).signIn(shopUser, shopPassword);
    await products.waitUntilLoaded();
  });

  it('signed-in shopper sees the product list @smoke @sample', async function () {
    assert.notEqual(await browser.ui.text(products.header.userName), '');
    assert.match(await browser.ui.text(products.resultCount), /products/);
  });

  it('search finds a product by name @regression @sample', async function () {
    await products.header.search('jacket');
    await browser.ui.waitForText(products.resultCount, /1 product/);
    assert.equal(await browser.ui.text(products.productName('105')), 'Urban Denim Jacket');
  });

  for (const item of productRows) {
    it(`add ${item.name} to the cart and change the quantity @regression @sample`, async function () {
      await products.addToCart(item.id);
      await products.header.waitForCartCount('1');

      await products.header.openCart();
      assert.equal(await browser.ui.text(cart.itemName(item.id)), item.name);
      assert.equal(await cart.unitPrice(item.id), Number(item.price));

      await cart.increaseQuantity(item.id);
      await browser.ui.waitForText(cart.quantity(item.id), '2');
      // The expected total is worked out with the math utils, not typed in by hand.
      assert.equal(await cart.lineTotal(item.id), lineTotal(Number(item.price), 2));
    });
  }

  it('removing the only item empties the cart @regression @sample', async function () {
    const first = productRows[0];
    await products.addToCart(first.id);
    await products.header.waitForCartCount('1');
    await products.header.openCart();
    await cart.remove(first.id);
    await browser.ui.waitForVisible(cart.emptyCartMessage);
    // The shop hides the cart badge when the cart is empty.
    await browser.ui.waitForHidden(products.header.cartCount);
  });
});
