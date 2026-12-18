package __PKG__.base;

import __PKG__.browser.PlaywrightManager;
import __PKG__.config.Config;
import __PKG__.reporting.Attachments;
import com.microsoft.playwright.Page;
import java.nio.file.Files;
import java.nio.file.Path;
import org.testng.ITestResult;
import org.testng.annotations.AfterMethod;
import org.testng.annotations.AfterSuite;
import org.testng.annotations.BeforeMethod;

/**
 * The only base class for tests. It gives each test a fresh browser context and page.
 * On failure it saves a screenshot and a Playwright trace for the report.
 */
public abstract class BaseTest {

    protected final Config config = Config.get();

    @BeforeMethod(alwaysRun = true)
    public void openPage() {
        PlaywrightManager.startTest();
    }

    @AfterMethod(alwaysRun = true)
    public void closePage(ITestResult result) {
        boolean failed = result.getStatus() != ITestResult.SUCCESS && result.getThrowable() != null;
        Path trace = null;
        try {
            if (failed && PlaywrightManager.isStarted()) {
                Attachments.attach(result, "screenshot.png", PlaywrightManager.page().screenshot(new Page.ScreenshotOptions().setFullPage(true)), "image/png");
                trace = Files.createTempFile("trace", ".zip");
            }
        } catch (Exception e) {
            // A missing screenshot must never fail the test.
        }
        try {
            PlaywrightManager.endTest(trace);
            if (trace != null) {
                Attachments.attach(result, "trace.zip", Files.readAllBytes(trace), "application/zip");
            }
        } catch (Exception e) {
            // A missing trace must never fail the test.
        }
    }

    @AfterSuite(alwaysRun = true)
    public void closeBrowsers() {
        PlaywrightManager.closeAll();
    }

    protected Page page() {
        return PlaywrightManager.page();
    }
}
