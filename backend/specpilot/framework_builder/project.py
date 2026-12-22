"""The standard framework for projects (test cases, then framework, then scripts).

A project gets the same framework as the standalone Framework builder, without the
practice-shop sample. On top of it come a few project files:

* ``AppBasePage``: extends the standard ``BasePage`` and adds what generated page
  objects need: open a path, sign in when the login form shows, replay the setup
  steps exploration recorded, and small element helpers.
* Sign-in and OTP support: ``auth``, ``otp`` and ``credentials`` in a ``support`` folder.

Generated pages and tests then go into the standard folders (pages beside the
standard ones, tests in feature folders), and every value they read from the
environment goes through the framework's own settings, so ``.env`` and
``environments/<env>.env`` work for them too.
"""

from __future__ import annotations

import posixpath
import re

from ..generators.codegen import GenFile, java_pkg, main_java_dir
from .builder import BuildOptions, OPTIONS, build
from .network_support import network_files

#: The runner each standard framework uses. Projects with another runner keep the older layout.
STANDARD_RUNNERS = {
    ("playwright", "typescript"): "playwright-test", ("playwright", "javascript"): "playwright-test",
    ("playwright", "python"): "pytest", ("playwright", "java"): "testng",
    ("selenium", "typescript"): "mocha", ("selenium", "javascript"): "mocha",
    ("selenium", "python"): "pytest", ("selenium", "java"): "testng",
    ("cypress", "typescript"): "cypress", ("cypress", "javascript"): "cypress",
}

#: Packages the API tests need, by API library.
API_DEPENDENCIES = {
    "axios": {"axios": "1.13.2"}, "supertest": {"axios": "1.13.2"},
    "requests": {"requests": "2.32.5"}, "httpx": {"httpx": "0.28.1"},
    "rest-assured": {"io.rest-assured:rest-assured": "5.5.6"},
}

#: Values the generated code reads. Secrets stay empty and are filled from .env or CI secrets.
PROJECT_ENV = """
# AutoQA Studio project values. Fill these in .env or as CI secret variables. Never commit real values.
# Card values must be published sandbox test cards only (used by full journey tests).
SP_CARD_NUMBER=
SP_CARD_EXPIRY=
SP_CARD_CVV=
SP_CARD_NAME=
# One-time passwords: manual, totp or mailbox.
SP_OTP_METHOD=manual
SP_TOTP_SECRET=
SP_MAILBOX_API_URL=
SP_MAILBOX_TOKEN=
"""


def standard_supported(profile: dict) -> bool:
    """True when the project's choices match a standard framework (UI tool, language and its standard runner)."""
    key = (profile.get("tool") or "", profile.get("language") or "")
    if key not in STANDARD_RUNNERS or key[0] not in OPTIONS["tools"]:
        return False
    runner = profile.get("runner")
    return not runner or runner == STANDARD_RUNNERS[key]


def prepare_profile(profile: dict) -> dict:
    """Profile settings that make the code generator write into the standard layout."""
    out = dict(profile)
    out["standard"] = True
    out["scaffold"] = True  # page objects sign in and replay setup steps through AppBasePage
    out["runner"] = STANDARD_RUNNERS[(out["tool"], out["language"])]
    out["base_package"] = out.get("base_package") or "com.company.automation"
    out.pop("folders", None)
    lang = out["language"]
    if out["tool"] == "cypress":
        out["base_classes"] = []
    elif lang == "python":
        out["base_classes"] = [{"name": "AppBasePage", "path": "framework/pages/app_base_page.py", "methods": ["goto", "is_on"]}]
    elif lang == "java":
        out["base_classes"] = [{"name": "AppBasePage", "path": f"{main_java_dir(out, 'pages')}/AppBasePage.java", "methods": ["goTo", "isOn"]}]
    else:
        out["base_classes"] = [{"name": "AppBasePage", "path": f"src/pages/app-base-page.{'ts' if lang == 'typescript' else 'js'}", "methods": ["goto", "isOn"]}]
    return out


# --------------------------------------------------------------------------- AppBasePage

