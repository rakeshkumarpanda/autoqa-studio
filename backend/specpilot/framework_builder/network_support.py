"""Selenium helper for projects: wait for background requests after a click.

Some clicks save something in the background (for example Add to cart). Selenium has no
"network idle" wait, so a test that moves to the next page at once can lose that request.
The helper counts open fetch and XHR requests in the page and waits until none is open and
no new one has started for half a second.
"""

from __future__ import annotations

import json

from ..generators.codegen import GenFile, java_pkg, main_java_dir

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
    .catch(() => undefined);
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
    .catch(() => undefined);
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


def network_files(p: dict) -> list[GenFile]:
    """The request-wait helper for Selenium projects, in the project's support folder."""
    if p["tool"] != "selenium":
        return []
    track, count = json.dumps(TRACK_JS), json.dumps(COUNT_JS)
    lang = p["language"]
    if lang == "python":
        return [GenFile("framework/support/network.py", _PY.replace("__TRACK__", track).replace("__COUNT__", count))]
    if lang == "java":
        code = _JAVA.replace("__PKG__", java_pkg(p)).replace("__TRACK__", track).replace("__COUNT__", count)
        return [GenFile(f"{main_java_dir(p, 'support')}/Network.java", code)]
    ts = lang == "typescript"
    code = (_TS if ts else _JS).replace("__TRACK__", track).replace("__COUNT__", count)
    return [GenFile(f"src/support/network.{'ts' if ts else 'js'}", code)]
