const { test, expect } = require('../../src/fixtures/sample-shop-fixtures');
const { setting } = require('../../src/config/config');
const { readCsv } = require('../../src/utils/files/csv-utils');
const { lineTotal } = require('../../src/utils/math-utils');

/**
 * SAMPLE TESTS. Read these first to see how the framework fits together, then delete the
 * sample-shop folders (tests, pages, components, fixtures) and the SAMPLE_* settings.
 *
 * How one test runs, start to finish:
 *  1. playwright.config.ts reads settings from src/config/config.ts and picks the browser
 *     from src/browser/browser-factory.ts.
 *  2. The test asks for page objects by name (shopLogin, products, cart).
 *     src/fixtures/sample-shop-fixtures.ts creates them, fresh for each test.
 *  3. Page objects (src/pages/sample-shop) hold the locators and call UiActions
 *     (src/actions/ui-actions.ts), so each action becomes a named step in the report.
 *  4. The test checks the result with expect(). Page objects never assert.
 *  5. src/reporting/playwright-reporter.ts collects results, screenshots and traces, and writes
 *     reports/report.html, reports/results.json and reports/junit.xml.
 *
 * Run only these tests: npx playwright test --grep @sample
 */

const shopUser = setting('SAMPLE_USERNAME');
const shopPassword = setting('SAMPLE_PASSWORD');

// Data-driven example: one test per row of test-data/sample-shop-products.csv
const productRows = readCsv('test-data/sample-shop-products.csv');

test.describe('Sample shop', () => {
  test.skip(!shopUser || !shopPassword, 'Set SAMPLE_USERNAME and SAMPLE_PASSWORD in environments/<env>.env');

  test.beforeEach(async ({ shopLogin, products }) => {
    // Every sample test starts signed in on the product list.
    await shopLogin.signIn(shopUser, shopPassword);
    await expect(products.productGrid).toBeVisible();
  });

  test('signed-in shopper sees the product list @smoke @sample', async ({ products }) => {
    await expect(products.header.userName).not.toBeEmpty();
    await expect(products.resultCount).toContainText('products');
  });

  test('search finds a product by name @regression @sample', async ({ products }) => {
    await products.header.search('jacket');
    await expect(products.resultCount).toHaveText(/1 product/);
    await expect(products.productName('105')).toHaveText('Urban Denim Jacket');
  });

  for (const item of productRows) {
    test(`add ${item.name} to the cart and change the quantity @regression @sample`, async ({ products, cart }) => {
      await products.addToCart(item.id);
      await expect(products.header.cartCount).toHaveText('1');

      await products.header.openCart();
      await expect(cart.itemName(item.id)).toHaveText(item.name);
      expect(await cart.unitPrice(item.id)).toBe(Number(item.price));

      await cart.increaseQuantity(item.id);
      await expect(cart.quantity(item.id)).toHaveText('2');
      // The expected total is worked out with the math utils, not typed in by hand.
      await expect.poll(() => cart.lineTotal(item.id)).toBe(lineTotal(Number(item.price), 2));
    });
  }

  test('removing the only item empties the cart @regression @sample', async ({ products, cart }) => {
    const first = productRows[0];
    await products.addToCart(first.id);
    await products.header.openCart();
    await cart.remove(first.id);
    await expect(cart.emptyCartMessage).toBeVisible();
    // The shop hides the cart badge when the cart is empty.
    await expect(products.header.cartCount).toBeHidden();
  });
});
