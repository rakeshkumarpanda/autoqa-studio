package __PKG__.tests.login;

import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;

import __PKG__.base.BaseTest;
import __PKG__.pages.LoginPage;
import java.util.regex.Pattern;
import org.testng.SkipException;
import org.testng.annotations.Test;

/**
 * Example tests. They show the pattern: the base test gives the page, page objects do the actions,
 * the test does the checks. Replace them with your own. Groups choose suites: mvn test -Dgroups=smoke
 */
public class LoginTest extends BaseTest {

    @Test(groups = {"smoke"}, description = "home page opens")
    public void homePageOpens() {
        new LoginPage(page()).open();
        assertThat(page()).hasTitle(Pattern.compile(".+"));
    }

    @Test(groups = {"smoke", "regression"}, description = "user can sign in with a valid account")
    public void userCanSignIn() {
        requireAccount();
        LoginPage loginPage = new LoginPage(page());
        loginPage.open();
        loginPage.login(config.username(), config.password());
        assertThat(loginPage.passwordInput).isHidden();
    }

    @Test(groups = {"regression"}, description = "wrong password shows an error")
    public void wrongPasswordShowsError() {
        requireAccount();
        LoginPage loginPage = new LoginPage(page());
        loginPage.open();
        loginPage.login(config.username(), "wrong-password-123");
        assertThat(loginPage.errorMessage).isVisible();
    }

    private void requireAccount() {
        if (config.username().isEmpty()) {
            throw new SkipException("Set TEST_USERNAME and TEST_PASSWORD in .env to run this test");
        }
    }
}
