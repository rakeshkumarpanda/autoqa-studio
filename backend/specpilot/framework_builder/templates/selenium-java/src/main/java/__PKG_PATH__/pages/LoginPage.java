package __PKG__.pages;

import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/**
 * Example page object for a sign-in screen. Change the path and locators to match your application.
 * Locators prefer data-testid, id and name, then CSS. XPath only when nothing else works.
 */
public class LoginPage extends BasePage {

    public static final By USERNAME_INPUT = By.cssSelector("[data-testid='username'], #username, input[name='username'], input[type='email']");
    public static final By PASSWORD_INPUT = By.cssSelector("[data-testid='password'], #password, input[type='password']");
    public static final By LOGIN_BUTTON = By.cssSelector("[data-testid='login-button'], button[type='submit'], input[type='submit']");
    public static final By ERROR_MESSAGE = By.cssSelector("[role='alert']:not(.hidden), .error, .alert-error");

    public LoginPage(WebDriver driver) {
        super(driver);
    }

    /** Where the sign-in form is, relative to BASE_URL. Set LOGIN_PATH when it is not the start page. */
    @Override
    protected String path() {
        String path = System.getenv("LOGIN_PATH");
        return path == null ? "" : path;
    }

    public void login(String username, String password) {
        ui.type(USERNAME_INPUT, username);
        ui.type(PASSWORD_INPUT, password);
        ui.click(LOGIN_BUTTON);
    }

    public void waitUntilSignedIn() {
        ui.waitForHidden(PASSWORD_INPUT);
    }

    public String errorMessage() {
        return ui.text(ERROR_MESSAGE);
    }
}
