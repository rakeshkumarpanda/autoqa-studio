package __PKG__.tests.sampleshop;

import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;
import static org.testng.Assert.assertEquals;

import __PKG__.base.BaseTest;
import __PKG__.pages.sampleshop.CartPage;
import __PKG__.pages.sampleshop.ProductsPage;
import __PKG__.pages.sampleshop.ShopLoginPage;
import __PKG__.utils.MathUtils;
import __PKG__.utils.files.CsvUtils;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import org.testng.SkipException;
import org.testng.annotations.DataProvider;
import org.testng.annotations.Test;

/**
 * SAMPLE TESTS. Read these first to see how the framework fits together, then delete the
 * sampleshop packages (tests, pages, components) and the SAMPLE_* settings.
 *
 * How one test runs, start to finish:
 *  1. testng.xml picks the test classes and adds the listeners (report, retry, group filter).
 *     Config reads the settings from -D options, variables and environments/<env>.env.
 *  2. BaseTest opens a new browser context and page for each test through PlaywrightManager,
 *     which starts the browser with BrowserFactory.
 *  3. Page objects (pages.sampleshop) hold the locators and call ElementActions and BrowserActions,
 *     so each action becomes a named step in the report.
 *  4. The test checks the result with assertThat or TestNG asserts. Page objects never assert.
 *  5. On failure BaseTest saves a screenshot and a trace. ReportListener writes reports/report.html,
 *     reports/results.json and reports/junit.xml.
 *
 * Run only these tests: mvn test -Dgroups=sample   (Gradle: gradle test -Dgroups=sample)
 */
public class ShoppingTest extends BaseTest {

    private static final Path PRODUCTS_FILE = Path.of("test-data", "sample-shop-products.csv");

    /**
     * Every sample test starts signed in on the product list. Each test has its own context and cart.
     * Tests run in parallel on one instance of this class, so page objects are local variables,
     * never fields: page() already returns the page of the current thread.
     */
    private ProductsPage signInToShop() {
        String username = config.text("SAMPLE_USERNAME", "");
        String password = config.text("SAMPLE_PASSWORD", "");
        if (username.isEmpty() || password.isEmpty()) {
            throw new SkipException("Set SAMPLE_USERNAME and SAMPLE_PASSWORD in environments/<env>.env");
        }
        new ShopLoginPage(page()).signIn(username, password);
        ProductsPage products = new ProductsPage(page());
        assertThat(products.productGrid).isVisible();
        return products;
    }

    /** Data-driven example: one test per row of test-data/sample-shop-products.csv. */
    @DataProvider(name = "products")
    public Object[][] productRows() {
        List<Map<String, String>> rows = CsvUtils.read(PRODUCTS_FILE);
        return rows.stream().map(row -> new Object[] {row}).toArray(Object[][]::new);
    }

    @Test(groups = {"smoke", "sample"}, description = "signed-in shopper sees the product list")
    public void shopperSeesProductList() {
        ProductsPage products = signInToShop();
        assertThat(products.header.userName).not().isEmpty();
        assertThat(products.resultCount).containsText("products");
    }

    @Test(groups = {"regression", "sample"}, description = "search finds a product by name")
    public void searchFindsProduct() {
        ProductsPage products = signInToShop();
        products.header.search("jacket");
        assertThat(products.resultCount).hasText(Pattern.compile("1 product"));
        assertThat(products.productName("105")).hasText("Urban Denim Jacket");
    }

    @Test(groups = {"regression", "sample"}, dataProvider = "products", description = "add a product to the cart and change the quantity")
    public void addToCartAndChangeQuantity(Map<String, String> item) {
        ProductsPage products = signInToShop();
        CartPage cart = new CartPage(page());
        String id = item.get("id");
        products.addToCart(id);
        assertThat(products.header.cartCount).hasText("1");

        products.header.openCart();
        assertThat(cart.itemName(id)).hasText(item.get("name"));
        assertEquals(cart.unitPrice(id), MathUtils.money(item.get("price")));

        cart.increaseQuantity(id);
        assertThat(cart.quantity(id)).hasText("2");
        // The expected total is worked out with the math utils, not typed in by hand.
        assertEquals(cart.lineTotal(id), MathUtils.lineTotal(MathUtils.money(item.get("price")), 2));
    }

    @Test(groups = {"regression", "sample"}, description = "removing the only item empties the cart")
    public void removingOnlyItemEmptiesCart() {
        ProductsPage products = signInToShop();
        CartPage cart = new CartPage(page());
        Map<String, String> first = CsvUtils.read(PRODUCTS_FILE).get(0);
        products.addToCart(first.get("id"));
        assertThat(products.header.cartCount).hasText("1");
        products.header.openCart();
        cart.remove(first.get("id"));
        assertThat(cart.emptyCartMessage).isVisible();
        // The shop hides the cart badge when the cart is empty.
        assertThat(products.header.cartCount).isHidden();
    }
}