_PW_TS = """import type { Locator } from '@playwright/test';
import { BasePage } from './base-page';
import { loginIfNeeded } from '../support/auth';

/**
 * Base for the page objects AutoQA Studio generates from exploration.
 * It adds sign-in and screen setup to the standard BasePage. Write your own page objects on BasePage.
 */
export class AppBasePage extends BasePage {
  protected readonly path: string = '';

  /**
   * Opens a path. Signs in first when the app shows the login form.
   * Screens that need app state (for example items in a cart) replay the setup steps
   * that exploration recorded. A step whose element is not there is skipped.
   */
  async goto(path: string, setup: [string, string][] = []): Promise<void> {
    await this.page.goto(path);
    if (await loginIfNeeded(this.page)) await this.page.goto(path);
    for (const [stepPath, css] of setup) {
      await this.page.goto(stepPath);
      await this.page.waitForLoadState('networkidle').catch(() => undefined);
      if ((await this.page.locator(css).count()) === 0) continue;
      await this.page.locator(css).first().click();
      await this.page.waitForLoadState('networkidle').catch(() => undefined);
    }
    if (setup.length) await this.page.goto(path);
    // Wait for the page scripts to finish loading so buttons have their handlers.
    await this.page.waitForLoadState('networkidle').catch(() => undefined);
    if (!this.isOn(path)) {
      throw new Error(`Precondition not met: opening ${path} landed on ${this.page.url()}. This screen needs app state, for example items in a cart.`);
    }
  }

  /** True when the browser is on the given path. */
  isOn(path: string): boolean {
    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');
    const got = new URL(this.page.url()).pathname.replace(/\\/$/, '');
    return want === '' || got === want;
  }

  /** Validation messages shown on the page. */
  errorMessages(): Locator {
    return this.page.locator('[role=alert], .error, .invalid-feedback, .field-error');
  }
}
"""

_PW_JS = """const { BasePage } = require('./base-page');
const { loginIfNeeded } = require('../support/auth');

/**
 * Base for the page objects AutoQA Studio generates from exploration.
 * It adds sign-in and screen setup to the standard BasePage. Write your own page objects on BasePage.
 */
class AppBasePage extends BasePage {
  path = '';

  /**
   * Opens a path. Signs in first when the app shows the login form.
   * Screens that need app state (for example items in a cart) replay the setup steps
   * that exploration recorded. A step whose element is not there is skipped.
   */
  async goto(path, setup = []) {
    await this.page.goto(path);
    if (await loginIfNeeded(this.page)) await this.page.goto(path);
    for (const [stepPath, css] of setup) {
      await this.page.goto(stepPath);
      await this.page.waitForLoadState('networkidle').catch(() => undefined);
      if ((await this.page.locator(css).count()) === 0) continue;
      await this.page.locator(css).first().click();
      await this.page.waitForLoadState('networkidle').catch(() => undefined);
    }
    if (setup.length) await this.page.goto(path);
    // Wait for the page scripts to finish loading so buttons have their handlers.
    await this.page.waitForLoadState('networkidle').catch(() => undefined);
    if (!this.isOn(path)) {
      throw new Error(`Precondition not met: opening ${path} landed on ${this.page.url()}. This screen needs app state, for example items in a cart.`);
    }
  }

  /** True when the browser is on the given path. */
  isOn(path) {
    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');
    const got = new URL(this.page.url()).pathname.replace(/\\/$/, '');
    return want === '' || got === want;
  }

  /** Validation messages shown on the page. */
  errorMessages() {
    return this.page.locator('[role=alert], .error, .invalid-feedback, .field-error');
  }
}

module.exports = { AppBasePage };
"""

_SE_TS = """import { By, WebElement } from 'selenium-webdriver';
import { Select } from 'selenium-webdriver/lib/select';
import { BasePage } from './base-page';
import { loginIfNeeded } from '../support/auth';
import { trackRequests, waitForRequests } from '../support/network';
import { config } from '../config/config';

/**
 * Base for the page objects AutoQA Studio generates from exploration.
 * It adds sign-in, screen setup and short element helpers to the standard BasePage.
 * The helpers use UiActions, so clicks wait, scroll the element into view and retry when something covers it.
 */
export class AppBasePage extends BasePage {
  protected readonly path: string = '';

  get baseUrl(): string {
    return config.baseUrl;
  }

  /**
   * Opens a path. Signs in first when the app shows the login form.
   * Screens that need app state replay the setup steps that exploration recorded.
   */
  async goto(path: string, setup: [string, string][] = []): Promise<void> {
    await this.openWithSetup(path, setup);
    // Some apps end a session early and send the browser back to the login form. Sign in again and repeat once.
    if (!(await this.isOn(path)) && (await loginIfNeeded(this.driver))) await this.openWithSetup(path, setup);
    if (!(await this.isOn(path))) {
      throw new Error(`Precondition not met: opening ${path} landed on ${await this.driver.getCurrentUrl()}. This screen needs app state, for example items in a cart.`);
    }
  }

  private async openWithSetup(path: string, setup: [string, string][]): Promise<void> {
    await this.ui.open(path);
    if (await loginIfNeeded(this.driver)) await this.ui.open(path);
    for (const [stepPath, css] of setup) {
      await this.ui.open(stepPath);
      // Pages often load their data after the page itself. Wait for it, or the click finds a button that does nothing yet.
      await waitForRequests(this.driver);
      if ((await this.driver.findElements(By.css(css))).length === 0) continue;
      // The click may save something in the background (for example Add to cart). Let it finish before moving on.
      await trackRequests(this.driver);
      await this.ui.click(By.css(css));
      await waitForRequests(this.driver);
    }
    if (setup.length) await this.ui.open(path);
    await waitForRequests(this.driver);
  }

  /** True when the browser is on the given path. */
  async isOn(path: string): Promise<boolean> {
    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');
    const got = new URL(await this.driver.getCurrentUrl()).pathname.replace(/\\/$/, '');
    return want === '' || got === want;
  }

  find(by: By): Promise<WebElement> {
    return this.ui.waitForVisible(by);
  }

  type(by: By, value: string): Promise<void> {
    return this.ui.type(by, value);
  }

  click(by: By): Promise<void> {
    return this.ui.click(by);
  }

  /** Picks an option by its visible text. An empty text picks the first option (the placeholder). */
  async choose(by: By, text: string): Promise<void> {
    if (text === '') {
      await new Select(await this.find(by)).selectByIndex(0);
      return;
    }
    await this.ui.selectByText(by, text);
  }

  /** True when any element that matches is shown. Waits up to 3 seconds, because some apps validate after a short delay. */
  async isVisible(by: By, timeoutMs = 3000): Promise<boolean> {
    const end = Date.now() + timeoutMs;
    do {
      for (const el of await this.driver.findElements(by)) {
        if (await el.isDisplayed().catch(() => false)) return true;
      }
      await this.driver.sleep(200);
    } while (Date.now() < end);
    return false;
  }
}
"""

