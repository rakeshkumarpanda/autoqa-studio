"""Login helpers for new framework scaffolds (plan 7.13.6).

The exploration agent records how the login form and the OTP form look (CSS
selectors only, never values). New scaffolds get a small helper that fills that
form with credentials from environment variables and asks the OTP provider for
the code. Page objects call it from their open() method, so a test that lands on
the login page signs in first and then goes back to the page it wanted.
"""

from __future__ import annotations

import json

from .codegen import GenFile, java_dir, java_pkg


def _cfg(login: dict | None) -> dict:
    login = login or {}
    keys = ("login_path", "user", "password", "submit", "otp_path", "otp", "otp_submit")
    return {k: str(login.get(k) or "") for k in keys}


def _js_obj(c: dict) -> str:
    return "{\n" + "".join(f"  {k}: {json.dumps(v)},\n" for k, v in c.items()) + "}"


def _java_str(v: str) -> str:
    return json.dumps(v)


PW_TS = """import { Page } from '@playwright/test';
import { credentials } from './credentials';
import { otpProvider } from './otp';

/** Selectors recorded by AutoQA Studio exploration. Values come from environment variables only. */
export const LOGIN = __CFG__;

/** Signs in when the page shows the recorded login form. Returns true when it signed in. */
export async function loginIfNeeded(page: Page): Promise<boolean> {
  if (!LOGIN.user || !LOGIN.password) return false;
  // Some apps redirect to the login form a moment after the page loads. Give them that moment.
  await page.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => {});
  const shown = await page.locator(LOGIN.password).first().waitFor({ state: 'visible', timeout: 2500 }).then(() => true, () => false);
  if (!shown) return false;
  await page.locator(LOGIN.user).fill(credentials.username());
  await page.locator(LOGIN.password).fill(credentials.password());
  await page.locator(LOGIN.submit).click();
  // Wait until the login form goes away (some sites redirect after a short delay).
  await page.locator(LOGIN.password).first().waitFor({ state: 'hidden', timeout: 20000 }).catch(() => {});
  await page.waitForLoadState('networkidle');
  if (LOGIN.otp && (await page.locator(LOGIN.otp).count()) > 0) {
    const code = await otpProvider().getOtp(new URL(page.url()).hostname);
    await page.locator(LOGIN.otp).fill(code);
    await page.locator(LOGIN.otp_submit).click();
    await page.waitForLoadState('networkidle');
  }
  return true;
}
"""

PW_JS = """const { credentials } = require('./credentials');
const { otpProvider } = require('./otp');

/** Selectors recorded by AutoQA Studio exploration. Values come from environment variables only. */
const LOGIN = __CFG__;

/** Signs in when the page shows the recorded login form. Returns true when it signed in. */
async function loginIfNeeded(page) {
  if (!LOGIN.user || !LOGIN.password) return false;
  // Some apps redirect to the login form a moment after the page loads. Give them that moment.
  await page.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => {});
  const shown = await page.locator(LOGIN.password).first().waitFor({ state: 'visible', timeout: 2500 }).then(() => true, () => false);
  if (!shown) return false;
  await page.locator(LOGIN.user).fill(credentials.username());
  await page.locator(LOGIN.password).fill(credentials.password());
  await page.locator(LOGIN.submit).click();
  // Wait until the login form goes away (some sites redirect after a short delay).
  await page.locator(LOGIN.password).first().waitFor({ state: 'hidden', timeout: 20000 }).catch(() => {});
  await page.waitForLoadState('networkidle');
  if (LOGIN.otp && (await page.locator(LOGIN.otp).count()) > 0) {
    const code = await otpProvider().getOtp(new URL(page.url()).hostname);
    await page.locator(LOGIN.otp).fill(code);
    await page.locator(LOGIN.otp_submit).click();
    await page.waitForLoadState('networkidle');
  }
  return true;
}

module.exports = { LOGIN, loginIfNeeded };
"""

