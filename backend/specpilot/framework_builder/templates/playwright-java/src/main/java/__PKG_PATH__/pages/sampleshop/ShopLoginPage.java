package __PKG__.pages.sampleshop;

import __PKG__.pages.BasePage;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses ElementActions (actions package) for each step,
 * so every click and fill shows as a named step in the report.
 */
public class ShopLoginPage extends BasePage {

    public final Locator usernameInput;
    public final Locator passwordInput;
    public final Locator loginButton;

    public ShopLoginPage(Page page) {
        super(page);
        usernameInput = page.getByTestId("username");
        passwordInput = page.getByTestId("password");
        loginButton = page.getByTestId("login-button");
    }

    @Override
    protected String path() {
        return ShopUrl.of("");
    }

    public void signIn(String username, String password) {
        open();
        ui.fill(usernameInput, username, "username");
        ui.fill(passwordInput, password, "password");
        ui.click(loginButton, "Login button");
    }
}