_SE_JS = """const { By } = require('selenium-webdriver');
const { Select } = require('selenium-webdriver/lib/select');
const { BasePage } = require('./base-page');
const { loginIfNeeded } = require('../support/auth');
const { trackRequests, waitForRequests } = require('../support/network');
const { config } = require('../config/config');

/**
 * Base for the page objects AutoQA Studio generates from exploration.
 * It adds sign-in, screen setup and short element helpers to the standard BasePage.
 * The helpers use UiActions, so clicks wait, scroll the element into view and retry when something covers it.
 */
class AppBasePage extends BasePage {
  path = '';

  get baseUrl() {
    return config.baseUrl;
  }

  /**
   * Opens a path. Signs in first when the app shows the login form.
   * Screens that need app state replay the setup steps that exploration recorded.
   */
  async goto(path, setup = []) {
    await this.openWithSetup(path, setup);
    // Some apps end a session early and send the browser back to the login form. Sign in again and repeat once.
    if (!(await this.isOn(path)) && (await loginIfNeeded(this.driver))) await this.openWithSetup(path, setup);
    if (!(await this.isOn(path))) {
      throw new Error(`Precondition not met: opening ${path} landed on ${await this.driver.getCurrentUrl()}. This screen needs app state, for example items in a cart.`);
    }
  }

  async openWithSetup(path, setup) {
    await this.ui.open(path);
    if (await loginIfNeeded(this.driver)) await this.ui.open(path);
    for (const [stepPath, css] of setup) {
      await this.ui.open(stepPath);
      // Pages often load their data after the page itself. Wait for it, or the click finds a button that does nothing yet.
      await waitForRequests(this.driver);
      if ((await this.driver.findElements(By.css(css))).length === 0) continue;
      // The click may save something in the background (for example Add to cart). Let it finish before moving on.
      await trackRequests(this.driver);
      await this.ui.click(By.css(css));
      await waitForRequests(this.driver);
    }
    if (setup.length) await this.ui.open(path);
    await waitForRequests(this.driver);
  }

  /** True when the browser is on the given path. */
  async isOn(path) {
    const want = new URL(path, 'http://x').pathname.replace(/\\/$/, '');
    const got = new URL(await this.driver.getCurrentUrl()).pathname.replace(/\\/$/, '');
    return want === '' || got === want;
  }

  find(by) {
    return this.ui.waitForVisible(by);
  }

  type(by, value) {
    return this.ui.type(by, value);
  }

  click(by) {
    return this.ui.click(by);
  }

  /** Picks an option by its visible text. An empty text picks the first option (the placeholder). */
  async choose(by, text) {
    if (text === '') {
      await new Select(await this.find(by)).selectByIndex(0);
      return;
    }
    await this.ui.selectByText(by, text);
  }

  /** True when any element that matches is shown. Waits up to 3 seconds, because some apps validate after a short delay. */
  async isVisible(by, timeoutMs = 3000) {
    const end = Date.now() + timeoutMs;
    do {
      for (const el of await this.driver.findElements(by)) {
        if (await el.isDisplayed().catch(() => false)) return true;
      }
      await this.driver.sleep(200);
    } while (Date.now() < end);
    return false;
  }
}

module.exports = { AppBasePage };
"""

