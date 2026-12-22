"""Helper for projects: wait for background requests after a click.

Some clicks save something in the background (for example Add to cart). A test that moves to
the next page at once can lose that request, and a check such as "no error is shown" can pass
before the app has answered. The helper counts open requests and waits until none is open and
no new one has started for half a second.
"""

from __future__ import annotations

import json

from ..generators.codegen import GenFile, java_pkg, network_path

TRACK_JS = ("if (window.__aqPending === undefined) { window.__aqPending = 0; const f = window.fetch;"
            " if (f) { window.fetch = function () { window.__aqPending++; return f.apply(this, arguments).finally(() => { window.__aqPending--; }); }; }"
            " const send = XMLHttpRequest.prototype.send; XMLHttpRequest.prototype.send = function () { window.__aqPending++;"
            " this.addEventListener('loadend', () => { window.__aqPending--; }); return send.apply(this, arguments); }; }")
COUNT_JS = "return [window.__aqPending || 0, performance.getEntriesByType('resource').length];"

_TS = """import type { WebDriver } from 'selenium-webdriver';

const TRACK = __TRACK__;
const COUNT = __COUNT__;

/**
 * Starts counting the requests the page sends. Call it before a click that saves something
 * in the background (for example Add to cart), then call waitForRequests after the click.
 */
export async function trackRequests(driver: WebDriver): Promise<void> {
  await driver.executeScript(TRACK);
}

/** Waits until no request is open and none has started for half a second (at most 15 seconds). */
export async function waitForRequests(driver: WebDriver, quietMs = 500, timeoutMs = 15000): Promise<void> {
  let last = -1;
  let since = Date.now();
  await driver
    .wait(async () => {
      const [open, seen] = (await driver.executeScript(COUNT)) as [number, number];
      if (open > 0 || seen !== last) {
        last = seen;
        since = Date.now();
        return false;
      }
      return Date.now() - since >= quietMs;
    }, timeoutMs, 'The page kept sending requests', 100)
    .catch((error) => {
      // A page that keeps polling never goes quiet. Anything else, such as an open alert, is a real failure.
      if (error.name !== 'TimeoutError') throw error;
    });
}
"""

_JS = """const TRACK = __TRACK__;
const COUNT = __COUNT__;

/**
 * Starts counting the requests the page sends. Call it before a click that saves something
 * in the background (for example Add to cart), then call waitForRequests after the click.
 */
async function trackRequests(driver) {
  await driver.executeScript(TRACK);
}

/** Waits until no request is open and none has started for half a second (at most 15 seconds). */
async function waitForRequests(driver, quietMs = 500, timeoutMs = 15000) {
  let last = -1;
  let since = Date.now();
  await driver
    .wait(async () => {
      const [open, seen] = await driver.executeScript(COUNT);
      if (open > 0 || seen !== last) {
        last = seen;
        since = Date.now();
        return false;
      }
      return Date.now() - since >= quietMs;
    }, timeoutMs, 'The page kept sending requests', 100)
    .catch((error) => {
      // A page that keeps polling never goes quiet. Anything else, such as an open alert, is a real failure.
      if (error.name !== 'TimeoutError') throw error;
    });
}

module.exports = { trackRequests, waitForRequests };
"""

_PY = '''"""Wait for background requests after a click, for example Add to cart, before leaving the page."""

from __future__ import annotations

import time

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait

TRACK = __TRACK__
COUNT = __COUNT__


def track_requests(driver: WebDriver) -> None:
    """Start counting the requests the page sends. Call it before the click."""
    driver.execute_script(TRACK)


def wait_for_requests(driver: WebDriver, quiet_seconds: float = 0.5, timeout: float = 15) -> None:
    """Wait until no request is open and none has started for half a second."""
    state = {"seen": -1, "since": time.monotonic()}

    def quiet(_driver) -> bool:
        open_requests, seen = driver.execute_script(COUNT)
        if open_requests or seen != state["seen"]:
            state.update(seen=seen, since=time.monotonic())
            return False
        return time.monotonic() - state["since"] >= quiet_seconds

    try:
        WebDriverWait(driver, timeout, poll_frequency=0.1).until(quiet)
    except TimeoutException:
        pass  # A page that keeps polling never goes quiet. Carry on.
'''

