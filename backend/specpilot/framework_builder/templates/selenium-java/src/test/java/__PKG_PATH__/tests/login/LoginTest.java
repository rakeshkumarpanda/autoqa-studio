package __PKG__.tests.login;

import static org.testng.Assert.assertFalse;

import __PKG__.base.BaseTest;
import __PKG__.pages.LoginPage;
import org.testng.SkipException;
import org.testng.annotations.Test;

/**
 * Example tests. They show the pattern: the base test gives the browser, page objects do the actions,
 * the test does the checks. Replace them with your own. Groups choose suites: mvn test -Dgroups=smoke
 */
public class LoginTest extends BaseTest {

    @Test(groups = {"smoke"}, description = "home page opens")
    public void homePageOpens() {
        LoginPage page = new LoginPage(driver());
        page.open();
        assertFalse(page.title().isBlank(), "The page should have a title");
    }

    @Test(groups = {"smoke", "regression"}, description = "user can sign in with a valid account")
    public void userCanSignIn() {
        requireAccount();
        LoginPage page = new LoginPage(driver());
        page.open();
        page.login(config.username(), config.password());
        page.waitUntilSignedIn();
    }

    @Test(groups = {"regression"}, description = "wrong password shows an error")
    public void wrongPasswordShowsError() {
        requireAccount();
        LoginPage page = new LoginPage(driver());
        page.open();
        page.login(config.username(), "wrong-password-123");
        assertFalse(page.errorMessage().isBlank(), "An error message should be shown");
    }

    private void requireAccount() {
        if (config.username().isEmpty()) {
            throw new SkipException("Set TEST_USERNAME and TEST_PASSWORD in .env to run this test");
        }
    }
}