SEL_TS = """import { By, WebDriver } from 'selenium-webdriver';
import { credentials } from './credentials';
import { otpProvider } from './otp';

/** Selectors recorded by AutoQA Studio exploration. Values come from environment variables only. */
export const LOGIN = __CFG__;

/** Signs in when the page shows the recorded login form. Returns true when it signed in. */
export async function loginIfNeeded(driver: WebDriver): Promise<boolean> {
  if (!LOGIN.user || !LOGIN.password) return false;
  // Some apps redirect to the login form a moment after the page loads. Give them that moment.
  await driver.wait(async () => (await driver.findElements(By.css(LOGIN.password))).length > 0, 3000).catch(() => {});
  if ((await driver.findElements(By.css(LOGIN.password))).length === 0) return false;
  // Fill the form only after the page scripts have loaded. Otherwise the browser can send the form by itself,
  // with the values in the address bar, and the sign-in fails.
  await driver.wait(async () => (await driver.executeScript('return document.readyState')) === 'complete', 15000).catch(() => {});
  await driver.findElement(By.css(LOGIN.user)).sendKeys(credentials.username());
  await driver.findElement(By.css(LOGIN.password)).sendKeys(credentials.password());
  await driver.findElement(By.css(LOGIN.submit)).click();
  // Wait until the login form goes away (some sites redirect after a short delay).
  await driver.wait(async () => (await driver.findElements(By.css(LOGIN.password))).length === 0, 20000).catch(() => {});
  if (LOGIN.otp && (await driver.findElements(By.css(LOGIN.otp))).length > 0) {
    const code = await otpProvider().getOtp(new URL(await driver.getCurrentUrl()).hostname);
    await driver.findElement(By.css(LOGIN.otp)).sendKeys(code);
    await driver.findElement(By.css(LOGIN.otp_submit)).click();
    await driver.sleep(500);
  }
  return true;
}
"""

SEL_JS = """const { By } = require('selenium-webdriver');
const { credentials } = require('./credentials');
const { otpProvider } = require('./otp');

/** Selectors recorded by AutoQA Studio exploration. Values come from environment variables only. */
const LOGIN = __CFG__;

/** Signs in when the page shows the recorded login form. Returns true when it signed in. */
async function loginIfNeeded(driver) {
  if (!LOGIN.user || !LOGIN.password) return false;
  // Some apps redirect to the login form a moment after the page loads. Give them that moment.
  await driver.wait(async () => (await driver.findElements(By.css(LOGIN.password))).length > 0, 3000).catch(() => {});
  if ((await driver.findElements(By.css(LOGIN.password))).length === 0) return false;
  // Fill the form only after the page scripts have loaded. Otherwise the browser can send the form by itself,
  // with the values in the address bar, and the sign-in fails.
  await driver.wait(async () => (await driver.executeScript('return document.readyState')) === 'complete', 15000).catch(() => {});
  await driver.findElement(By.css(LOGIN.user)).sendKeys(credentials.username());
  await driver.findElement(By.css(LOGIN.password)).sendKeys(credentials.password());
  await driver.findElement(By.css(LOGIN.submit)).click();
  // Wait until the login form goes away (some sites redirect after a short delay).
  await driver.wait(async () => (await driver.findElements(By.css(LOGIN.password))).length === 0, 20000).catch(() => {});
  if (LOGIN.otp && (await driver.findElements(By.css(LOGIN.otp))).length > 0) {
    const code = await otpProvider().getOtp(new URL(await driver.getCurrentUrl()).hostname);
    await driver.findElement(By.css(LOGIN.otp)).sendKeys(code);
    await driver.findElement(By.css(LOGIN.otp_submit)).click();
    await driver.sleep(500);
  }
  return true;
}

module.exports = { LOGIN, loginIfNeeded };
"""

CY = """// Sign-in command. Selectors were recorded by AutoQA Studio exploration.
// Credentials come from environment variables (SP_USERNAME, SP_PASSWORD) through cypress.config.
const LOGIN = __CFG__;

Cypress.Commands.add('loginIfNeeded', () => {
  if (!LOGIN.user || !LOGIN.password) return;
  // Some apps redirect to the login form a moment after the page loads. Give them that moment.
  cy.wait(2000);
  cy.get('body').then(($body) => {
    if ($body.find(LOGIN.password).length === 0) return;
    cy.get(LOGIN.user).type(Cypress.env('SP_USERNAME'), { log: false });
    cy.get(LOGIN.password).type(Cypress.env('SP_PASSWORD'), { log: false });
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

CY_DTS = """declare global {
  namespace Cypress {
    interface Chainable {
      loginIfNeeded(): Chainable<void>;
    }
  }
}

