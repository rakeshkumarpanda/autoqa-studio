const path = require('node:path');
const { expect, test } = require('@playwright/test');
const { ensureFolder } = require('../utils/files/folder-utils');

/**
 * Common browser actions. Each one shows as a named step in the report.
 * Playwright already waits for elements, so these methods add no extra waits.
 * Page objects may also call the Playwright API directly.
 */
class UiActions {
  page;

  constructor(page) {
    this.page = page;
  }

  locate(target) {
    return typeof target === 'string' ? this.page.locator(target) : target;
  }

  step(title, body) {
    return test.step(title, body, { box: true });
  }

  // Navigation
  open(url) { return this.step(`Open ${url || 'start page'}`, async () => { await this.page.goto(url); }); }
  reload() { return this.step('Reload the page', async () => { await this.page.reload(); }); }
  goBack() { return this.step('Go back', async () => { await this.page.goBack(); }); }
  waitForUrl(url) { return this.step(`Wait for URL ${url}`, () => this.page.waitForURL(url)); }

  // Mouse and keyboard
  click(target, name = String(target)) { return this.step(`Click ${name}`, () => this.locate(target).click()); }
  doubleClick(target, name = String(target)) { return this.step(`Double click ${name}`, () => this.locate(target).dblclick()); }
  rightClick(target, name = String(target)) { return this.step(`Right click ${name}`, () => this.locate(target).click({ button: 'right' })); }
  hover(target, name = String(target)) { return this.step(`Hover ${name}`, () => this.locate(target).hover()); }
  press(key) { return this.step(`Press ${key}`, () => this.page.keyboard.press(key)); }
  dragAndDrop(source, destination) { return this.step('Drag and drop', () => this.locate(source).dragTo(this.locate(destination))); }
  scrollIntoView(target) { return this.step('Scroll into view', () => this.locate(target).scrollIntoViewIfNeeded()); }

  // Forms
  fill(target, value, name = String(target)) { return this.step(`Type into ${name}`, () => this.locate(target).fill(value)); }
  /** Types key by key, for fields that react to each key press. */
  typeSlowly(target, value, delayMs = 50) { return this.step('Type key by key', () => this.locate(target).pressSequentially(value, { delay: delayMs })); }
  clear(target) { return this.step('Clear field', () => this.locate(target).clear()); }
  selectByText(target, text) { return this.step(`Select "${text}"`, async () => { await this.locate(target).selectOption({ label: text }); }); }
  selectByValue(target, value) { return this.step(`Select value ${value}`, async () => { await this.locate(target).selectOption(value); }); }
  check(target) { return this.step('Tick checkbox', () => this.locate(target).check()); }
  uncheck(target) { return this.step('Untick checkbox', () => this.locate(target).uncheck()); }
  uploadFile(target, ...files) { return this.step(`Upload ${files.map((f) => path.basename(f)).join(', ')}`, () => this.locate(target).setInputFiles(files)); }

  // Reading
  async text(target) { return ((await this.locate(target).textContent()) || '').trim(); }
  async texts(target) { return (await this.locate(target).allTextContents()).map((t) => t.trim()); }
  value(target) { return this.locate(target).inputValue(); }
  attribute(target, name) { return this.locate(target).getAttribute(name); }
  count(target) { return this.locate(target).count(); }
  isVisible(target) { return this.locate(target).isVisible(); }

  /** Reads an HTML table as a list of rows keyed by column header. */
  readTable(target) {
    return this.step('Read table', () => this.locate(target).evaluate((table) => {
      const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => (h.textContent || '').trim());
      return Array.from(table.querySelectorAll('tbody tr')).map((row) => {
        const cells = Array.from(row.querySelectorAll('td')).map((c) => (c.textContent || '').trim());
        return Object.fromEntries(cells.map((c, i) => [headers[i] || `column${i + 1}`, c]));
      });
    }));
  }

  // Waits, only for cases auto waiting does not cover
  waitForVisible(target) { return this.step('Wait until visible', () => expect(this.locate(target)).toBeVisible()); }
  waitForHidden(target) { return this.step('Wait until hidden', () => expect(this.locate(target)).toBeHidden()); }
  waitForNetworkIdle() { return this.step('Wait for the network to go quiet', () => this.page.waitForLoadState('networkidle')); }
  waitForResponse(urlPart) { return this.step(`Wait for response ${urlPart}`, () => this.page.waitForResponse((r) => r.url().includes(urlPart))); }

  // Frames, tabs and dialogs
  frame(selector) { return this.page.frameLocator(selector); }
  frameByName(name) { return this.page.frame({ name }); }

  /** Runs an action that opens a new tab and returns that tab. */
  newTab(action) {
    return this.step('Open new tab', async () => {
      const [tab] = await Promise.all([this.page.context().waitForEvent('page'), action()]);
      await tab.waitForLoadState();
      return tab;
    });
  }

  /** Accepts the next alert, confirm or prompt. Call before the action that opens it. */
  acceptNextDialog(promptText) { this.page.once('dialog', (d) => d.accept(promptText)); }
  dismissNextDialog() { this.page.once('dialog', (d) => d.dismiss()); }

  /** Runs an action that downloads a file and saves it in downloads/. Returns the saved path. */
  download(action, folder = 'downloads') {
    return this.step('Download file', async () => {
      const [file] = await Promise.all([this.page.waitForEvent('download'), action()]);
      const target = path.join(ensureFolder(folder), file.suggestedFilename());
      await file.saveAs(target);
      return target;
    });
  }

  // Browser state
  executeScript(script, arg) { return this.page.evaluate(script, arg); }
  cookies() { return this.page.context().cookies(); }
  addCookie(name, value, url = this.page.url()) { return this.page.context().addCookies([{ name, value, url }]); }
  clearCookies() { return this.page.context().clearCookies(); }
  localStorageItem(key) { return this.page.evaluate((k) => localStorage.getItem(k), key); }
  setLocalStorageItem(key, value) { return this.page.evaluate(([k, v]) => localStorage.setItem(k, v), [key, value]); }

  /** Adds a screenshot to the report under the given name. */
  async screenshot(name) {
    await test.info().attach(name, { body: await this.page.screenshot({ fullPage: true }), contentType: 'image/png' });
  }
}

module.exports = { UiActions };
