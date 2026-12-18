package __PKG__.pages.sampleshop;

import __PKG__.components.sampleshop.ShopHeader;
import __PKG__.pages.BasePage;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;

/**
 * Sample only. The product list shown after sign in.
 * The page owns its locators and actions. It does not check results: the test does that.
 */
public class ProductsPage extends BasePage {

    public final ShopHeader header;
    public final Locator productGrid;
    public final Locator resultCount;

    public ProductsPage(Page page) {
        super(page);
        header = new ShopHeader(page);
        productGrid = page.getByTestId("product-grid");
        resultCount = page.getByTestId("result-count");
    }

    @Override
    protected String path() {
        return ShopUrl.of("products.html");
    }

    public Locator productName(String id) {
        return page.getByTestId("product-name-" + id);
    }

    public void addToCart(String id) {
        ui.click(page.getByTestId("add-to-cart-" + id), "Add to cart (product " + id + ")");
    }
}
