import { ShopLoginPage } from '../../../src/pages/sample-shop/shop-login-page';
import { ProductsPage } from '../../../src/pages/sample-shop/products-page';
import { CartPage } from '../../../src/pages/sample-shop/cart-page';
import { lineTotal } from '../../../src/utils/math-utils';

/**
 * SAMPLE TESTS. Read these first to see how the framework fits together, then delete the
 * sample-shop folders (tests, pages, components) and the SAMPLE_* settings.
 *
 * How one test runs, start to finish:
 *  1. cypress.config.ts reads settings from src/config/config.ts, sets the browser options from
 *     src/browser/browser-factory.ts and passes values to the tests (env for secrets, expose for the rest).
 *  2. Page objects (src/pages/sample-shop) hold the selectors and call the ui helpers
 *     (src/actions/ui-actions.ts). Cypress retries each command, so there are no fixed waits.
 *  3. The test checks the result with should(). Page objects never assert.
 *  4. After the run, src/reporting/cypress-reporter.ts writes reports/report.html,
 *     reports/results.json and reports/junit.xml, with screenshots of failures.
 *
 * Run only these tests: npm run test:sample
 */

type ProductRow = { id: string; name: string; price: string };

// Data-driven example: one test per row of test-data/sample-shop-products.csv (loaded in cypress.config.ts)
const productRows = (Cypress.expose('SAMPLE_PRODUCTS') || []) as ProductRow[];

describe('Sample shop', () => {
  const shopLogin = new ShopLoginPage();
  const products = new ProductsPage();
  const cart = new CartPage();

  beforeEach(() => {
    // Every sample test starts signed in on the product list. Each test has its own session and cart.
    cy.env(['SAMPLE_USERNAME', 'SAMPLE_PASSWORD']).then(({ SAMPLE_USERNAME, SAMPLE_PASSWORD }) => {
      shopLogin.signIn(SAMPLE_USERNAME, SAMPLE_PASSWORD);
    });
    cy.get(products.productGrid).should('be.visible');
  });

  it('signed-in shopper sees the product list @smoke @sample', () => {
    cy.get(products.header.userName).should('not.be.empty');
    cy.get(products.resultCount).should('contain.text', 'products');
  });

  it('search finds a product by name @regression @sample', () => {
    products.header.search('jacket');
    cy.get(products.resultCount).should('contain.text', '1 product');
    cy.get(products.productName('105')).should('have.text', 'Urban Denim Jacket');
  });

  productRows.forEach((item) => {
    it(`add ${item.name} to the cart and change the quantity @regression @sample`, () => {
      products.addToCart(item.id);
      cy.get(products.header.cartCount).should('have.text', '1');

      products.header.openCart();
      cy.get(cart.itemName(item.id)).should('have.text', item.name);
      cart.unitPrice(item.id).should('eq', Number(item.price));

      cart.increaseQuantity(item.id);
      cy.get(cart.quantity(item.id)).should('have.text', '2');
      // The expected total is worked out with the math utils, not typed in by hand.
      cart.lineTotal(item.id).should('eq', lineTotal(Number(item.price), 2));
    });
  });

  it('removing the only item empties the cart @regression @sample', () => {
    const first = productRows[0];
    products.addToCart(first.id);
    cy.get(products.header.cartCount).should('have.text', '1');
    products.header.openCart();
    cart.remove(first.id);
    cy.get(cart.emptyCartMessage).should('be.visible');
    // The shop hides the cart badge when the cart is empty.
    cy.get(products.header.cartCount).should('not.be.visible');
  });
});
