"""Sample only. Sign-in page of the practice shop.

Flow: the test (through a fixture) calls sign_in(), which uses UiActions (framework/actions)
for each step, so every click and fill shows as a named step in the report.
"""

from __future__ import annotations

from playwright.sync_api import Page

from framework.pages.base_page import BasePage
from framework.pages.sample_shop.shop_url import shop_url


class ShopLoginPage(BasePage):
    path = shop_url()

    def __init__(self, page: Page):
        super().__init__(page)
        self.username_input = page.get_by_test_id("username")
        self.password_input = page.get_by_test_id("password")
        self.login_button = page.get_by_test_id("login-button")

    def sign_in(self, username: str, password: str) -> None:
        self.open()
        self.ui.fill(self.username_input, username)
        self.ui.fill(self.password_input, password)
        self.ui.click(self.login_button)
