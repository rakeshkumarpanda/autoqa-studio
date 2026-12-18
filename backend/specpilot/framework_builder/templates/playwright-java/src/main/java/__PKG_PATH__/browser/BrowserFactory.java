package __PKG__.browser;

import __PKG__.config.Config;
import com.microsoft.playwright.Browser;
import com.microsoft.playwright.BrowserType;
import com.microsoft.playwright.Playwright;
import java.nio.file.Path;
import java.util.List;

/**
 * Starts the browser for a test thread.
 * BROWSER: chromium, chrome, edge, firefox or webkit (safari). HEADLESS: true or false.
 * GRID_URL: a Playwright server (ws://host:3000/) to run on a remote machine.
 * BROWSER_EXECUTABLE_PATH: a local browser, for machines that block browser downloads.
 */
public final class BrowserFactory {

    public static final List<String> SUPPORTED_BROWSERS = List.of("chromium", "chrome", "edge", "firefox", "webkit", "safari");

    private BrowserFactory() {
    }

    public static Browser launch(Playwright playwright, String name) {
        String browser = name.toLowerCase();
        if (!SUPPORTED_BROWSERS.contains(browser)) {
            throw new IllegalArgumentException("Unknown browser \"" + name + "\". Use one of: " + String.join(", ", SUPPORTED_BROWSERS));
        }
        BrowserType type = switch (browser) {
            case "firefox" -> playwright.firefox();
            case "webkit", "safari" -> playwright.webkit();
            default -> playwright.chromium();
        };
        Config config = Config.get();
        if (!config.gridUrl().isEmpty()) {
            return type.connect(config.gridUrl());
        }
        BrowserType.LaunchOptions options = new BrowserType.LaunchOptions().setHeadless(config.headless());
        if (browser.equals("chrome")) {
            options.setChannel("chrome");
        } else if (browser.equals("edge")) {
            options.setChannel("msedge");
        }
        String executable = System.getenv("BROWSER_EXECUTABLE_PATH");
        if (executable != null && !executable.isBlank()) {
            options.setExecutablePath(Path.of(executable));
        }
        return type.launch(options);
    }
}
