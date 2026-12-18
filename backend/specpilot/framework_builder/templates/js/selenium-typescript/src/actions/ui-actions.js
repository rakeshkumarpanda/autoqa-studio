const path = require('node:path');
const { By, Key, until } = require('selenium-webdriver');
const { Select } = require('selenium-webdriver/lib/select');
const { config } = require('../config/config');

/**
 * Every browser action in one place, each with an explicit wait.
 * A string target is read as CSS, for example '#login-button'. Pass By.xpath(...) or other locators as needed.
 */
class UiActions {
  driver;
  timeoutMs;

  constructor(driver, timeoutMs = config.timeoutMs) {
    this.driver = driver;
    this.timeoutMs = timeoutMs;
  }

  by(target) {
    return typeof target === 'string' ? By.css(target) : target;
  }

  // Waits
  async waitForVisible(target) {
    const element = await this.driver.wait(until.elementLocated(this.by(target)), this.timeoutMs, `Element ${String(target)} was not found`);
    await this.driver.wait(until.elementIsVisible(element), this.timeoutMs, `Element ${String(target)} did not become visible`);
    return element;
  }

  async waitForClickable(target) {
    const element = await this.waitForVisible(target);
    await this.driver.wait(until.elementIsEnabled(element), this.timeoutMs, `Element ${String(target)} stayed disabled`);
    return element;
  }

  async waitForHidden(target) {
    await this.driver.wait(async () => {
      const found = await this.driver.findElements(this.by(target));
      for (const element of found) {
        if (await element.isDisplayed().catch(() => false)) return false;
      }
      return true;
    }, this.timeoutMs, `Element ${String(target)} is still visible`);
  }

  /** Waits until the element's text matches, for values that change after an action (counters, totals). */
  async waitForText(target, expected) {
    let last = '';
    await this.driver.wait(async () => {
      const found = await this.driver.findElements(this.by(target));
      last = found.length ? (await found[0].getText().catch(() => '')).trim() : '';
      return expected instanceof RegExp ? expected.test(last) : last === expected;
    }, this.timeoutMs, `Text of ${String(target)} did not become ${String(expected)}`).catch((error) => {
      throw new Error(`${error.message}. Last text: "${last}"`);
    });
    return last;
  }

  async waitForUrl(part) {
    await this.driver.wait(part instanceof RegExp ? until.urlMatches(part) : until.urlContains(part), this.timeoutMs, `URL did not match ${String(part)}`);
  }

  async waitForTitle(part) {
    await this.driver.wait(until.titleContains(part), this.timeoutMs);
  }

  async waitForPageLoad() {
    await this.driver.wait(async () => (await this.driver.executeScript('return document.readyState')) === 'complete', this.timeoutMs);
  }

  // Navigation
  async open(url) {
    await this.driver.get(new URL(url, config.baseUrl || undefined).toString());
    await this.waitForPageLoad();
  }

  async refresh() { await this.driver.navigate().refresh(); await this.waitForPageLoad(); }
  async goBack() { await this.driver.navigate().back(); }
  currentUrl() { return this.driver.getCurrentUrl(); }
  title() { return this.driver.getTitle(); }

  // Mouse and keyboard
  async click(target) {
    const element = await this.waitForClickable(target);
    // Pages with smooth scrolling move while the driver clicks, so the click can land on the wrong spot.
    // Moving the element to the middle of the screen first, without animation, avoids that.
    await this.driver.executeScript('arguments[0].scrollIntoView({block: "center", behavior: "instant"});', element);
    try {
      await element.click();
    } catch (error) {
      // Another element covers the target, for example a sticky header, or the page is still scrolling.
      // Bring it to the middle of the screen and keep trying until the timeout.
      if (!/intercepted|not clickable/i.test((error).message)) throw error;
      await this.scrollIntoView(target);
      await this.driver.wait(async () => {
        try {
          await (await this.waitForClickable(target)).click();
          return true;
        } catch (retryError) {
          if (/intercepted|not clickable/i.test((retryError).message)) return false;
          throw retryError;
        }
      }, this.timeoutMs, `Element ${String(target)} stayed covered by another element`);
    }
  }

  async jsClick(target) {
    await this.driver.executeScript('arguments[0].click();', await this.waitForVisible(target));
  }

  async doubleClick(target) {
    await this.driver.actions({ async: true }).doubleClick(await this.waitForClickable(target)).perform();
  }

  async rightClick(target) {
    await this.driver.actions({ async: true }).contextClick(await this.waitForClickable(target)).perform();
  }

  async hover(target) {
    await this.driver.actions({ async: true }).move({ origin: await this.waitForVisible(target) }).perform();
  }

  async dragAndDrop(source, destination) {
    await this.driver.actions({ async: true }).dragAndDrop(await this.waitForVisible(source), await this.waitForVisible(destination)).perform();
  }