_JAVA = """package __PKG__.support;

import java.time.Duration;
import java.util.List;
import org.openqa.selenium.JavascriptExecutor;
import org.openqa.selenium.TimeoutException;
import org.openqa.selenium.WebDriver;
import org.openqa.selenium.support.ui.WebDriverWait;

/** Waits for background requests after a click, for example Add to cart, before the test leaves the page. */
public final class Network {
    private static final String TRACK = __TRACK__;
    private static final String COUNT = __COUNT__;

    private Network() {}

    /** Starts counting the requests the page sends. Call it before the click. */
    public static void trackRequests(WebDriver driver) {
        ((JavascriptExecutor) driver).executeScript(TRACK);
    }

    /** Waits until no request is open and none has started for half a second (at most 15 seconds). */
    public static void waitForRequests(WebDriver driver) {
        long[] state = {-1, System.currentTimeMillis()};
        try {
            new WebDriverWait(driver, Duration.ofSeconds(15), Duration.ofMillis(100)).until(d -> {
                List<?> counts = (List<?>) ((JavascriptExecutor) d).executeScript(COUNT);
                long open = ((Number) counts.get(0)).longValue();
                long seen = ((Number) counts.get(1)).longValue();
                if (open > 0 || seen != state[0]) {
                    state[0] = seen;
                    state[1] = System.currentTimeMillis();
                    return false;
                }
                return System.currentTimeMillis() - state[1] >= 500;
            });
        } catch (TimeoutException e) {
            // A page that keeps polling never goes quiet. Carry on.
        }
    }
}
"""


_PW_TS = """import type { Page } from '@playwright/test';

/**
 * Runs an action and waits until the requests it started are answered and the page is quiet
 * for half a second (at most 15 seconds). Use it before a check that something is NOT shown.
 */
export async function settle(page: Page, action: () => Promise<unknown>, quietMs = 500, timeoutMs = 15000): Promise<void> {
  let open = 0;
  let last = Date.now();
  const started = () => {
    open += 1;
    last = Date.now();
  };
  const ended = () => {
    open = Math.max(0, open - 1);
    last = Date.now();
  };
  page.on('request', started);
  page.on('requestfinished', ended);
  page.on('requestfailed', ended);
  try {
    await action();
    last = Date.now();
    const deadline = last + timeoutMs;
    while (Date.now() < deadline && (open > 0 || Date.now() - last < quietMs)) await page.waitForTimeout(100);
  } finally {
    page.off('request', started);
    page.off('requestfinished', ended);
    page.off('requestfailed', ended);
  }
}
"""

_PW_PY = '''"""Run an action and wait for the requests it starts. Use it before a check that something is NOT shown."""

from __future__ import annotations

import time
from collections.abc import Callable

from playwright.sync_api import Page


def settle(page: Page, action: Callable[[], object], quiet_seconds: float = 0.5, timeout: float = 15) -> None:
    """Wait until every request is answered and the page is quiet for half a second (at most 15 seconds)."""
    state = {"open": 0, "last": time.monotonic()}

    def started(_request) -> None:
        state.update(open=state["open"] + 1, last=time.monotonic())

    def ended(_request) -> None:
        state.update(open=max(0, state["open"] - 1), last=time.monotonic())

    page.on("request", started)
    page.on("requestfinished", ended)
    page.on("requestfailed", ended)
    try:
        action()
        state["last"] = time.monotonic()
        deadline = state["last"] + timeout
        while time.monotonic() < deadline and (state["open"] or time.monotonic() - state["last"] < quiet_seconds):
            page.wait_for_timeout(100)
    finally:
        page.remove_listener("request", started)
        page.remove_listener("requestfinished", ended)
        page.remove_listener("requestfailed", ended)
'''

