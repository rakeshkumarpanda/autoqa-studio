package __PKG__.browser;

import __PKG__.config.Config;
import java.net.MalformedURLException;
import java.net.URI;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import org.openqa.selenium.Capabilities;
import org.openqa.selenium.Dimension;
import org.openqa.selenium.WebDriver;
import org.openqa.selenium.chrome.ChromeDriver;
import org.openqa.selenium.chrome.ChromeDriverService;
import org.openqa.selenium.chrome.ChromeOptions;
import org.openqa.selenium.edge.EdgeDriver;
import org.openqa.selenium.edge.EdgeOptions;
import org.openqa.selenium.firefox.FirefoxDriver;
import org.openqa.selenium.firefox.FirefoxOptions;
import org.openqa.selenium.remote.RemoteWebDriver;
import org.openqa.selenium.safari.SafariDriver;
import org.openqa.selenium.safari.SafariOptions;

/**
 * Creates a browser for one test.
 * BROWSER: chrome, edge, firefox or safari. HEADLESS: true or false.
 * GRID_URL: a Selenium Grid or cloud address, for example http://localhost:4444.
 * Selenium Manager downloads the right driver. Set DRIVER_PATH or BROWSER_EXECUTABLE_PATH
 * only on machines that block downloads.
 */
public final class BrowserFactory {

    public static final List<String> SUPPORTED_BROWSERS = List.of("chrome", "edge", "firefox", "safari");
    private static final String DOWNLOADS = Path.of("downloads").toAbsolutePath().toString();
    private static final Dimension WINDOW = new Dimension(1440, 900);

    private BrowserFactory() {
    }

    public static WebDriver create(String name) {
        String browser = "chromium".equals(name) ? "chrome" : name;
        if (!SUPPORTED_BROWSERS.contains(browser)) {
            throw new IllegalArgumentException("Unknown browser \"" + name + "\". Use one of: " + String.join(", ", SUPPORTED_BROWSERS));
        }
        Config config = Config.get();
        Capabilities options = options(browser, config.headless());
        WebDriver driver;
        if (!config.gridUrl().isEmpty()) {
            try {
                driver = new RemoteWebDriver(URI.create(config.gridUrl()).toURL(), options);
            } catch (MalformedURLException e) {
                throw new IllegalArgumentException("GRID_URL is not a valid address: " + config.gridUrl(), e);
            }
        } else {
            driver = switch (browser) {
                case "chrome" -> localChrome((ChromeOptions) options);
                case "edge" -> new EdgeDriver((EdgeOptions) options);
                case "firefox" -> new FirefoxDriver((FirefoxOptions) options);
                default -> new SafariDriver((SafariOptions) options);
            };
        }
        // Explicit waits only. An implicit wait mixed with explicit waits causes random slow failures.
        driver.manage().timeouts().implicitlyWait(Duration.ZERO);
        driver.manage().timeouts().pageLoadTimeout(Duration.ofMillis(config.timeoutMs() * 2L));
        if (browser.equals("firefox") || browser.equals("safari")) {
            driver.manage().window().setSize(WINDOW);
        }
        return driver;
    }

    public static WebDriver create() {
        return create(Config.get().browser());
    }

    private static WebDriver localChrome(ChromeOptions options) {
        String driverPath = System.getenv("DRIVER_PATH");
        if (driverPath != null && !driverPath.isBlank()) {
            return new ChromeDriver(new ChromeDriverService.Builder().usingDriverExecutable(Path.of(driverPath).toFile()).build(), options);
        }
        return new ChromeDriver(options);
    }

    private static Capabilities options(String browser, boolean headless) {
        // The password manager is off: after a sign-in its save or breach bubble can take the mouse, so clicks do nothing.
        Map<String, Object> prefs = Map.of(
                "download.default_directory", DOWNLOADS,
                "download.prompt_for_download", false,
                "credentials_enable_service", false,
                "profile.password_manager_enabled", false,
                "profile.password_manager_leak_detection", false);
        List<String> args = List.of("--window-size=" + WINDOW.width + "," + WINDOW.height, "--disable-gpu", "--no-sandbox",
                "--disable-dev-shm-usage", "--disable-search-engine-choice-screen");
        switch (browser) {
            case "chrome": {
                ChromeOptions options = new ChromeOptions().addArguments(args).setExperimentalOption("prefs", prefs);
                if (headless) {
                    options.addArguments("--headless=new");
                }
                String binary = System.getenv("BROWSER_EXECUTABLE_PATH");
                if (binary != null && !binary.isBlank()) {
                    options.setBinary(binary);
                }
                return options;
            }
            case "edge": {
                EdgeOptions options = new EdgeOptions().addArguments(args).setExperimentalOption("prefs", prefs);
                if (headless) {
                    options.addArguments("--headless=new");
                }
                return options;
            }
            case "firefox": {
                FirefoxOptions options = new FirefoxOptions();
                if (headless) {
                    options.addArguments("-headless");
                }
                options.addPreference("browser.download.dir", DOWNLOADS);
                options.addPreference("browser.download.folderList", 2);
                return options;
            }
            default:
                return new SafariOptions();
        }
    }
}
