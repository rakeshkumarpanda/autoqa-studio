package __PKG__.actions;

import __PKG__.reporting.Attachments;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.SelectOption;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;

/**
 * Actions on page elements. Each action is also a step in the report.
 * Playwright already waits for elements, so these methods add no extra waits.
 * A string target is a CSS or Playwright selector. Page objects may also call the Playwright API directly.
 */
public class ElementActions {

    private final Page page;

    public ElementActions(Page page) {
        this.page = page;
    }

    public Locator locate(String selector) {
        return page.locator(selector);
    }

    // Mouse and keyboard
    public void click(Locator target, String name) {
        Attachments.step("Click " + name);
        target.click();
    }

    public void click(String selector) {
        click(locate(selector), selector);
    }

    public void doubleClick(Locator target) {
        target.dblclick();
    }

    public void rightClick(Locator target) {
        target.click(new Locator.ClickOptions().setButton(com.microsoft.playwright.options.MouseButton.RIGHT));
    }

    public void hover(Locator target) {
        target.hover();
    }

    public void dragAndDrop(Locator source, Locator destination) {
        source.dragTo(destination);
    }

    public void press(String key) {
        page.keyboard().press(key);
    }

    public void scrollIntoView(Locator target) {
        target.scrollIntoViewIfNeeded();
    }

    // Forms
    public void fill(Locator target, String value, String name) {
        Attachments.step("Type into " + name);
        target.fill(value);
    }

    public void fill(String selector, String value) {
        fill(locate(selector), value, selector);
    }

    /** Types key by key, for fields that react to each key press. */
    public void typeSlowly(Locator target, String value) {
        target.pressSequentially(value, new Locator.PressSequentiallyOptions().setDelay(50));
    }

    public void clear(Locator target) {
        target.clear();
    }

    public void selectByText(Locator target, String text) {
        Attachments.step("Select \"" + text + "\"");
        target.selectOption(new SelectOption().setLabel(text));
    }

    public void selectByValue(Locator target, String value) {
        target.selectOption(value);
    }

    public void check(Locator target) {
        target.check();
    }

    public void uncheck(Locator target) {
        target.uncheck();
    }

    public void uploadFile(Locator target, Path... files) {
        Attachments.step("Upload " + files.length + " file(s)");
        target.setInputFiles(files);
    }

    // Reading
    public String text(Locator target) {
        String text = target.textContent();
        return text == null ? "" : text.trim();
    }

    public List<String> texts(Locator target) {
        return target.allTextContents().stream().map(String::trim).toList();
    }

    public String value(Locator target) {
        return target.inputValue();
    }

    public String attribute(Locator target, String name) {
        return target.getAttribute(name);
    }

    public int count(Locator target) {
        return target.count();
    }

    public boolean isVisible(Locator target) {
        return target.isVisible();
    }

    /** Reads an HTML table as a list of rows keyed by column header. */
    @SuppressWarnings("unchecked")
    public List<Map<String, String>> readTable(Locator table) {
        return (List<Map<String, String>>) table.evaluate("(table) => {"
                + "const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => h.textContent.trim());"
                + "return Array.from(table.querySelectorAll('tbody tr')).map((row) => {"
                + "  const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent.trim());"
                + "  return Object.fromEntries(cells.map((c, i) => [headers[i] || 'column' + (i + 1), c]));"
                + "}); }");
    }

    // Waits, only for cases auto waiting does not cover
    public void waitForVisible(Locator target) {
        assertThat(target).isVisible();
    }

    public void waitForHidden(Locator target) {
        assertThat(target).isHidden();
    }
}
