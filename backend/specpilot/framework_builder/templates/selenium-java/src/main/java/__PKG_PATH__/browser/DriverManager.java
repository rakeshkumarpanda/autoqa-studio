package __PKG__.browser;

import org.openqa.selenium.WebDriver;

/**
 * Holds one browser per test thread, so tests can run in parallel without sharing a browser.
 * BaseTest starts and stops it. Page objects get the driver through their constructor.
 */
public final class DriverManager {

    private static final ThreadLocal<WebDriver> DRIVER = new ThreadLocal<>();

    private DriverManager() {
    }

    public static void start() {
        DRIVER.set(BrowserFactory.create());
    }

    public static WebDriver driver() {
        WebDriver driver = DRIVER.get();
        if (driver == null) {
            throw new IllegalStateException("No browser for this test. Extend BaseTest so a browser is started.");
        }
        return driver;
    }

    public static boolean isStarted() {
        return DRIVER.get() != null;
    }

    public static void stop() {
        WebDriver driver = DRIVER.get();
        if (driver != null) {
            try {
                driver.quit();
            } finally {
                DRIVER.remove();
            }
        }
    }
}