export {};
"""

PY_PW = '''"""Sign-in helper. Selectors were recorded by AutoQA Studio exploration. Values come from environment variables only."""

from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import Page

from support.otp import env, otp_provider

LOGIN = __CFG__


def login_if_needed(page: Page) -> bool:
    """Sign in when the page shows the recorded login form. Returns True when it signed in."""
    if not LOGIN["user"] or not LOGIN["password"]:
        return False
    # Some apps redirect to the login form a moment after the page loads. Give them that moment.
    try:
        page.wait_for_load_state("networkidle", timeout=10000)
    except Exception:  # noqa: BLE001 - busy pages never go idle
        pass
    try:
        page.locator(LOGIN["password"]).first.wait_for(state="visible", timeout=2500)
    except Exception:  # noqa: BLE001 - no login form, nothing to do
        return False
    page.locator(LOGIN["user"]).fill(env("SP_USERNAME"))
    page.locator(LOGIN["password"]).fill(env("SP_PASSWORD"))
    page.locator(LOGIN["submit"]).click()
    # Wait until the login form goes away (some sites redirect after a short delay).
    try:
        page.locator(LOGIN["password"]).first.wait_for(state="hidden", timeout=20000)
    except Exception:  # noqa: BLE001 - the next step reports a failed sign-in
        pass
    page.wait_for_load_state("networkidle")
    if LOGIN["otp"] and page.locator(LOGIN["otp"]).count() > 0:
        code = otp_provider().get_otp(urlparse(page.url).hostname or "")
        page.locator(LOGIN["otp"]).fill(code)
        page.locator(LOGIN["otp_submit"]).click()
        page.wait_for_load_state("networkidle")
    return True
'''

PY_SEL = '''"""Sign-in helper. Selectors were recorded by AutoQA Studio exploration. Values come from environment variables only."""

from __future__ import annotations

import time
from urllib.parse import urlparse

from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from support.otp import env, otp_provider

LOGIN = __CFG__


def login_if_needed(driver: WebDriver) -> bool:
    """Sign in when the page shows the recorded login form. Returns True when it signed in."""
    if not LOGIN["user"] or not LOGIN["password"]:
        return False
    # Some apps redirect to the login form a moment after the page loads. Give them that moment.
    wait_until = time.time() + 3
    while time.time() < wait_until and not driver.find_elements(By.CSS_SELECTOR, LOGIN["password"]):
        time.sleep(0.25)
    if not driver.find_elements(By.CSS_SELECTOR, LOGIN["password"]):
        return False
    # Fill the form only after the page scripts have loaded. Otherwise the browser can send the form by itself,
    # with the values in the address bar, and the sign-in fails.
    loaded_by = time.time() + 15
    while time.time() < loaded_by and driver.execute_script("return document.readyState") != "complete":
        time.sleep(0.2)
    driver.find_element(By.CSS_SELECTOR, LOGIN["user"]).send_keys(env("SP_USERNAME"))
    driver.find_element(By.CSS_SELECTOR, LOGIN["password"]).send_keys(env("SP_PASSWORD"))
    driver.find_element(By.CSS_SELECTOR, LOGIN["submit"]).click()
    # Wait until the login form goes away (some sites redirect after a short delay).
    deadline = time.time() + 20
    while time.time() < deadline and driver.find_elements(By.CSS_SELECTOR, LOGIN["password"]):
        time.sleep(0.3)
    if LOGIN["otp"] and driver.find_elements(By.CSS_SELECTOR, LOGIN["otp"]):
        code = otp_provider().get_otp(urlparse(driver.current_url).hostname or "")
        driver.find_element(By.CSS_SELECTOR, LOGIN["otp"]).send_keys(code)
        driver.find_element(By.CSS_SELECTOR, LOGIN["otp_submit"]).click()
        time.sleep(0.5)
    return True
'''

JAVA_PW = """package __PKG__.support;

import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.WaitForSelectorState;
import java.net.URI;

/** Sign-in helper. Selectors were recorded by AutoQA Studio exploration. Values come from environment variables only. */
public final class Login {
    public static final String USER = __USER__;
    public static final String PASSWORD = __PASSWORD__;
    public static final String SUBMIT = __SUBMIT__;
    public static final String OTP = __OTP__;
    public static final String OTP_SUBMIT = __OTP_SUBMIT__;

    private Login() {}

    /** Signs in when the page shows the recorded login form. Returns true when it signed in. */
    public static boolean ifNeeded(Page page) {
        if (USER.isEmpty() || PASSWORD.isEmpty()) return false;
        // Some apps redirect to the login form a moment after the page loads. Give them that moment.
        try {
            page.locator(PASSWORD).first().waitFor(new Locator.WaitForOptions().setState(WaitForSelectorState.VISIBLE).setTimeout(3000));
        } catch (RuntimeException e) {
            return false;
        }
        page.locator(USER).fill(Credentials.username());
        page.locator(PASSWORD).fill(Credentials.password());
        page.locator(SUBMIT).click();
        // Wait until the login form goes away (some sites redirect after a short delay).
        try {
            page.locator(PASSWORD).first().waitFor(new Locator.WaitForOptions().setState(WaitForSelectorState.HIDDEN).setTimeout(20000));
        } catch (RuntimeException e) {
            // The next step reports a failed sign-in.
        }
        page.waitForLoadState();
        if (!OTP.isEmpty() && page.locator(OTP).count() > 0) {
            String code = OtpProvider.fromEnv().getOtp(URI.create(page.url()).getHost());
            page.locator(OTP).fill(code);
            page.locator(OTP_SUBMIT).click();
            page.waitForLoadState();
        }
        return true;
    }
}
"""

JAVA_SEL = """package __PKG__.support;

