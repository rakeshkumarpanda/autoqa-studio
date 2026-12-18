"""Starts the browser for the test run.

BROWSER: chromium, chrome, edge, firefox or webkit (safari). HEADLESS: true or false.
GRID_URL: a Playwright server (ws://host:3000/) to run on a remote machine.
BROWSER_EXECUTABLE_PATH: a local browser, for machines that block browser downloads.
"""

from __future__ import annotations

import os

from playwright.sync_api import Browser, Playwright

from framework.config import config

SUPPORTED_BROWSERS = ["chromium", "chrome", "edge", "firefox", "webkit", "safari"]


def launch_browser(playwright: Playwright, name: str | None = None) -> Browser:
    name = (name or config.browser).lower()
    if name not in SUPPORTED_BROWSERS:
        raise ValueError(f'Unknown browser "{name}". Use one of: {", ".join(SUPPORTED_BROWSERS)}')
    engine = playwright.firefox if name == "firefox" else playwright.webkit if name in ("webkit", "safari") else playwright.chromium
    if config.grid_url:
        return engine.connect(config.grid_url)
    options: dict = {"headless": config.headless}
    if name == "chrome":
        options["channel"] = "chrome"
    if name == "edge":
        options["channel"] = "msedge"
    if os.getenv("BROWSER_EXECUTABLE_PATH"):
        options["executable_path"] = os.environ["BROWSER_EXECUTABLE_PATH"]
    return engine.launch(**options)


def context_options() -> dict:
    """Settings for every new browser context: window size, base URL and downloads."""
    return {
        "viewport": {"width": 1440, "height": 900},
        "base_url": config.base_url or None,
        "accept_downloads": True,
    }