_PW_PY = '''"""Base for the page objects AutoQA Studio generates from exploration.

It adds sign-in and screen setup to the standard BasePage. Write your own page objects on BasePage.
"""

from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import Locator, Page

from framework.pages.base_page import BasePage
from framework.support.auth import login_if_needed


class AppBasePage(BasePage):
    def __init__(self, page: Page) -> None:
        super().__init__(page)

    def goto(self, path: str, setup: list | tuple = ()) -> None:
        """Open a path. Sign in first when the app shows the login form.

        Screens that need app state (for example items in a cart) replay the setup steps
        that exploration recorded. A step whose element is not there is skipped.
        """
        self.page.goto(path)
        if login_if_needed(self.page):
            self.page.goto(path)
        for step_path, css in setup:
            self.page.goto(step_path)
            self._settle()
            if self.page.locator(css).count() == 0:
                continue
            self.page.locator(css).first.click()
            self._settle()
        if setup:
            self.page.goto(path)
        self._settle()
        if not self.is_on(path):
            raise AssertionError(f"Precondition not met: opening {path} landed on {self.page.url}. This screen needs app state, for example items in a cart.")

    def _settle(self) -> None:
        """Wait for the page scripts to finish loading so buttons have their handlers."""
        try:
            self.page.wait_for_load_state("networkidle")
        except Exception:  # noqa: BLE001 - busy pages never go idle
            pass

    def is_on(self, path: str) -> bool:
        """True when the browser is on the given path."""
        want = urlparse(path).path.rstrip("/")
        return want == "" or urlparse(self.page.url).path.rstrip("/") == want

    def error_messages(self) -> Locator:
        """Validation messages shown on the page."""
        return self.page.locator("[role=alert], .error, .invalid-feedback, .field-error")
'''

_SE_PY = '''"""Base for the page objects AutoQA Studio generates from exploration.

It adds sign-in, screen setup and short element helpers to the standard BasePage.
The helpers use UiActions, so clicks wait, scroll the element into view and retry when something covers it.
"""

from __future__ import annotations

import time
from urllib.parse import urlparse

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import Select

from framework.config import config
from framework.pages.base_page import BasePage
from framework.support.auth import login_if_needed
from framework.support.network import track_requests, wait_for_requests


class AppBasePage(BasePage):
    def __init__(self, driver: WebDriver, base_url: str = "") -> None:
        super().__init__(driver)
        self.base_url = base_url or config.base_url

    def goto(self, path: str, setup: list | tuple = ()) -> None:
        """Open a path. Sign in first when the app shows the login form. Replay the setup steps recorded for screens that need app state."""
        self._open_with_setup(path, setup)
        # Some apps end a session early and send the browser back to the login form. Sign in again and repeat once.
        if not self.is_on(path) and login_if_needed(self.driver):
            self._open_with_setup(path, setup)
        if not self.is_on(path):
            raise AssertionError(f"Precondition not met: opening {path} landed on {self.driver.current_url}. This screen needs app state, for example items in a cart.")

    def _open_with_setup(self, path: str, setup: list | tuple) -> None:
        self.ui.open(path)
        if login_if_needed(self.driver):
            self.ui.open(path)
        for step_path, css in setup:
            self.ui.open(step_path)
            # Pages often load their data after the page itself. Wait for it, or the click finds a button that does nothing yet.
            wait_for_requests(self.driver)
            if not self.driver.find_elements("css selector", css):
                continue
            # The click may save something in the background (for example Add to cart). Let it finish before moving on.
            track_requests(self.driver)
            self.ui.click(("css selector", css))
            wait_for_requests(self.driver)
        if setup:
            self.ui.open(path)
        wait_for_requests(self.driver)

    def is_on(self, path: str) -> bool:
        """True when the browser is on the given path."""
        want = urlparse(path).path.rstrip("/")
        return want == "" or urlparse(self.driver.current_url).path.rstrip("/") == want

    def find(self, locator) -> WebElement:
        return self.ui.wait_for_visible(locator)

    def type(self, locator, value: str) -> None:
        self.ui.type(locator, value)

    def click(self, locator) -> None:
        self.ui.click(locator)

    def choose(self, locator, text: str) -> None:
        """Picks an option by its visible text. An empty text picks the first option (the placeholder)."""
        if text == "":
            Select(self.find(locator)).select_by_index(0)
            return
        self.ui.select_by_text(locator, text)

    def is_visible(self, locator, timeout: float = 3.0) -> bool:
        """True when any element that matches is shown. Waits up to 3 seconds, because some apps validate after a short delay."""
        end = time.monotonic() + timeout
        while True:
            for el in self.driver.find_elements(*locator):
                try:
                    if el.is_displayed():
                        return True
                except WebDriverException:
                    pass
            if time.monotonic() >= end:
                return False
            time.sleep(0.2)
'''

