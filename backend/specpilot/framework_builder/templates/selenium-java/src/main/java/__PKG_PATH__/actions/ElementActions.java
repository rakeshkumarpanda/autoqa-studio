package __PKG__.actions;

import __PKG__.config.Config;
import __PKG__.reporting.Attachments;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import org.openqa.selenium.By;
import org.openqa.selenium.ElementClickInterceptedException;
import org.openqa.selenium.JavascriptExecutor;
import org.openqa.selenium.Keys;
import org.openqa.selenium.StaleElementReferenceException;
import org.openqa.selenium.WebDriver;
import org.openqa.selenium.WebElement;
import org.openqa.selenium.interactions.Actions;
import org.openqa.selenium.support.ui.ExpectedConditions;
import org.openqa.selenium.support.ui.Select;
import org.openqa.selenium.support.ui.WebDriverWait;

/**
 * Actions on page elements, each with an explicit wait. Each action is also a step in the report.
 * Use it from page objects: {@code ui.click(loginButton)}.
 */
public class ElementActions {

    private final WebDriver driver;
    private final WebDriverWait wait;

    public ElementActions(WebDriver driver) {
        this.driver = driver;
        this.wait = new WebDriverWait(driver, Duration.ofMillis(Config.get().timeoutMs()));
        this.wait.ignoring(StaleElementReferenceException.class);
    }

    // Waits
    public WebElement waitForVisible(By locator) {
        return wait.withMessage(locator + " did not become visible").until(ExpectedConditions.visibilityOfElementLocated(locator));
    }

    public WebElement waitForClickable(By locator) {
        return wait.withMessage(locator + " did not become clickable").until(ExpectedConditions.elementToBeClickable(locator));
    }

    public void waitForHidden(By locator) {
        wait.withMessage(locator + " is still visible").until(ExpectedConditions.invisibilityOfElementLocated(locator));
    }

    /** Waits until the element's text contains the given text. */
    public void waitForText(By locator, String text) {
        wait.until(ExpectedConditions.textToBePresentInElementLocated(locator, text));
    }

    /** Waits until the element's text is exactly the expected text, for values that change after an action. */
    public String waitForExactText(By locator, String expected) {
        return new WebDriverWait(driver, Duration.ofMillis(Config.get().timeoutMs()))
                .withMessage("Text of " + locator + " did not become \"" + expected + "\"")
                .until(d -> {
                    List<WebElement> found = d.findElements(locator);
                    String current = found.isEmpty() ? "" : found.get(0).getText().trim();
                    return current.equals(expected) ? current : null;
                });
    }

    // Mouse and keyboard
    public void click(By locator) {
        Attachments.step("Click " + locator);
        WebElement element = waitForClickable(locator);
        // Pages with smooth scrolling move while the driver clicks, so the click can land on the wrong spot.
        // Moving the element to the middle of the screen first, without animation, avoids that.
        ((JavascriptExecutor) driver).executeScript("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", element);
        try {
            element.click();
        } catch (ElementClickInterceptedException e) {
            // Another element covers the target, for example a sticky header, or the page is still scrolling.
            // Bring it to the middle of the screen and keep trying until the timeout.
            scrollIntoView(locator);
            new WebDriverWait(driver, Duration.ofMillis(Config.get().timeoutMs())).withMessage("Element " + locator + " stayed covered by another element").until(d -> {
                try {
                    waitForClickable(locator).click();
                    return true;
                } catch (ElementClickInterceptedException again) {
                    return false;
                }
            });
        }
    }

    public void jsClick(By locator) {
        ((JavascriptExecutor) driver).executeScript("arguments[0].click();", waitForVisible(locator));
    }

    public void doubleClick(By locator) {
        new Actions(driver).doubleClick(waitForClickable(locator)).perform();
    }

    public void rightClick(By locator) {
        new Actions(driver).contextClick(waitForClickable(locator)).perform();
    }

    public void hover(By locator) {
        new Actions(driver).moveToElement(waitForVisible(locator)).perform();
    }

    public void dragAndDrop(By source, By target) {
        new Actions(driver).dragAndDrop(waitForVisible(source), waitForVisible(target)).perform();
    }

    public void pressKey(CharSequence key) {
        new Actions(driver).sendKeys(key).perform();
    }

    public void scrollIntoView(By locator) {
        ((JavascriptExecutor) driver).executeScript("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", driver.findElement(locator));
    }

    // Forms
    public void type(By locator, String text) {
        Attachments.step("Type into " + locator);
        WebElement element = waitForClickable(locator);
        element.clear();
        if (!element.getDomProperty("value").isEmpty()) {
            element.sendKeys(Keys.chord(Keys.CONTROL, "a"), Keys.DELETE);
        }
        element.sendKeys(text);
    }

    public void clear(By locator) {
        waitForClickable(locator).clear();
    }

    public void selectByText(By locator, String text) {
        Attachments.step("Select \"" + text + "\"");
        new Select(waitForVisible(locator)).selectByVisibleText(text);
    }

    public void selectByValue(By locator, String value) {
        new Select(waitForVisible(locator)).selectByValue(value);
    }

    public void setChecked(By locator, boolean checked) {
        WebElement element = waitForClickable(locator);
        if (element.isSelected() != checked) {
            element.click();
        }
    }

    /** Sends a file path to an input of type file. The input may be hidden. */
    public void uploadFile(By locator, Path file) {
        Attachments.step("Upload " + file.getFileName());
        wait.until(ExpectedConditions.presenceOfElementLocated(locator)).sendKeys(file.toAbsolutePath().toString());
    }

    // Reading
    public String text(By locator) {
        return waitForVisible(locator).getText().trim();
    }

    public List<String> texts(By locator) {
        return driver.findElements(locator).stream().map(e -> e.getText().trim()).toList();
    }

    public String value(By locator) {
        String value = waitForVisible(locator).getDomProperty("value");
        return value == null ? "" : value;
    }

    public String attribute(By locator, String name) {
        return waitForVisible(locator).getDomAttribute(name);
    }

    public int count(By locator) {
        return driver.findElements(locator).size();
    }

    public boolean isVisible(By locator) {
        List<WebElement> found = driver.findElements(locator);
        return !found.isEmpty() && found.get(0).isDisplayed();
    }

    /** Reads an HTML table as a list of rows keyed by column header. */
    @SuppressWarnings("unchecked")
    public List<java.util.Map<String, String>> readTable(By locator) {
        return (List<java.util.Map<String, String>>) ((JavascriptExecutor) driver).executeScript(
                "const table = arguments[0];"
                        + "const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => h.textContent.trim());"
                        + "return Array.from(table.querySelectorAll('tbody tr')).map((row) => {"
                        + "  const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent.trim());"
                        + "  return Object.fromEntries(cells.map((c, i) => [headers[i] || 'column' + (i + 1), c]));"
                        + "});", waitForVisible(locator));
    }
}
