package __PKG__.base;

import __PKG__.browser.DriverManager;
import __PKG__.config.Config;
import __PKG__.reporting.Attachments;
import java.nio.charset.StandardCharsets;
import org.openqa.selenium.OutputType;
import org.openqa.selenium.TakesScreenshot;
import org.openqa.selenium.WebDriver;
import org.testng.ITestResult;
import org.testng.annotations.AfterMethod;
import org.testng.annotations.BeforeMethod;

/**
 * The only base class for tests. It gives each test a fresh browser and closes it afterwards.
 * On failure it saves a screenshot and the page address for the report.
 */
public abstract class BaseTest {

    protected final Config config = Config.get();

    @BeforeMethod(alwaysRun = true)
    public void startBrowser() {
        DriverManager.start();
    }

    @AfterMethod(alwaysRun = true)
    public void stopBrowser(ITestResult result) {
        try {
            if (DriverManager.isStarted() && result.getStatus() != ITestResult.SUCCESS && result.getThrowable() != null) {
                WebDriver driver = DriverManager.driver();
                Attachments.attach(result, "screenshot.png", ((TakesScreenshot) driver).getScreenshotAs(OutputType.BYTES), "image/png");
                Attachments.attach(result, "page-url.txt", driver.getCurrentUrl().getBytes(StandardCharsets.UTF_8), "text/plain");
            }
        } catch (RuntimeException e) {
            // A missing screenshot must never fail the test.
        } finally {
            DriverManager.stop();
        }
    }

    protected WebDriver driver() {
        return DriverManager.driver();
    }
}