_PW_JAVA = """package __PKG__.support;

import com.microsoft.playwright.Page;
import com.microsoft.playwright.Request;
import java.util.function.Consumer;

/** Runs an action and waits for the requests it starts. Use it before a check that something is NOT shown. */
public final class Network {
    private Network() {}

    /** Waits until every request is answered and the page is quiet for half a second (at most 15 seconds). */
    public static void settle(Page page, Runnable action) {
        long[] state = {0, System.currentTimeMillis()};
        Consumer<Request> started = request -> {
            state[0]++;
            state[1] = System.currentTimeMillis();
        };
        Consumer<Request> ended = request -> {
            state[0] = Math.max(0, state[0] - 1);
            state[1] = System.currentTimeMillis();
        };
        page.onRequest(started);
        page.onRequestFinished(ended);
        page.onRequestFailed(ended);
        try {
            action.run();
            state[1] = System.currentTimeMillis();
            long deadline = state[1] + 15000;
            while (System.currentTimeMillis() < deadline && (state[0] > 0 || System.currentTimeMillis() - state[1] < 500)) {
                page.waitForTimeout(100);
            }
        } finally {
            page.offRequest(started);
            page.offRequestFinished(ended);
            page.offRequestFailed(ended);
        }
    }
}
"""

_CY_TS = """type Tracked = Cypress.AUTWindow & { __aqPending?: number };

/**
 * Runs an action and waits until the requests it started are answered and the page is quiet
 * for half a second (at most 15 seconds). Use it before a check that something is NOT shown.
 */
export function settle(action: () => void, quietMs = 500, timeoutMs = 15000): void {
  cy.window({ log: false }).then((page) => {
    const win = page as Tracked;
    if (win.__aqPending !== undefined) return;
    win.__aqPending = 0;
    const count = (change: number) => {
      win.__aqPending = (win.__aqPending || 0) + change;
    };
    const realFetch = win.fetch;
    win.fetch = function (...args: Parameters<typeof fetch>) {
      count(1);
      return realFetch.apply(win, args).finally(() => count(-1));
    };
    const send = win.XMLHttpRequest.prototype.send;
    win.XMLHttpRequest.prototype.send = function (this: XMLHttpRequest, ...args: Parameters<XMLHttpRequest['send']>) {
      count(1);
      this.addEventListener('loadend', () => count(-1));
      return send.apply(this, args);
    };
  });
  action();
  let seen = -1;
  let since = 0;
  let deadline = 0;
  cy.window({ log: false, timeout: timeoutMs + 5000 }).should((page) => {
    const now = Date.now();
    deadline = deadline || now + timeoutMs;
    const open = (page as Tracked).__aqPending || 0;
    const total = page.performance.getEntriesByType('resource').length;
    if (open > 0 || total !== seen || page.document.readyState !== 'complete') {
      seen = total;
      since = now;
    }
    // A page that keeps polling never goes quiet. Carry on after the time limit.
    if (now < deadline) expect(now - since, 'milliseconds without a request').to.be.at.least(quietMs);
  });
}
"""

_CY_JS = (_CY_TS.replace("type Tracked = Cypress.AUTWindow & { __aqPending?: number };\n\n", "")
          .replace("(action: () => void, quietMs = 500, timeoutMs = 15000): void", "(action, quietMs = 500, timeoutMs = 15000)")
          .replace("page as Tracked", "page").replace("(change: number)", "(change)")
          .replace("(...args: Parameters<typeof fetch>)", "(...args)")
          .replace("(this: XMLHttpRequest, ...args: Parameters<XMLHttpRequest['send']>)", "(...args)"))
_PW_JS = (_PW_TS.replace("import type { Page } from '@playwright/test';\n\n", "")
          .replace("export async function settle(page: Page, action: () => Promise<unknown>, quietMs = 500, timeoutMs = 15000): Promise<void>",
                   "async function settle(page, action, quietMs = 500, timeoutMs = 15000)") + "\nmodule.exports = { settle };\n")


def network_files(p: dict) -> list[GenFile]:
    """The request-wait helper for the project's tool and language, in its support folder."""
    lang, tool = p.get("language"), p.get("tool")
    if tool not in ("selenium", "playwright", "cypress"):
        return []
    if tool == "selenium":
        code = {"python": _PY, "java": _JAVA, "typescript": _TS}.get(lang, _JS)
    elif tool == "playwright":
        code = {"python": _PW_PY, "java": _PW_JAVA, "typescript": _PW_TS}.get(lang, _PW_JS)
    else:
        code = _CY_TS if lang == "typescript" else _CY_JS
    code = code.replace("__PKG__", java_pkg(p)).replace("__TRACK__", json.dumps(TRACK_JS)).replace("__COUNT__", json.dumps(COUNT_JS))
    return [GenFile(network_path(p), code)]
