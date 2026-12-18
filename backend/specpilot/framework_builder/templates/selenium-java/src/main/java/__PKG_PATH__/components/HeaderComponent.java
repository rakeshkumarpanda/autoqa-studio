package __PKG__.components;

import __PKG__.actions.ElementActions;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same locators are never written twice.
 */
public class HeaderComponent {

    public static final By ROOT = By.cssSelector("header, [role='banner'], nav");
    private final ElementActions ui;

    public HeaderComponent(WebDriver driver) {
        this.ui = new ElementActions(driver);
    }

    public void openMenu(String linkText) {
        ui.click(By.xpath("//header//a[normalize-space()='" + linkText + "'] | //nav//a[normalize-space()='" + linkText + "']"));
    }

    public boolean isShown() {
        return ui.isVisible(ROOT);
    }
}
