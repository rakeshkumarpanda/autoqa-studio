package __PKG__.components.sampleshop;

import __PKG__.actions.ElementActions;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;

/**
 * Sample only. The shop's top bar, which is on every page after sign in.
 * A component holds the locators for one part of the screen, so pages share it
 * instead of repeating the same locators.
 */
public class ShopHeader {

    public final Locator searchBox;
    public final Locator searchButton;
    public final Locator cartLink;
    public final Locator cartCount;
    public final Locator userName;

    private final ElementActions ui;

    public ShopHeader(Page page) {
        this.ui = new ElementActions(page);
        searchBox = page.getByTestId("header-search");
        searchButton = page.getByTestId("header-search-button");
        cartLink = page.getByTestId("cart-link");
        cartCount = page.getByTestId("cart-count");
        userName = page.getByTestId("user-name");
    }

    public void search(String term) {
        ui.fill(searchBox, term, "search box");
        ui.click(searchButton, "Search button");
    }

    public void openCart() {
        ui.click(cartLink, "Cart link");
    }
}
