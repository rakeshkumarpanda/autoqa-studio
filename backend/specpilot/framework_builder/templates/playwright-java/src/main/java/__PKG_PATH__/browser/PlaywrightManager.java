package __PKG__.browser;

import __PKG__.config.Config;
import com.microsoft.playwright.Browser;
import com.microsoft.playwright.BrowserContext;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.Playwright;
import com.microsoft.playwright.Tracing;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Holds one Playwright and one browser per test thread, and a fresh context and page per test.
 * Playwright objects are not shared between threads, so tests can run in parallel safely.
 */
public final class PlaywrightManager {

    private static final ThreadLocal<Playwright> PLAYWRIGHT = new ThreadLocal<>();
    private static final ThreadLocal<Browser> BROWSER = new ThreadLocal<>();
    private static final ThreadLocal<BrowserContext> CONTEXT = new ThreadLocal<>();
    private static final ThreadLocal<Page> PAGE = new ThreadLocal<>();
    private static final List<Playwright> ALL = new CopyOnWriteArrayList<>();

    private PlaywrightManager() {
    }

    /** Opens a new context and page for one test. Starts the browser on first use in this thread. */
    public static Page startTest() {
        if (BROWSER.get() == null) {
            Playwright playwright = Playwright.create();
            ALL.add(playwright);
            PLAYWRIGHT.set(playwright);
            BROWSER.set(BrowserFactory.launch(playwright, Config.get().browser()));
        }
        Config config = Config.get();
        Browser.NewContextOptions options = new Browser.NewContextOptions().setViewportSize(1440, 900).setAcceptDownloads(true);
        if (!config.baseUrl().isEmpty()) {
            options.setBaseURL(config.baseUrl());
        }
        BrowserContext context = BROWSER.get().newContext(options);
        context.setDefaultTimeout(config.timeoutMs());
        context.tracing().start(new Tracing.StartOptions().setScreenshots(true).setSnapshots(true));
        CONTEXT.set(context);
        PAGE.set(context.newPage());
        return PAGE.get();
    }

    public static Page page() {
        Page page = PAGE.get();
        if (page == null) {
            throw new IllegalStateException("No browser page for this test. Extend BaseTest so a page is opened.");
        }
        return page;
    }

    public static boolean isStarted() {
        return PAGE.get() != null;
    }

    /** Closes the test's context. Saves the trace to the given file when one is passed. */
    public static void endTest(Path traceFile) {
        BrowserContext context = CONTEXT.get();
        if (context == null) {
            return;
        }
        try {
            context.tracing().stop(traceFile == null ? new Tracing.StopOptions() : new Tracing.StopOptions().setPath(traceFile));
        } finally {
            context.close();
            CONTEXT.remove();
            PAGE.remove();
        }
    }

    /** Closes every browser at the end of the run. */
    public static void closeAll() {
        for (Playwright playwright : ALL) {
            try {
                playwright.close();
            } catch (RuntimeException ignored) {
                // Already closed.
            }
        }
        ALL.clear();
    }
}
