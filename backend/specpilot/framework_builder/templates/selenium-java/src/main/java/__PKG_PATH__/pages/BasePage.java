package __PKG__.pages;

import __PKG__.actions.BrowserActions;
import __PKG__.actions.ElementActions;
import org.openqa.selenium.WebDriver;

/**
 * Shared base for page objects. Keep it small: navigation and the action helpers only.
 * Page objects hold locators and user actions. Assertions stay in the tests.
 */
public abstract class BasePage {

    protected final WebDriver driver;
    protected final ElementActions ui;
    protected final BrowserActions browser;

    protected BasePage(WebDriver driver) {
        this.driver = driver;
        this.ui = new ElementActions(driver);
        this.browser = new BrowserActions(driver);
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