_PW_JAVA = """package __PKG__.pages;

import __PKG__.support.Login;
import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.LoadState;
import java.net.URI;

/**
 * Base for the page objects AutoQA Studio generates from exploration.
 * It adds sign-in and screen setup to the standard BasePage. Write your own page objects on BasePage.
 */
public abstract class AppBasePage extends BasePage {

    protected AppBasePage(Page page) {
        super(page);
    }

    @Override
    protected String path() {
        return "";
    }

    /** Opens a path and signs in first when the app shows the login form. */
    protected void goTo(String path) {
        goTo(path, new String[0][]);
    }

    /**
     * Opens a path. Signs in first when the app shows the login form.
     * Screens that need app state replay the setup steps that exploration recorded.
     */
    protected void goTo(String path, String[][] setup) {
        browser.open(path);
        if (Login.ifNeeded(page)) {
            browser.open(path);
        }
        for (String[] step : setup) {
            browser.open(step[0]);
            settle();
            if (page.locator(step[1]).count() == 0) {
                continue;
            }
            page.locator(step[1]).first().click();
            settle();
        }
        if (setup.length > 0) {
            browser.open(path);
        }
        settle();
        if (!isOn(path)) {
            throw new IllegalStateException("Precondition not met: opening " + path + " landed on " + page.url()
                    + ". This screen needs app state, for example items in a cart.");
        }
    }

    private void settle() {
        try {
            page.waitForLoadState(LoadState.NETWORKIDLE);
        } catch (RuntimeException e) {
            // Busy pages never go idle.
        }
    }

    /** True when the browser is on the given path. */
    public boolean isOn(String path) {
        String want = URI.create("http://x").resolve(path).getPath().replaceAll("/$", "");
        String got = URI.create(page.url()).getPath().replaceAll("/$", "");
        return want.isEmpty() || got.equals(want);
    }

    /** Validation messages shown on the page. */
    public Locator errorMessages() {
        return page.locator("[role=alert], .error, .invalid-feedback, .field-error");
    }
}
"""

_SE_JAVA = """package __PKG__.pages;

import __PKG__.config.Config;
import __PKG__.support.Login;
import __PKG__.support.Network;
import java.net.URI;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;
import org.openqa.selenium.WebDriverException;
import org.openqa.selenium.WebElement;
import org.openqa.selenium.support.ui.Select;

/**
 * Base for the page objects AutoQA Studio generates from exploration.
 * It adds sign-in, screen setup and short element helpers to the standard BasePage.
 * The helpers use ElementActions, so clicks wait, scroll the element into view and retry when something covers it.
 */
public abstract class AppBasePage extends BasePage {

    protected AppBasePage(WebDriver driver) {
        super(driver);
    }

    @Override
    protected String path() {
        return "";
    }

    protected String baseUrl() {
        return Config.get().baseUrl();
    }

    /** Opens a path and signs in first when the app shows the login form. */
    protected void goTo(String path) {
        goTo(path, new String[0][]);
    }

    /**
     * Opens a path. Signs in first when the app shows the login form.
     * Screens that need app state replay the setup steps that exploration recorded.
     */
    protected void goTo(String path, String[][] setup) {
        openWithSetup(path, setup);
        // Some apps end a session early and send the browser back to the login form. Sign in again and repeat once.
        if (!isOn(path) && Login.ifNeeded(driver)) {
            openWithSetup(path, setup);
        }
        if (!isOn(path)) {
            throw new IllegalStateException("Precondition not met: opening " + path + " landed on " + driver.getCurrentUrl()
                    + ". This screen needs app state, for example items in a cart.");
        }
    }

    private void openWithSetup(String path, String[][] setup) {
        browser.open(path);
        if (Login.ifNeeded(driver)) {
            browser.open(path);
        }
        for (String[] step : setup) {
            browser.open(step[0]);
            // Pages often load their data after the page itself. Wait for it, or the click finds a button that does nothing yet.
            Network.waitForRequests(driver);
            if (driver.findElements(By.cssSelector(step[1])).isEmpty()) {
                continue;
            }
            // The click may save something in the background (for example Add to cart). Let it finish before moving on.
            Network.trackRequests(driver);
            ui.click(By.cssSelector(step[1]));
            Network.waitForRequests(driver);
        }
        if (setup.length > 0) {
            browser.open(path);
        }
        Network.waitForRequests(driver);
    }

    /** True when the browser is on the given path. */
    public boolean isOn(String path) {
        String want = URI.create("http://x").resolve(path).getPath().replaceAll("/$", "");
        String got = URI.create(driver.getCurrentUrl()).getPath().replaceAll("/$", "");
        return want.isEmpty() || got.equals(want);
    }

    protected WebElement find(By locator) {
        return ui.waitForVisible(locator);
    }

    protected void type(By locator, String value) {
        ui.type(locator, value);
    }

    protected void click(By locator) {
        ui.click(locator);
    }

    /** Picks an option by its visible text. An empty text picks the first option (the placeholder). */
    protected void choose(By locator, String text) {
        if (text.isEmpty()) {
            new Select(find(locator)).selectByIndex(0);
            return;
        }
        ui.selectByText(locator, text);
    }

    /** True when any element that matches is shown. Waits up to 3 seconds, because some apps validate after a short delay. */
    public boolean isVisible(By locator) {
        long end = System.currentTimeMillis() + 3000;
        while (true) {
            for (WebElement el : driver.findElements(locator)) {
                try {
                    if (el.isDisplayed()) {
                        return true;
                    }
                } catch (WebDriverException ignored) {
                    // The element changed while we looked at it. Check the next one.
                }
            }
            if (System.currentTimeMillis() >= end) {
                return false;
            }
            try {
                Thread.sleep(200);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return false;
            }
        }
    }
}
"""

