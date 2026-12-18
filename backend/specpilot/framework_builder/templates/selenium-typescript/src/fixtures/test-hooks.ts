import type { WebDriver } from 'selenium-webdriver';
import { createDriver } from '../browser/browser-factory';
import { UiActions } from '../actions/ui-actions';
import { attach } from '../reporting/attachments';
import { log } from '../utils/log-utils';

/**
 * Gives each test a fresh browser and closes it afterwards.
 * Call useBrowser() inside describe(). On failure it saves a screenshot and the page address for the report.
 *
 *   const browser = useBrowser();
 *   it('...', async () => { await new LoginPage(browser.driver).open(); });
 */
export interface BrowserSession {
  driver: WebDriver;
  ui: UiActions;
}

export function useBrowser(): BrowserSession {
  const session = {} as BrowserSession;

  beforeEach(async function () {
    session.driver = await createDriver();
    session.ui = new UiActions(session.driver);
  });

  afterEach(async function () {
    const test = this.currentTest;
    if (!session.driver) return;
    try {
      // A failed attempt that will be retried has no state yet, so anything not passed or skipped counts as failed.
      if (test && test.state !== 'passed' && test.state !== 'pending' && !test.isPending()) {
        const attempt = (test as unknown as { currentRetry(): number }).currentRetry();
        attach(test.fullTitle(), attempt, 'screenshot.png', await session.ui.screenshot());
        attach(test.fullTitle(), attempt, 'page-url.txt', await session.driver.getCurrentUrl(), 'text/plain');
      }
    } catch (error) {
      log.warn(`Could not save failure details: ${(error as Error).message}`);
    } finally {
      await session.driver.quit().catch(() => undefined);
    }
  });

  return session;
}
