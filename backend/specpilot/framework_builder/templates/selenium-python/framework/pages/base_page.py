"""Shared base for page objects. Keep it small: navigation and the action helper only.

Page objects hold locators and user actions. Assertions stay in the tests.
"""

from __future__ import annotations

from selenium.webdriver.remote.webdriver import WebDriver

from framework.actions.ui_actions import UiActions


class BasePage:
    #: Path of this page relative to BASE_URL, for example "login".
    path = ""

    def __init__(self, driver: WebDriver):
        self.driver = driver
        self.ui = UiActions(driver)

    def open(self) -> None:
        self.ui.open(self.path)

    def title(self) -> str:
        return self.ui.title()