_CY_LOGIN = """// Sign-in command. Selectors were recorded by AutoQA Studio exploration.
// The account comes from TEST_USERNAME and TEST_PASSWORD (.env or CI secrets), read with cy.env.
const LOGIN = __CFG__;

Cypress.Commands.add('loginIfNeeded', () => {
  if (!LOGIN.user || !LOGIN.password) return;
  // Some apps redirect to the login form a moment after the page loads. Wait for the page, not a fixed time.
  cy.document().its('readyState').should('eq', 'complete');
  cy.get('body').then(($body) => {
    if ($body.find(LOGIN.password).length === 0) return;
    cy.env(['TEST_USERNAME', 'TEST_PASSWORD']).then(({ TEST_USERNAME, TEST_PASSWORD }) => {
      cy.get(LOGIN.user).clear().type(String(TEST_USERNAME), { log: false });
      cy.get(LOGIN.password).clear().type(String(TEST_PASSWORD), { log: false });
    });
    cy.get(LOGIN.submit).click();
    cy.get(LOGIN.password, { timeout: 20000 }).should('not.exist');
    if (LOGIN.otp) {
      cy.get('body').then(($b) => {
        if ($b.find(LOGIN.otp).length === 0) return;
        cy.location('hostname').then((host) => {
          cy.task('otp', host, { log: false }).then((code) => {
            cy.get(LOGIN.otp).type(String(code), { log: false });
            cy.get(LOGIN.otp_submit).click();
          });
        });
      });
    }
  });
});
"""

_CY_DTS = """declare global {
  namespace Cypress {
    interface Chainable {
      /** Signs in when the app shows the login form. Defined in cypress/support/login.ts. */
      loginIfNeeded(): Chainable<void>;
    }
  }
}

export {};
"""


def _app_base_page(p: dict) -> list[GenFile]:
    tool, lang = p["tool"], p["language"]
    if tool == "cypress":
        return []
    if lang == "python":
        return [GenFile("framework/pages/app_base_page.py", _PW_PY if tool == "playwright" else _SE_PY)]
    if lang == "java":
        code = (_PW_JAVA if tool == "playwright" else _SE_JAVA).replace("__PKG__", java_pkg(p))
        return [GenFile(f"{main_java_dir(p, 'pages')}/AppBasePage.java", code)]
    ts = lang == "typescript"
    code = {("playwright", True): _PW_TS, ("playwright", False): _PW_JS, ("selenium", True): _SE_TS, ("selenium", False): _SE_JS}[(tool, ts)]
    return [GenFile(f"src/pages/app-base-page.{'ts' if ts else 'js'}", code)]


def _support_files(p: dict) -> list[GenFile]:
    """Sign-in, OTP and credential helpers, placed in the standard layout."""
    from ..generators.auth import _cfg, _js_obj, auth_files
    from ..generators.scaffold import CREDS_TS, OTP_PY, OTP_TS, _otp_java, _strip_ts

    tool, lang = p["tool"], p["language"]
    files: list[GenFile] = []
    if lang in ("typescript", "javascript"):
        ts = lang == "typescript"
        x = "ts" if ts else "js"
        files.append(GenFile(f"src/support/otp.{x}", OTP_TS if ts else _strip_ts(OTP_TS)))
        if tool == "cypress":
            files.append(GenFile(f"cypress/support/login.{x}", _CY_LOGIN.replace("__CFG__", _js_obj(_cfg(p.get("login"))))))
            if ts:
                files.append(GenFile("cypress/support/login-types.d.ts", _CY_DTS))
        else:
            files.append(GenFile(f"src/support/credentials.{x}", CREDS_TS if ts else _strip_ts(CREDS_TS)))
            files.extend(auth_files(p))
    elif lang == "python":
        files.append(GenFile("framework/support/__init__.py", '"""Sign-in and one-time password helpers for the generated tests."""\n'))
        files.append(GenFile("framework/support/otp.py", OTP_PY))
        for f in auth_files(p):
            files.append(GenFile("framework/support/auth.py", f.code))
    elif lang == "java":
        main = main_java_dir(p, "support")
        for f in _otp_java(java_pkg(p)) + auth_files(p):
            files.append(GenFile(f"{main}/{posixpath.basename(f.path)}", f.code))
    return [GenFile(f.path, f.code, "support") for f in files]


# --------------------------------------------------------------------------- settings in generated code

_RENAMES = (("SP_USERNAME", "TEST_USERNAME"), ("SP_PASSWORD", "TEST_PASSWORD"))


def _node_config_import(path: str, ts: bool) -> str:
    rel = posixpath.relpath("src/config/config", posixpath.dirname(path) or ".")
    rel = rel if rel.startswith(".") else "./" + rel
    return f"import {{ setting }} from '{rel}';\n" if ts else f"const {{ setting }} = require('{rel}');\n"


