package __PKG__.pages.sampleshop;

import __PKG__.pages.BasePage;
import __PKG__.utils.MathUtils;
import __PKG__.utils.StringUtils;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import java.math.BigDecimal;

/**
 * Sample only. The cart page with one row per product.
 * Methods that read values return plain data (numbers, text) so tests can compare them.
 */
public class CartPage extends BasePage {

    public final Locator emptyCartMessage;

    public CartPage(Page page) {
        super(page);
        emptyCartMessage = page.getByTestId("empty-cart");
    }

    @Override
    protected String path() {
        return ShopUrl.of("cart.html");
    }

    public Locator itemName(String id) {
        return page.getByTestId("cart-item-name-" + id);
    }

    public Locator quantity(String id) {
        return page.getByTestId("qty-value-" + id);
    }

    public BigDecimal unitPrice(String id) {
        return amount(ui.text(page.getByTestId("cart-item-price-" + id)));
    }

    public BigDecimal lineTotal(String id) {
        return amount(ui.text(page.getByTestId("line-total-" + id)));
    }

    public void increaseQuantity(String id) {
        ui.click(page.getByTestId("qty-increase-" + id), "Increase quantity");
    }

    public void remove(String id) {
        ui.click(page.getByTestId("remove-" + id), "Remove item");
    }

    private static BigDecimal amount(String text) {
        return MathUtils.round(BigDecimal.valueOf(StringUtils.parseAmount(text)), 2);
    }
}
