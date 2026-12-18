package __PKG__.components;

import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.AriaRole;

/**
 * Example component object for a part that appears on many pages, such as the top menu.
 * Pages use components, so the same locators are never written twice.
 */
public class HeaderComponent {

    private final Locator root;

    public HeaderComponent(Page page) {
        this.root = page.locator("header, [role=banner], nav").first();
    }

    public Locator link(String name) {
        return root.getByRole(AriaRole.LINK, new Locator.GetByRoleOptions().setName(name));
    }

    public void openMenu(String name) {
        link(name).click();
    }
}