import java.net.URI;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/** Sign-in helper. Selectors were recorded by AutoQA Studio exploration. Values come from environment variables only. */
public final class Login {
    public static final String USER = __USER__;
    public static final String PASSWORD = __PASSWORD__;
    public static final String SUBMIT = __SUBMIT__;
    public static final String OTP = __OTP__;
    public static final String OTP_SUBMIT = __OTP_SUBMIT__;

    private Login() {}

    /** Signs in when the page shows the recorded login form. Returns true when it signed in. */
    public static boolean ifNeeded(WebDriver driver) {
        if (USER.isEmpty() || PASSWORD.isEmpty()) return false;
        // Some apps redirect to the login form a moment after the page loads. Give them that moment.
        long appear = System.currentTimeMillis() + 3000;
        while (System.currentTimeMillis() < appear && driver.findElements(By.cssSelector(PASSWORD)).isEmpty()) {
            try { Thread.sleep(250); } catch (InterruptedException e) { Thread.currentThread().interrupt(); break; }
        }
        if (driver.findElements(By.cssSelector(PASSWORD)).isEmpty()) return false;
        // Fill the form only after the page scripts have loaded. Otherwise the browser can send the form by itself,
        // with the values in the address bar, and the sign-in fails.
        long loaded = System.currentTimeMillis() + 15000;
        while (System.currentTimeMillis() < loaded
                && !"complete".equals(((org.openqa.selenium.JavascriptExecutor) driver).executeScript("return document.readyState"))) {
            try { Thread.sleep(200); } catch (InterruptedException e) { Thread.currentThread().interrupt(); break; }
        }
        driver.findElement(By.cssSelector(USER)).sendKeys(Credentials.username());
        driver.findElement(By.cssSelector(PASSWORD)).sendKeys(Credentials.password());
        driver.findElement(By.cssSelector(SUBMIT)).click();
        // Wait until the login form goes away (some sites redirect after a short delay).
        long deadline = System.currentTimeMillis() + 20000;
        while (System.currentTimeMillis() < deadline && !driver.findElements(By.cssSelector(PASSWORD)).isEmpty()) {
            pause();
        }
        if (!OTP.isEmpty() && !driver.findElements(By.cssSelector(OTP)).isEmpty()) {
            String code = OtpProvider.fromEnv().getOtp(URI.create(driver.getCurrentUrl()).getHost());
            driver.findElement(By.cssSelector(OTP)).sendKeys(code);
            driver.findElement(By.cssSelector(OTP_SUBMIT)).click();
            pause();
        }
        return true;
    }

    private static void pause() {
        try {
            Thread.sleep(500);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
"""


def auth_files(profile: dict) -> list[GenFile]:
    """The login helper file for a new scaffold."""
    c = _cfg(profile.get("login"))
    tool, lang = profile.get("tool"), profile.get("language")
    if profile.get("app_type") == "api" or not tool or tool == "api":
        return []
    if lang in ("typescript", "javascript"):
        ts = lang == "typescript"
        x = "ts" if ts else "js"
        if tool == "cypress":
            files = [GenFile(f"cypress/support/login.{x}", CY.replace("__CFG__", _js_obj(c)), "support")]
            if ts:
                files.append(GenFile("cypress/support/index.d.ts", CY_DTS, "support"))
            return files
        tpl = (PW_TS if ts else PW_JS) if tool == "playwright" else (SEL_TS if ts else SEL_JS)
        return [GenFile(f"src/support/auth.{x}", tpl.replace("__CFG__", _js_obj(c)), "support")]
    if lang == "python":
        tpl = PY_PW if tool == "playwright" else PY_SEL
        return [GenFile("support/auth.py", tpl.replace("__CFG__", json.dumps(c, indent=4)), "support")]
    if lang == "java":
        tpl = JAVA_PW if tool == "playwright" else JAVA_SEL
        code = tpl.replace("__PKG__", java_pkg(profile))
        for k in ("user", "password", "submit", "otp", "otp_submit"):
            code = code.replace(f"__{k.upper()}__", _java_str(c[k]))
        return [GenFile(f"{java_dir(profile, 'support')}/Login.java", code, "support")]
    return []
