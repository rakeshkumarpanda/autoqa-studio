package __PKG__.pages;

import __PKG__.actions.BrowserActions;
import __PKG__.actions.ElementActions;
import com.microsoft.playwright.Page;

/**
 * Shared base for page objects. Keep it small: navigation and the action helpers only.
 * Page objects hold locators and user actions. Assertions stay in the tests.
 */
public abstract class BasePage {

    protected final Page page;
    protected final ElementActions ui;
    protected final BrowserActions browser;

    protected BasePage(Page page) {
        this.page = page;
        this.ui = new ElementActions(page);
        this.browser = new BrowserActions(page);
    }

    /** Path of this page relative to BASE_URL, for example "login". */
    protected abstract String path();

    public void open() {
        browser.open(path());
    }

    public String title() {
        return browser.title();
    }
}
