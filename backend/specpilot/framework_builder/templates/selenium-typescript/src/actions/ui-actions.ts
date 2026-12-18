import * as path from 'node:path';
import { By, Key, until, type Locator, type WebDriver, type WebElement } from 'selenium-webdriver';
import { Select } from 'selenium-webdriver/lib/select';
import { config } from '../config/config';

export type Target = Locator | string;

/**
 * Every browser action in one place, each with an explicit wait.
 * A string target is read as CSS, for example '#login-button'. Pass By.xpath(...) or other locators as needed.
 */
export class UiActions {
  readonly driver: WebDriver;
  readonly timeoutMs: number;

  constructor(driver: WebDriver, timeoutMs = config.timeoutMs) {
    this.driver = driver;
    this.timeoutMs = timeoutMs;
  }

  by(target: Target): Locator {
    return typeof target === 'string' ? By.css(target) : target;
  }

  // Waits
  async waitForVisible(target: Target): Promise<WebElement> {
    const element = await this.driver.wait(until.elementLocated(this.by(target)), this.timeoutMs, `Element ${String(target)} was not found`);
    await this.driver.wait(until.elementIsVisible(element), this.timeoutMs, `Element ${String(target)} did not become visible`);
    return element;
  }

  async waitForClickable(target: Target): Promise<WebElement> {
    const element = await this.waitForVisible(target);
    await this.driver.wait(until.elementIsEnabled(element), this.timeoutMs, `Element ${String(target)} stayed disabled`);
    return element;
  }

  async waitForHidden(target: Target): Promise<void> {
    await this.driver.wait(async () => {
      const found = await this.driver.findElements(this.by(target));
      for (const element of found) {
        if (await element.isDisplayed().catch(() => false)) return false;
      }
      return true;
    }, this.timeoutMs, `Element ${String(target)} is still visible`);
  }

  /** Waits until the element's text matches, for values that change after an action (counters, totals). */
  async waitForText(target: Target, expected: string | RegExp): Promise<string> {
    let last = '';
    await this.driver.wait(async () => {
      const found = await this.driver.findElements(this.by(target));
      last = found.length ? (await found[0].getText().catch(() => '')).trim() : '';
      return expected instanceof RegExp ? expected.test(last) : last === expected;
    }, this.timeoutMs, `Text of ${String(target)} did not become ${String(expected)}`).catch((error: Error) => {
      throw new Error(`${error.message}. Last text: "${last}"`);
    });
    return last;
  }

  async waitForUrl(part: string | RegExp): Promise<void> {
    await this.driver.wait(part instanceof RegExp ? until.urlMatches(part) : until.urlContains(part), this.timeoutMs, `URL did not match ${String(part)}`);
  }

  async waitForTitle(part: string): Promise<void> {
    await this.driver.wait(until.titleContains(part), this.timeoutMs);
  }

  async waitForPageLoad(): Promise<void> {
    await this.driver.wait(async () => (await this.driver.executeScript('return document.readyState')) === 'complete', this.timeoutMs);
  }

  // Navigation
  async open(url: string): Promise<void> {
    await this.driver.get(new URL(url, config.baseUrl || undefined).toString());
    await this.waitForPageLoad();
  }

  async refresh(): Promise<void> { await this.driver.navigate().refresh(); await this.waitForPageLoad(); }
  async goBack(): Promise<void> { await this.driver.navigate().back(); }
  currentUrl(): Promise<string> { return this.driver.getCurrentUrl(); }
  title(): Promise<string> { return this.driver.getTitle(); }

  // Mouse and keyboard
  async click(target: Target): Promise<void> {
    const element = await this.waitForClickable(target);
    // Pages with smooth scrolling move while the driver clicks, so the click can land on the wrong spot.
    // Moving the element to the middle of the screen first, without animation, avoids that.
    await this.driver.executeScript('arguments[0].scrollIntoView({block: "center", behavior: "instant"});', element);
    try {
      await element.click();
    } catch (error) {
      // Another element covers the target, for example a sticky header, or the page is still scrolling.
      // Bring it to the middle of the screen and keep trying until the timeout.
      if (!/intercepted|not clickable/i.test((error as Error).message)) throw error;
      await this.scrollIntoView(target);
      await this.driver.wait(async () => {
        try {
          await (await this.waitForClickable(target)).click();
          return true;
        } catch (retryError) {
          if (/intercepted|not clickable/i.test((retryError as Error).message)) return false;
          throw retryError;
        }
      }, this.timeoutMs, `Element ${String(target)} stayed covered by another element`);
    }
  }

  async jsClick(target: Target): Promise<void> {
    await this.driver.executeScript('arguments[0].click();', await this.waitForVisible(target));
  }

  async doubleClick(target: Target): Promise<void> {
    await this.driver.actions({ async: true }).doubleClick(await this.waitForClickable(target)).perform();
  }

  async rightClick(target: Target): Promise<void> {
    await this.driver.actions({ async: true }).contextClick(await this.waitForClickable(target)).perform();
  }

  async hover(target: Target): Promise<void> {
    await this.driver.actions({ async: true }).move({ origin: await this.waitForVisible(target) }).perform();
  }

  async dragAndDrop(source: Target, destination: Target): Promise<void> {
    await this.driver.actions({ async: true }).dragAndDrop(await this.waitForVisible(source), await this.waitForVisible(destination)).perform();
  }

