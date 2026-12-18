"""Example component object for a part that appears on many pages, such as the top menu.

Pages use components, so the same locators are never written twice.
"""

from __future__ import annotations

from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from framework.actions.ui_actions import UiActions


class HeaderComponent:
    root = (By.CSS_SELECTOR, 'header, [role="banner"], nav')

    def __init__(self, driver: WebDriver):
        self.ui = UiActions(driver)

    def open_menu(self, link_text: str) -> None:
        self.ui.click((By.XPATH, f'//header//a[normalize-space()="{link_text}"] | //nav//a[normalize-space()="{link_text}"]'))
