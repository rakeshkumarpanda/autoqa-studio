"""Fixtures give each test what it needs, fresh for every test.

Add a fixture here for each new page object, then ask for it by name in the test:
    def test_something(login_page): ...
"""

from __future__ import annotations

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from framework.actions.ui_actions import UiActions
from framework.browser.browser_factory import create_driver
from framework.components.header_component import HeaderComponent
from framework.config import Config, config
from framework.pages.login_page import LoginPage
from framework.reporting.pytest_plugin import attach


@pytest.fixture(scope="session")
def settings() -> Config:
    return config


@pytest.fixture()
def driver(request: pytest.FixtureRequest) -> WebDriver:
    driver = create_driver()
    yield driver
    try:
        if getattr(request.node, "_failed", False):
            # Keeps a screenshot and the page address of the failed attempt for the report.
            attach(request.node, "screenshot.png", driver.get_screenshot_as_png())
            attach(request.node, "page-url.txt", driver.current_url.encode(), "text/plain")
    except Exception:  # noqa: BLE001 - a missing screenshot must never fail the test
        pass
    finally:
        driver.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed:
        item._failed = True
    elif report.when == "setup":
        item._failed = False


@pytest.fixture()
def ui(driver: WebDriver) -> UiActions:
    return UiActions(driver)


@pytest.fixture()
def login_page(driver: WebDriver) -> LoginPage:
    return LoginPage(driver)


@pytest.fixture()
def header(driver: WebDriver) -> HeaderComponent:
    return HeaderComponent(driver)