def _insert_after_imports(code: str, line: str, python: bool = False) -> str:
    lines = code.split("\n")
    at = 0
    in_doc = open_import = False
    for i, text in enumerate(lines):
        stripped = text.strip()
        if python and i == 0 and stripped.startswith('"""'):
            in_doc = not (stripped.count('"""') >= 2)
            at = i + 1
            continue
        if in_doc:
            at = i + 1
            if '"""' in stripped:
                in_doc = False
            continue
        if open_import:
            at = i + 1
            if (python and stripped.endswith(")")) or (not python and stripped.endswith(";")):
                open_import = False
            continue
        if stripped.startswith(("import ", "from ")) or (not python and re.match(r"(const|let) \{?[\w ,]+\}? = require\(", stripped)):
            at = i + 1
            # A multi-line import continues until its closing line.
            open_import = (python and stripped.endswith("(")) or (not python and not stripped.endswith(";"))
    lines.insert(at, line.rstrip("\n"))
    return "\n".join(lines)


def _cy_env_line(line: str) -> str:
    names = list(dict.fromkeys(re.findall(r"Cypress\.env\('(\w+)'\)", line)))
    if not names:
        return line
    indent = re.match(r"\s*", line).group(0)
    body = re.sub(r"Cypress\.env\('(\w+)'\)", r"String(\1 ?? '')", line.strip())
    return f"{indent}cy.env([{', '.join(repr(n) for n in names)}]).then(({{ {', '.join(names)} }}) => {{ {body} }});"


def adapt(f: GenFile, p: dict) -> GenFile:
    """Make a generated file read its values through the standard settings, so .env files work everywhere."""
    code, path = f.code, f.path
    pkg_path = java_pkg(p).replace(".", "/")
    if path.startswith(f"src/test/java/{pkg_path}/api/"):
        # TestNG runs the packages under tests, so API tests go to tests/api.
        path = path.replace(f"/{pkg_path}/api/", f"/{pkg_path}/tests/api/", 1)
        code = code.replace(f"package {java_pkg(p)}.api;", f"package {java_pkg(p)}.tests.api;", 1)
    f = GenFile(path, code, f.kind, f.cases, f.unverified)
    for old, new in _RENAMES:
        code = code.replace(old, new)
    path, lang, tool = f.path, p["language"], p["tool"]
    if tool == "playwright" and path.startswith("tests/") and path.endswith((".ts", ".js")):
        # Tests take test and expect from the framework fixtures, so the shared fixtures are available to them.
        rel = posixpath.relpath("src/fixtures/test-fixtures", posixpath.dirname(path))
        code = code.replace("from '@playwright/test';", f"from '{rel}';", 1).replace("require('@playwright/test');", f"require('{rel}');", 1)
    browser_side = tool == "cypress" and (path.startswith("cypress/") or path.startswith("src/pages/"))
    if path.startswith("cypress/e2e/api/"):
        # One request spans several lines and uses many settings, so all of them are read once before the tests.
        names = sorted(set(re.findall(r"Cypress\.env\('(\w+)'\)", code)))
        if names:
            code = re.sub(r"Cypress\.env\('(\w+)'\) \?\? ", r"settings.\1 || ", code)
            kind = ": Record<string, any>" if path.endswith(".ts") else ""
            code = (f"/** Values from the settings, read once before the tests. */\nlet settings{kind} = {{}};\nbefore(() => {{\n"
                    f"  cy.env([{', '.join(repr(n) for n in names)}]).then((values) => {{\n    settings = values;\n  }});\n}});\n\n") + code
    elif path.endswith((".ts", ".js")) and browser_side:
        code = "\n".join(_cy_env_line(line) for line in code.split("\n"))
    elif path.endswith((".ts", ".js")) and not path.startswith("src/config/"):
        new = re.sub(r"process\.env\.(\w+)", r"setting('\1')", code)
        new = re.sub(r"process\.env\[(\w+)\]", r"setting(\1)", new)
        if new != code:
            code = _insert_after_imports(new, _node_config_import(path, lang == "typescript" and path.endswith(".ts")))
    elif path.endswith(".py") and not path.startswith("framework/config/"):
        code = re.sub(r"^from support\.", "from framework.support.", code, flags=re.M)
        new = code.replace("os.environ.get(", "setting(")
        if new != code:
            code = _insert_after_imports(new, "from framework.config import setting", python=True)
    elif path.endswith(".java") and "/config/" not in path:
        new = re.sub(r"System\.getenv\(\)\.getOrDefault\(", "Config.get().text(", code)
        new = re.sub(r"System\.getenv\(([^()]*)\)", lambda m: f'Config.get().text({m.group(1)}, "")', new)
        if new != code:
            pkg = java_pkg(p)
            code = re.sub(r"^(package [\w.]+;\n)", rf"\1\nimport {pkg}.config.Config;\n", new, count=1, flags=re.M)
    return GenFile(f.path, code, f.kind, f.cases, f.unverified)


# --------------------------------------------------------------------------- the project framework

