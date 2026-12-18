package __PKG__.actions;

import __PKG__.reporting.Attachments;
import com.microsoft.playwright.Download;
import com.microsoft.playwright.FrameLocator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.Cookie;
import com.microsoft.playwright.options.LoadState;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

/** Browser level actions: navigation, tabs, frames, dialogs, downloads, scripts, cookies and screenshots. */
public class BrowserActions {

    private final Page page;

    public BrowserActions(Page page) {
        this.page = page;
    }

    // Navigation
    /** Opens a path relative to BASE_URL, or a full address. */
    public void open(String path) {
        Attachments.step("Open " + (path.isEmpty() ? "start page" : path));
        page.navigate(path);
    }

    public void reload() {
        page.reload();
    }

    public void goBack() {
        page.goBack();
    }

    public String currentUrl() {
        return page.url();
    }

    public String title() {
        return page.title();
    }

    public void waitForUrl(String url) {
        page.waitForURL(url);
    }

    public void waitForNetworkIdle() {
        page.waitForLoadState(LoadState.NETWORKIDLE);
    }

    // Tabs, frames and dialogs
    /** Runs an action that opens a new tab and returns that tab. */
    public Page newTab(Runnable action) {
        Page tab = page.context().waitForPage(action);
        tab.waitForLoadState();
        return tab;
    }

    public FrameLocator frame(String selector) {
        return page.frameLocator(selector);
    }

    /** Accepts the next alert, confirm or prompt. Call before the action that opens it. */
    public void acceptNextDialog(String promptText) {
        page.onceDialog(dialog -> dialog.accept(promptText));
    }

    public void dismissNextDialog() {
        page.onceDialog(dialog -> dialog.dismiss());
    }

    /** Runs an action that downloads a file, saves it in downloads/ and returns the path. */
    public Path download(Runnable action) {
        Download download = page.waitForDownload(action);
        Path target = Path.of("downloads", download.suggestedFilename());
        try {
            Files.createDirectories(target.getParent());
        } catch (java.io.IOException e) {
            throw new java.io.UncheckedIOException(e);
        }
        download.saveAs(target);
        return target;
    }

    // Scripts, cookies and storage
    public Object executeScript(String script, Object arg) {
        return page.evaluate(script, arg);
    }

    public List<Cookie> cookies() {
        return page.context().cookies();
    }

    public void addCookie(String name, String value) {
        page.context().addCookies(List.of(new Cookie(name, value).setUrl(page.url())));
    }

    public void clearCookies() {
        page.context().clearCookies();
    }

    public String localStorageItem(String key) {
        return (String) page.evaluate("(k) => localStorage.getItem(k)", key);
    }

    public byte[] screenshot() {
        return page.screenshot(new Page.ScreenshotOptions().setFullPage(true));
    }
}
