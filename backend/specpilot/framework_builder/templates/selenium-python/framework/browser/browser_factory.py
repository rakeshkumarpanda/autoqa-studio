"""Creates a browser for one test.

BROWSER: chrome, edge, firefox or safari. HEADLESS: true or false.
GRID_URL: a Selenium Grid or cloud address, for example http://localhost:4444.
Selenium Manager downloads the right driver. Set DRIVER_PATH or BROWSER_EXECUTABLE_PATH
only on machines that block downloads.
"""

from __future__ import annotations

import os
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.remote.webdriver import WebDriver

from framework.config import config

SUPPORTED_BROWSERS = ["chrome", "edge", "firefox", "safari"]
DOWNLOADS = str(Path("downloads").resolve())
WIDTH, HEIGHT = 1440, 900


def _chromium_options(options):
    if config.headless:
        options.add_argument("--headless=new")
    for arg in (f"--window-size={WIDTH},{HEIGHT}", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", "--disable-search-engine-choice-screen"):
        options.add_argument(arg)
    # The password manager is off: after a sign-in its save or breach bubble can take the mouse, so clicks do nothing.
    options.add_experimental_option("prefs", {
        "download.default_directory": DOWNLOADS,
        "download.prompt_for_download": False,
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False,
        "profile.password_manager_leak_detection": False,
    })
    if os.getenv("BROWSER_EXECUTABLE_PATH"):
        options.binary_location = os.environ["BROWSER_EXECUTABLE_PATH"]
    return options


def _options(browser: str):
    if browser == "chrome":
        return _chromium_options(webdriver.ChromeOptions())
    if browser == "edge":
        return _chromium_options(webdriver.EdgeOptions())
    if browser == "firefox":
        options = webdriver.FirefoxOptions()
        if config.headless:
            options.add_argument("-headless")
        options.set_preference("browser.download.dir", DOWNLOADS)
        options.set_preference("browser.download.folderList", 2)
        return options
    return webdriver.SafariOptions()


def create_driver(name: str | None = None) -> WebDriver:
    browser = (name or config.browser).lower()
    browser = "chrome" if browser == "chromium" else browser
    if browser not in SUPPORTED_BROWSERS:
        raise ValueError(f'Unknown browser "{browser}". Use one of: {", ".join(SUPPORTED_BROWSERS)}')
    options = _options(browser)
    if config.grid_url:
        driver = webdriver.Remote(command_executor=config.grid_url, options=options)
    elif browser == "chrome":
        service = webdriver.ChromeService(executable_path=os.getenv("DRIVER_PATH")) if os.getenv("DRIVER_PATH") else None
        driver = webdriver.Chrome(options=options, service=service)
    elif browser == "edge":
        driver = webdriver.Edge(options=options)
    elif browser == "firefox":
        driver = webdriver.Firefox(options=options)
    else:
        driver = webdriver.Safari(options=options)
    # Explicit waits only. An implicit wait mixed with explicit waits causes random slow failures.
    driver.implicitly_wait(0)
    driver.set_page_load_timeout(config.timeout_seconds * 2)
    if browser in ("firefox", "safari"):
        driver.set_window_size(WIDTH, HEIGHT)
    return driver
