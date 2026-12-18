import * as path from 'node:path';
import { expect, test, type Download, type Frame, type FrameLocator, type Locator, type Page } from '@playwright/test';
import { ensureFolder } from '../utils/files/folder-utils';

type Target = string | Locator;

/**
 * Common browser actions. Each one shows as a named step in the report.
 * Playwright already waits for elements, so these methods add no extra waits.
 * Page objects may also call the Playwright API directly.
 */
export class UiActions {
  readonly page: Page;

  constructor(page: Page) {
    this.page = page;
  }

  locate(target: Target): Locator {
    return typeof target === 'string' ? this.page.locator(target) : target;
  }

  private step<T>(title: string, body: () => Promise<T>): Promise<T> {
    return test.step(title, body, { box: true });
  }

  // Navigation
  open(url: string) { return this.step(`Open ${url || 'start page'}`, async () => { await this.page.goto(url); }); }
  reload() { return this.step('Reload the page', async () => { await this.page.reload(); }); }
  goBack() { return this.step('Go back', async () => { await this.page.goBack(); }); }
  waitForUrl(url: string | RegExp) { return this.step(`Wait for URL ${url}`, () => this.page.waitForURL(url)); }

  // Mouse and keyboard
  click(target: Target, name = String(target)) { return this.step(`Click ${name}`, () => this.locate(target).click()); }
  doubleClick(target: Target, name = String(target)) { return this.step(`Double click ${name}`, () => this.locate(target).dblclick()); }
  rightClick(target: Target, name = String(target)) { return this.step(`Right click ${name}`, () => this.locate(target).click({ button: 'right' })); }
  hover(target: Target, name = String(target)) { return this.step(`Hover ${name}`, () => this.locate(target).hover()); }
  press(key: string) { return this.step(`Press ${key}`, () => this.page.keyboard.press(key)); }
  dragAndDrop(source: Target, destination: Target) { return this.step('Drag and drop', () => this.locate(source).dragTo(this.locate(destination))); }
  scrollIntoView(target: Target) { return this.step('Scroll into view', () => this.locate(target).scrollIntoViewIfNeeded()); }

  // Forms
  fill(target: Target, value: string, name = String(target)) { return this.step(`Type into ${name}`, () => this.locate(target).fill(value)); }
  /** Types key by key, for fields that react to each key press. */
  typeSlowly(target: Target, value: string, delayMs = 50) { return this.step('Type key by key', () => this.locate(target).pressSequentially(value, { delay: delayMs })); }
  clear(target: Target) { return this.step('Clear field', () => this.locate(target).clear()); }
  selectByText(target: Target, text: string) { return this.step(`Select "${text}"`, async () => { await this.locate(target).selectOption({ label: text }); }); }
  selectByValue(target: Target, value: string) { return this.step(`Select value ${value}`, async () => { await this.locate(target).selectOption(value); }); }
  check(target: Target) { return this.step('Tick checkbox', () => this.locate(target).check()); }
  uncheck(target: Target) { return this.step('Untick checkbox', () => this.locate(target).uncheck()); }
  uploadFile(target: Target, ...files: string[]) { return this.step(`Upload ${files.map((f) => path.basename(f)).join(', ')}`, () => this.locate(target).setInputFiles(files)); }

  // Reading
  async text(target: Target): Promise<string> { return ((await this.locate(target).textContent()) || '').trim(); }
  async texts(target: Target): Promise<string[]> { return (await this.locate(target).allTextContents()).map((t) => t.trim()); }
  value(target: Target): Promise<string> { return this.locate(target).inputValue(); }
  attribute(target: Target, name: string): Promise<string | null> { return this.locate(target).getAttribute(name); }
  count(target: Target): Promise<number> { return this.locate(target).count(); }
  isVisible(target: Target): Promise<boolean> { return this.locate(target).isVisible(); }

  /** Reads an HTML table as a list of rows keyed by column header. */
  readTable(target: Target) {
    return this.step('Read table', () => this.locate(target).evaluate((table) => {
      const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => (h.textContent || '').trim());
      return Array.from(table.querySelectorAll('tbody tr')).map((row) => {
        const cells = Array.from(row.querySelectorAll('td')).map((c) => (c.textContent || '').trim());
        return Object.fromEntries(cells.map((c, i) => [headers[i] || `column${i + 1}`, c]));
      });
    }));
  }

  // Waits, only for cases auto waiting does not cover
  waitForVisible(target: Target) { return this.step('Wait until visible', () => expect(this.locate(target)).toBeVisible()); }
  waitForHidden(target: Target) { return this.step('Wait until hidden', () => expect(this.locate(target)).toBeHidden()); }
  waitForNetworkIdle() { return this.step('Wait for the network to go quiet', () => this.page.waitForLoadState('networkidle')); }
  waitForResponse(urlPart: string) { return this.step(`Wait for response ${urlPart}`, () => this.page.waitForResponse((r) => r.url().includes(urlPart))); }

  // Frames, tabs and dialogs
  frame(selector: string): FrameLocator { return this.page.frameLocator(selector); }
  frameByName(name: string): Frame | null { return this.page.frame({ name }); }

  /** Runs an action that opens a new tab and returns that tab. */
  newTab(action: () => Promise<unknown>): Promise<Page> {
    return this.step('Open new tab', async () => {
      const [tab] = await Promise.all([this.page.context().waitForEvent('page'), action()]);
      await tab.waitForLoadState();
      return tab;
    });
  }

  /** Accepts the next alert, confirm or prompt. Call before the action that opens it. */
  acceptNextDialog(promptText?: string) { this.page.once('dialog', (d) => d.accept(promptText)); }
  dismissNextDialog() { this.page.once('dialog', (d) => d.dismiss()); }

  /** Runs an action that downloads a file and saves it in downloads/. Returns the saved path. */
  download(action: () => Promise<unknown>, folder = 'downloads'): Promise<string> {
    return this.step('Download file', async () => {
      const [file]: [Download, unknown] = await Promise.all([this.page.waitForEvent('download'), action()]);
      const target = path.join(ensureFolder(folder), file.suggestedFilename());
      await file.saveAs(target);
      return target;
    });
  }

  // Browser state
  executeScript<T>(script: string | ((arg: unknown) => T), arg?: unknown) { return this.page.evaluate(script as never, arg) as Promise<T>; }
  cookies() { return this.page.context().cookies(); }
  addCookie(name: string, value: string, url = this.page.url()) { return this.page.context().addCookies([{ name, value, url }]); }
  clearCookies() { return this.page.context().clearCookies(); }
  localStorageItem(key: string) { return this.page.evaluate((k) => localStorage.getItem(k), key); }
  setLocalStorageItem(key: string, value: string) { return this.page.evaluate(([k, v]) => localStorage.setItem(k, v), [key, value]); }

  /** Adds a screenshot to the report under the given name. */
  async screenshot(name: string): Promise<void> {
    await test.info().attach(name, { body: await this.page.screenshot({ fullPage: true }), contentType: 'image/png' });
  }
}
