"""Sample only. The shop's top bar, which is on every page after sign in.

A component holds the locators for one part of the screen, so pages share it
instead of repeating the same locators.
"""

from __future__ import annotations

from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from framework.actions.ui_actions import UiActions


class ShopHeader:
    SEARCH_BOX = (By.CSS_SELECTOR, '[data-testid="header-search"]')
    SEARCH_BUTTON = (By.CSS_SELECTOR, '[data-testid="header-search-button"]')
    CART_LINK = (By.CSS_SELECTOR, '[data-testid="cart-link"]')
    CART_COUNT = (By.CSS_SELECTOR, '[data-testid="cart-count"]')
    USER_NAME = (By.CSS_SELECTOR, '[data-testid="user-name"]')

    def __init__(self, driver: WebDriver):
        self.ui = UiActions(driver)

    def search(self, term: str) -> None:
        self.ui.type(self.SEARCH_BOX, term)
        self.ui.click(self.SEARCH_BUTTON)

    def open_cart(self) -> None:
        self.ui.click(self.CART_LINK)

    def wait_for_cart_count(self, expected: str) -> str:
        """Waits for the cart badge to show the expected number and returns it."""
        return self.ui.wait_for_text(self.CART_COUNT, expected)
