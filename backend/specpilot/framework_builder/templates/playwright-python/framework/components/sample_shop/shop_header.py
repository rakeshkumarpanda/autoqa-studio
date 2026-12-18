"""Sample only. The shop's top bar, which is on every page after sign in.

A component holds the locators for one part of the screen, so pages share it
instead of repeating the same locators.
"""

from __future__ import annotations

from playwright.sync_api import Page

from framework.actions.ui_actions import UiActions


class ShopHeader:
    def __init__(self, page: Page):
        self.ui = UiActions(page)
        self.search_box = page.get_by_test_id("header-search")
        self.search_button = page.get_by_test_id("header-search-button")
        self.cart_link = page.get_by_test_id("cart-link")
        self.cart_count = page.get_by_test_id("cart-count")
        self.user_name = page.get_by_test_id("user-name")

    def search(self, term: str) -> None:
        self.ui.fill(self.search_box, term)
        self.ui.click(self.search_button)

    def open_cart(self) -> None:
        self.ui.click(self.cart_link)
