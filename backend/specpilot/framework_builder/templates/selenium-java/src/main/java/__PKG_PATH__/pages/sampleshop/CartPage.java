package __PKG__.pages.sampleshop;

import __PKG__.pages.BasePage;
import __PKG__.utils.MathUtils;
import __PKG__.utils.StringUtils;
import java.math.BigDecimal;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values return plain data (numbers, text) so tests can compare them.
 */
public class CartPage extends BasePage {

    public static final By EMPTY_CART_MESSAGE = By.cssSelector("[data-testid='empty-cart']");

    public CartPage(WebDriver driver) {
        super(driver);
    }

    @Override
    protected String path() {
        return ShopUrl.of("cart.html");
    }

    private static By testId(String value) {
        return By.cssSelector("[data-testid='" + value + "']");
    }

    public String itemName(String id) {
        return ui.text(testId("cart-item-name-" + id));
    }

    public BigDecimal unitPrice(String id) {
        return amount(ui.text(testId("cart-item-price-" + id)));
    }

    public BigDecimal lineTotal(String id) {
        return amount(ui.text(testId("line-total-" + id)));
    }

    public void increaseQuantity(String id) {
        ui.click(testId("qty-increase-" + id));
    }

    public void waitForQuantity(String id, String expected) {
        ui.waitForExactText(testId("qty-value-" + id), expected);
    }

    public void remove(String id) {
        ui.click(testId("remove-" + id));
    }

    public void waitUntilEmpty() {
        ui.waitForVisible(EMPTY_CART_MESSAGE);
    }

    private static BigDecimal amount(String text) {
        return MathUtils.round(BigDecimal.valueOf(StringUtils.parseAmount(text)), 2);
    }
}