  async pressKey(key) {
    await this.driver.actions({ async: true }).sendKeys(key).perform();
  }

  async scrollIntoView(target) {
    await this.driver.executeScript('arguments[0].scrollIntoView({block: "center", behavior: "instant"});', await this.driver.findElement(this.by(target)));
  }

  async scrollToBottom() {
    await this.driver.executeScript('window.scrollTo(0, document.body.scrollHeight);');
  }

  // Forms
  async type(target, text) {
    const element = await this.waitForClickable(target);
    await element.clear();
    if ((await element.getAttribute('value')) !== '') await element.sendKeys(Key.chord(Key.CONTROL, 'a'), Key.DELETE);
    await element.sendKeys(text);
  }

  async clear(target) {
    await (await this.waitForClickable(target)).clear();
  }

  async selectByText(target, text) {
    await new Select(await this.waitForVisible(target)).selectByVisibleText(text);
  }

  async selectByValue(target, value) {
    await new Select(await this.waitForVisible(target)).selectByValue(value);
  }

  async setChecked(target, checked) {
    const element = await this.waitForClickable(target);
    if ((await element.isSelected()) !== checked) await element.click();
  }

  /** Sends a file path to an input of type file. The input may be hidden. */
  async uploadFile(target, file) {
    const element = await this.driver.wait(until.elementLocated(this.by(target)), this.timeoutMs);
    await element.sendKeys(path.resolve(file));
  }

  // Reading
  async text(target) { return (await (await this.waitForVisible(target)).getText()).trim(); }
  async texts(target) {
    const elements = await this.driver.findElements(this.by(target));
    return Promise.all(elements.map(async (e) => (await e.getText()).trim()));
  }
  async value(target) { return (await (await this.waitForVisible(target)).getAttribute('value')) ?? ''; }
  async attribute(target, name) { return (await this.waitForVisible(target)).getAttribute(name); }
  async count(target) { return (await this.driver.findElements(this.by(target))).length; }
  async isVisible(target) {
    const found = await this.driver.findElements(this.by(target));
    return found.length > 0 && found[0].isDisplayed().catch(() => false);
  }

  /** Reads an HTML table as a list of rows keyed by column header. */
  async readTable(target) {
    const table = await this.waitForVisible(target);
    return this.driver.executeScript(`
      const table = arguments[0];
      const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => h.textContent.trim());
      return Array.from(table.querySelectorAll('tbody tr')).map((row) => {
        const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent.trim());
        return Object.fromEntries(cells.map((c, i) => [headers[i] || 'column' + (i + 1), c]));
      });`, table);
  }

  // Frames, windows and alerts
  async switchToFrame(target) {
    if (typeof target === 'number') await this.driver.switchTo().frame(target);
    else await this.driver.wait(until.ableToSwitchToFrame(this.by(target)), this.timeoutMs);
  }

  async switchToMainPage() { await this.driver.switchTo().defaultContent(); }

  /** Runs an action that opens a new tab or window, then moves to it. Returns the old window handle. */
  async switchToNewWindow(action) {
    const original = await this.driver.getWindowHandle();
    const before = await this.driver.getAllWindowHandles();
    await action();
    await this.driver.wait(async () => (await this.driver.getAllWindowHandles()).length > before.length, this.timeoutMs, 'No new window opened');
    const handles = await this.driver.getAllWindowHandles();
    await this.driver.switchTo().window(handles.find((h) => !before.includes(h)));
    return original;
  }

  async switchToWindow(handle) { await this.driver.switchTo().window(handle); }

  async closeWindowAndReturn(handle) {
    await this.driver.close();
    await this.driver.switchTo().window(handle);
  }

  async acceptAlert(text) {
    const alert = await this.driver.wait(until.alertIsPresent(), this.timeoutMs);
    const message = await alert.getText();
    if (text !== undefined) await alert.sendKeys(text);
    await alert.accept();
    return message;
  }

  async dismissAlert() {
    const alert = await this.driver.wait(until.alertIsPresent(), this.timeoutMs);
    const message = await alert.getText();
    await alert.dismiss();
    return message;
  }

  // Browser state
  executeScript(script, ...args) { return this.driver.executeScript(script, ...args); }
  async addCookie(name, value) { await this.driver.manage().addCookie({ name, value }); }
  async cookie(name) { return (await this.driver.manage().getCookie(name))?.value; }
  async clearCookies() { await this.driver.manage().deleteAllCookies(); }
  localStorageItem(key) { return this.executeScript('return localStorage.getItem(arguments[0]);', key); }
  async setLocalStorageItem(key, value) { await this.executeScript('localStorage.setItem(arguments[0], arguments[1]);', key, value); }

  async screenshot() {
    return Buffer.from(await this.driver.takeScreenshot(), 'base64');
  }
}

module.exports = { UiActions };
