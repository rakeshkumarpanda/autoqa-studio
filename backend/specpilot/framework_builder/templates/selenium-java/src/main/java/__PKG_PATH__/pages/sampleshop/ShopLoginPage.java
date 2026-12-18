package __PKG__.pages.sampleshop;

import __PKG__.pages.BasePage;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/**
 * Sample only. Sign-in page of the practice shop.
 * Flow: the test calls signIn(), which uses ElementActions (actions package) for each step.
 * ElementActions waits for every element before it acts, so tests never need fixed waits.
 */
public class ShopLoginPage extends BasePage {

    public static final By USERNAME_INPUT = By.cssSelector("[data-testid='username']");
    public static final By PASSWORD_INPUT = By.cssSelector("[data-testid='password']");
    public static final By LOGIN_BUTTON = By.cssSelector("[data-testid='login-button']");

    public ShopLoginPage(WebDriver driver) {
        super(driver);
    }

    @Override
    protected String path() {
        return ShopUrl.of("");
    }

    public void signIn(String username, String password) {
        open();
        ui.type(USERNAME_INPUT, username);
        ui.type(PASSWORD_INPUT, password);
        ui.click(LOGIN_BUTTON);
    }
}