  async pressKey(key: string): Promise<void> {
    await this.driver.actions({ async: true }).sendKeys(key).perform();
  }

  async scrollIntoView(target: Target): Promise<void> {
    await this.driver.executeScript('arguments[0].scrollIntoView({block: "center", behavior: "instant"});', await this.driver.findElement(this.by(target)));
  }

  async scrollToBottom(): Promise<void> {
    await this.driver.executeScript('window.scrollTo(0, document.body.scrollHeight);');
  }

  // Forms
  async type(target: Target, text: string): Promise<void> {
    const element = await this.waitForClickable(target);
    await element.clear();
    if ((await element.getAttribute('value')) !== '') await element.sendKeys(Key.chord(Key.CONTROL, 'a'), Key.DELETE);
    await element.sendKeys(text);
  }

  async clear(target: Target): Promise<void> {
    await (await this.waitForClickable(target)).clear();
  }

  async selectByText(target: Target, text: string): Promise<void> {
    await new Select(await this.waitForVisible(target)).selectByVisibleText(text);
  }

  async selectByValue(target: Target, value: string): Promise<void> {
    await new Select(await this.waitForVisible(target)).selectByValue(value);
  }

  async setChecked(target: Target, checked: boolean): Promise<void> {
    const element = await this.waitForClickable(target);
    if ((await element.isSelected()) !== checked) await element.click();
  }

  /** Sends a file path to an input of type file. The input may be hidden. */
  async uploadFile(target: Target, file: string): Promise<void> {
    const element = await this.driver.wait(until.elementLocated(this.by(target)), this.timeoutMs);
    await element.sendKeys(path.resolve(file));
  }

  // Reading
  async text(target: Target): Promise<string> { return (await (await this.waitForVisible(target)).getText()).trim(); }
  async texts(target: Target): Promise<string[]> {
    const elements = await this.driver.findElements(this.by(target));
    return Promise.all(elements.map(async (e) => (await e.getText()).trim()));
  }
  async value(target: Target): Promise<string> { return (await (await this.waitForVisible(target)).getAttribute('value')) ?? ''; }
  async attribute(target: Target, name: string): Promise<string | null> { return (await this.waitForVisible(target)).getAttribute(name); }
  async count(target: Target): Promise<number> { return (await this.driver.findElements(this.by(target))).length; }
  async isVisible(target: Target): Promise<boolean> {
    const found = await this.driver.findElements(this.by(target));
    return found.length > 0 && found[0].isDisplayed().catch(() => false);
  }

  /** Reads an HTML table as a list of rows keyed by column header. */
  async readTable(target: Target): Promise<Record<string, string>[]> {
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
  async switchToFrame(target: Target | number): Promise<void> {
    if (typeof target === 'number') await this.driver.switchTo().frame(target);
    else await this.driver.wait(until.ableToSwitchToFrame(this.by(target) as By), this.timeoutMs);
  }

  async switchToMainPage(): Promise<void> { await this.driver.switchTo().defaultContent(); }

  /** Runs an action that opens a new tab or window, then moves to it. Returns the old window handle. */
  async switchToNewWindow(action: () => Promise<unknown>): Promise<string> {
    const original = await this.driver.getWindowHandle();
    const before = await this.driver.getAllWindowHandles();
    await action();
    await this.driver.wait(async () => (await this.driver.getAllWindowHandles()).length > before.length, this.timeoutMs, 'No new window opened');
    const handles = await this.driver.getAllWindowHandles();
    await this.driver.switchTo().window(handles.find((h) => !before.includes(h)) as string);
    return original;
  }

  async switchToWindow(handle: string): Promise<void> { await this.driver.switchTo().window(handle); }

  async closeWindowAndReturn(handle: string): Promise<void> {
    await this.driver.close();
    await this.driver.switchTo().window(handle);
  }

  async acceptAlert(text?: string): Promise<string> {
    const alert = await this.driver.wait(until.alertIsPresent(), this.timeoutMs);
    const message = await alert.getText();
    if (text !== undefined) await alert.sendKeys(text);
    await alert.accept();
    return message;
  }

  async dismissAlert(): Promise<string> {
    const alert = await this.driver.wait(until.alertIsPresent(), this.timeoutMs);
    const message = await alert.getText();
    await alert.dismiss();
    return message;
  }

  // Browser state
  executeScript<T>(script: string, ...args: unknown[]): Promise<T> { return this.driver.executeScript(script, ...args) as Promise<T>; }
  async addCookie(name: string, value: string): Promise<void> { await this.driver.manage().addCookie({ name, value }); }
  async cookie(name: string): Promise<string | undefined> { return (await this.driver.manage().getCookie(name))?.value; }
  async clearCookies(): Promise<void> { await this.driver.manage().deleteAllCookies(); }
  localStorageItem(key: string): Promise<string | null> { return this.executeScript('return localStorage.getItem(arguments[0]);', key); }
  async setLocalStorageItem(key: string, value: string): Promise<void> { await this.executeScript('localStorage.setItem(arguments[0], arguments[1]);', key, value); }

  async screenshot(): Promise<Buffer> {
    return Buffer.from(await this.driver.takeScreenshot(), 'base64');
  }
}
