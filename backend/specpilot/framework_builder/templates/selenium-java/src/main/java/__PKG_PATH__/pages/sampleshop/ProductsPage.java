package __PKG__.pages.sampleshop;

import __PKG__.components.sampleshop.ShopHeader;
import __PKG__.pages.BasePage;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/**
 * Sample only. The product list shown after sign in.
 * The page owns its locators and actions. It does not check results: the test does that.
 */
public class ProductsPage extends BasePage {

    public static final By PRODUCT_GRID = By.cssSelector("[data-testid='product-grid']");
    public static final By RESULT_COUNT = By.cssSelector("[data-testid='result-count']");

    public final ShopHeader header;

    public ProductsPage(WebDriver driver) {
        super(driver);
        this.header = new ShopHeader(driver);
    }

    @Override
    protected String path() {
        return ShopUrl.of("products.html");
    }

    public void waitUntilLoaded() {
        ui.waitForVisible(PRODUCT_GRID);
    }

    public String resultCount() {
        return ui.text(RESULT_COUNT);
    }

    public void waitForResultCount(String part) {
        ui.waitForText(RESULT_COUNT, part);
    }

    public String productName(String id) {
        return ui.text(By.cssSelector("[data-testid='product-name-" + id + "']"));
    }

    public void addToCart(String id) {
        ui.click(By.cssSelector("[data-testid='add-to-cart-" + id + "']"));
    }
}