def _drop_template_examples(files: dict[str, str]) -> dict[str, str]:
    """The example login tests target a generic login form. A project's own generated tests replace them."""
    return {path: code for path, code in files.items()
            if not re.search(r"(^|/)tests/login/|cypress/e2e/login/", path)}


def _cypress_config(code: str, ts: bool) -> str:
    imp = "import { otpProvider } from './src/support/otp';\n" if ts else "const { otpProvider } = require('./src/support/otp');\n"
    code = _insert_after_imports(code, imp)
    cards = "".join(f"    {k}: setting('{k}'),\n" for k in ("SP_CARD_NUMBER", "SP_CARD_EXPIRY", "SP_CARD_CVV", "SP_CARD_NAME"))
    code = code.replace("    TEST_PASSWORD: config.password,\n",
                        "    TEST_PASSWORD: config.password,\n    // Sandbox test card for full journey tests (published test cards only).\n" + cards
                        + "    // Values of the Postman collection, for the API tests.\n    ...settingsStartingWith('PM_'),\n", 1)
    code = re.sub(r"(import|const) \{([^}]*)\bsetting\b", r"\1 {\2setting, settingsStartingWith", code, count=1)
    task = "      on('task', { otp: (site" + (": string" if ts else "") + ") => otpProvider().getOtp(site) });\n"
    return code.replace("      on('task', fileTasks);\n", "      on('task', fileTasks);\n" + task, 1)


def _python_conftest(code: str, tool: str) -> str:
    if tool != "selenium" or "def base_url(" in code:
        return code
    return code.rstrip("\n") + '''


@pytest.fixture(scope="session")
def base_url(settings: Config) -> str:
    """Address of the application under test, for generated page objects."""
    return settings.base_url
'''


def _readme_section(p: dict) -> str:
    lang = p["language"]
    pages = {"python": "framework/pages/", "java": main_java_dir(p, "pages") + "/"}.get(lang, "src/pages/")
    tests = "cypress/e2e/<feature>/" if p["tool"] == "cypress" else ("src/test/java/.../tests/<feature>/" if lang == "java" else "tests/<feature>/")
    return f"""

## Generated by AutoQA Studio

The page objects and tests that AutoQA Studio writes from your approved test cases live in the standard folders:

| What | Where |
|---|---|
| Page objects from exploration | `{pages}` (they extend `AppBasePage`, which adds sign-in and screen setup to `BasePage`) |
| Tests, one folder per feature | `{tests}` |
| Sign-in and one-time password helpers | the `support` folder next to the pages |

Each test starts with a comment that names its test case, the requirement and every step, so you can trace a failure back to the case.
`FRAMEWORK_GUIDE.md` explains the flow and every utility.
"""


def project_framework(profile: dict, project_name: str, base_url: str = "") -> list[GenFile]:
    """The standard framework plus the project layer, ready for generated pages and tests."""
    p = prepare_profile(profile)
    deps = dict(API_DEPENDENCIES.get(p.get("api_library") or "", {}))
    if p["language"] == "python":
        deps.update({"pyotp": "2.9.0", "requests": "2.32.5"})
    name = re.sub(r"[^a-z0-9-]+", "-", (project_name or "ui-tests").lower()).strip("-") or "ui-tests"
    options = BuildOptions(tool=p["tool"], language=p["language"], build_tool=p.get("build_tool") or "", project_name=name,
                           base_url=base_url or "https://example.com/", java_package=java_pkg(p), include_sample=False,
                           extra_dependencies=deps)
    files = _drop_template_examples({f.path: f.code for f in build(options)})
    ts = p["language"] == "typescript"
    for path in list(files):
        if path.startswith(".env.example"):
            files[path] = files[path].rstrip("\n") + "\n" + PROJECT_ENV
        elif path.startswith("cypress.config."):
            files[path] = _cypress_config(files[path], ts)
        elif path.startswith("cypress/support/e2e."):
            files[path] = files[path].rstrip("\n") + ("\nimport './login';\n" if ts else "\nrequire('./login');\n")
        elif path == "conftest.py":
            files[path] = _python_conftest(files[path], p["tool"])
        elif path == "README.md":
            files[path] = files[path].rstrip("\n") + _readme_section(p)
    out = [GenFile(path, code) for path, code in files.items()]
    out += [adapt(f, p) for f in _app_base_page(p) + _support_files(p) + network_files(p)]
    return out


def python_packages(paths: list[str]) -> list[GenFile]:
    """Every Python test folder needs an __init__.py, so test files with the same name in two folders do not clash."""
    have = set(paths)
    out: list[GenFile] = []
    for path in paths:
        if not (path.startswith("tests/") and path.endswith(".py")):
            continue
        folder = posixpath.dirname(path)
        while folder and folder != ".":
            init = f"{folder}/__init__.py"
            if init not in have:
                have.add(init)
                out.append(GenFile(init, ""))
            folder = posixpath.dirname(folder)
    return out
