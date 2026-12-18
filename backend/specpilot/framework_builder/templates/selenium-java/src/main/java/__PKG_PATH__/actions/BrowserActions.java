package __PKG__.actions;

import __PKG__.config.Config;
import __PKG__.reporting.Attachments;
import java.net.URI;
import java.time.Duration;
import java.util.Set;
import org.openqa.selenium.Alert;
import org.openqa.selenium.By;
import org.openqa.selenium.Cookie;
import org.openqa.selenium.JavascriptExecutor;
import org.openqa.selenium.OutputType;
import org.openqa.selenium.TakesScreenshot;
import org.openqa.selenium.WebDriver;
import org.openqa.selenium.support.ui.ExpectedConditions;
import org.openqa.selenium.support.ui.WebDriverWait;

/** Browser level actions: navigation, windows and tabs, frames, alerts, scripts, cookies and screenshots. */
public class BrowserActions {

    private final WebDriver driver;
    private final WebDriverWait wait;

    public BrowserActions(WebDriver driver) {
        this.driver = driver;
        this.wait = new WebDriverWait(driver, Duration.ofMillis(Config.get().timeoutMs()));
    }

    // Navigation
    /** Opens a path relative to BASE_URL, or a full address. */
    public void open(String path) {
        Attachments.step("Open " + (path.isEmpty() ? "start page" : path));
        String base = Config.get().baseUrl();
        driver.get(base.isEmpty() ? path : URI.create(base).resolve(path).toString());
        waitForPageLoad();
    }

    public void waitForPageLoad() {
        wait.until(d -> "complete".equals(((JavascriptExecutor) d).executeScript("return document.readyState")));
    }

    public void refresh() {
        driver.navigate().refresh();
        waitForPageLoad();
    }

    public void goBack() {
        driver.navigate().back();
    }

    public String currentUrl() {
        return driver.getCurrentUrl();
    }

    public String title() {
        return driver.getTitle();
    }

    public void waitForUrlContains(String part) {
        wait.until(ExpectedConditions.urlContains(part));
    }

    // Windows and tabs
    /** Runs an action that opens a new tab or window, then moves to it. Returns the old window handle. */
    public String switchToNewWindow(Runnable action) {
        String original = driver.getWindowHandle();
        Set<String> before = driver.getWindowHandles();
        action.run();
        wait.until(d -> d.getWindowHandles().size() > before.size());
        driver.getWindowHandles().stream().filter(h -> !before.contains(h)).findFirst().ifPresent(h -> driver.switchTo().window(h));
        return original;
    }

    public void switchToWindow(String handle) {
        driver.switchTo().window(handle);
    }

    public void closeWindowAndReturn(String handle) {
        driver.close();
        driver.switchTo().window(handle);
    }

    // Frames
    public void switchToFrame(By locator) {
        wait.until(ExpectedConditions.frameToBeAvailableAndSwitchToIt(locator));
    }

    public void switchToMainPage() {
        driver.switchTo().defaultContent();
    }

    // Alerts
    public String acceptAlert() {
        Alert alert = wait.until(ExpectedConditions.alertIsPresent());
        String text = alert.getText();
        alert.accept();
        return text;
    }

    public String dismissAlert() {
        Alert alert = wait.until(ExpectedConditions.alertIsPresent());
        String text = alert.getText();
        alert.dismiss();
        return text;
    }

    public void answerPrompt(String answer) {
        Alert alert = wait.until(ExpectedConditions.alertIsPresent());
        alert.sendKeys(answer);
        alert.accept();
    }

    // Scripts, cookies and storage
    public Object executeScript(String script, Object... args) {
        return ((JavascriptExecutor) driver).executeScript(script, args);
    }

    public void scrollToBottom() {
        executeScript("window.scrollTo(0, document.body.scrollHeight);");
    }

    public void addCookie(String name, String value) {
        driver.manage().addCookie(new Cookie(name, value));
    }

    public String cookie(String name) {
        Cookie cookie = driver.manage().getCookieNamed(name);
        return cookie == null ? null : cookie.getValue();
    }

    public void clearCookies() {
        driver.manage().deleteAllCookies();
    }

    public String localStorageItem(String key) {
        return (String) executeScript("return localStorage.getItem(arguments[0]);", key);
    }

    public byte[] screenshot() {
        return ((TakesScreenshot) driver).getScreenshotAs(OutputType.BYTES);
    }
}
