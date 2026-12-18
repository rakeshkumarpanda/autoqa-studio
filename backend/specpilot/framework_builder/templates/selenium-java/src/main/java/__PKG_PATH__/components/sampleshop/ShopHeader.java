package __PKG__.components.sampleshop;

import __PKG__.actions.ElementActions;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the locators for one part of the screen, so pages share it
 * instead of repeating the same locators.
 */
public class ShopHeader {

    public static final By SEARCH_BOX = By.cssSelector("[data-testid='header-search']");
    public static final By SEARCH_BUTTON = By.cssSelector("[data-testid='header-search-button']");
    public static final By CART_LINK = By.cssSelector("[data-testid='cart-link']");
    public static final By CART_COUNT = By.cssSelector("[data-testid='cart-count']");
    public static final By USER_NAME = By.cssSelector("[data-testid='user-name']");

    private final ElementActions ui;

    public ShopHeader(WebDriver driver) {
        this.ui = new ElementActions(driver);
    }

    public void search(String term) {
        ui.type(SEARCH_BOX, term);
        ui.click(SEARCH_BUTTON);
    }

    public void openCart() {
        ui.click(CART_LINK);
    }

    public String userName() {
        return ui.text(USER_NAME);
    }

    /** Waits for the cart badge to show the expected number. */
    public void waitForCartCount(String expected) {
        ui.waitForExactText(CART_COUNT, expected);
    }

    /** The shop hides the cart badge when the cart is empty. */
    public void waitForCartBadgeHidden() {
        ui.waitForHidden(CART_COUNT);
    }
}
