"""Fixtures give each test what it needs, fresh for every test.

Add a fixture here for each new page object, then ask for it by name in the test:
    def test_something(login_page): ...
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from framework.browser.browser_factory import context_options, launch_browser
from framework.components.header_component import HeaderComponent
from framework.config import Config, config
from framework.pages.login_page import LoginPage
from framework.reporting.pytest_plugin import attach


@pytest.fixture(scope="session")
def settings() -> Config:
    return config


@pytest.fixture(scope="session")
def playwright() -> Playwright:
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="session")
def browser(playwright: Playwright) -> Browser:
    browser = launch_browser(playwright)
    yield browser
    browser.close()


@pytest.fixture()
def context(browser: Browser) -> BrowserContext:
    context = browser.new_context(**context_options())
    context.set_default_timeout(config.timeout_ms)
    context.tracing.start(screenshots=True, snapshots=True)
    yield context
    context.close()


@pytest.fixture()
def page(context: BrowserContext, request: pytest.FixtureRequest) -> Page:
    page = context.new_page()
    yield page
    failed = getattr(request.node, "_failed", False)
    if failed:
        # Keeps a screenshot and a trace of the failed attempt for the report.
        try:
            attach(request.node, "screenshot.png", page.screenshot(full_page=True))
            trace = Path(tempfile.mkdtemp()) / "trace.zip"
            context.tracing.stop(path=str(trace))
            attach(request.node, "trace.zip", trace.read_bytes(), "application/zip")
        except Exception:  # noqa: BLE001 - a missing screenshot must never fail the test
            pass
    else:
        context.tracing.stop()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed:
        item._failed = True
    elif report.when == "setup":
        item._failed = False


@pytest.fixture()
def login_page(page: Page) -> LoginPage:
    return LoginPage(page)


@pytest.fixture()
def header(page: Page) -> HeaderComponent:
    return HeaderComponent(page)
