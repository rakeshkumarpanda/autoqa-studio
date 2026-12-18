package __PKG__.pages;

import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.AriaRole;
import java.util.regex.Pattern;

/**
 * Example page object for a sign-in screen. Change the path and locators to match your application.
 * Locators prefer what the user sees (label, role, text), then data-testid, then CSS.
 */
public class LoginPage extends BasePage {

    public final Locator usernameInput;
    public final Locator passwordInput;
    public final Locator loginButton;
    public final Locator errorMessage;

    public LoginPage(Page page) {
        super(page);
        usernameInput = page.getByLabel(Pattern.compile("user ?name|email", Pattern.CASE_INSENSITIVE)).first();
        passwordInput = page.getByLabel(Pattern.compile("password", Pattern.CASE_INSENSITIVE)).first();
        loginButton = page.getByRole(AriaRole.BUTTON, new Page.GetByRoleOptions().setName(Pattern.compile("log ?in|sign ?in", Pattern.CASE_INSENSITIVE))).first();
        errorMessage = page.getByRole(AriaRole.ALERT).first();
    }

    /** Where the sign-in form is, relative to BASE_URL. Set LOGIN_PATH when it is not the start page. */
    @Override
    protected String path() {
        String path = System.getenv("LOGIN_PATH");
        return path == null ? "" : path;
    }

    public void login(String username, String password) {
        ui.fill(usernameInput, username, "username");
        ui.fill(passwordInput, password, "password");
        ui.click(loginButton, "Login button");
    }
}
