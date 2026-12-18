"""Sample only. Sign-in page of the practice shop.

Flow: the fixture calls sign_in(), which uses UiActions (framework/actions) for each step.
UiActions waits for every element before it acts, so tests never need fixed waits.
"""

from __future__ import annotations

from selenium.webdriver.common.by import By

from framework.pages.base_page import BasePage
from framework.pages.sample_shop.shop_url import shop_url


class ShopLoginPage(BasePage):
    path = shop_url()

    USERNAME_INPUT = (By.CSS_SELECTOR, '[data-testid="username"]')
    PASSWORD_INPUT = (By.CSS_SELECTOR, '[data-testid="password"]')
    LOGIN_BUTTON = (By.CSS_SELECTOR, '[data-testid="login-button"]')

    def sign_in(self, username: str, password: str) -> None:
        self.open()
        self.ui.type(self.USERNAME_INPUT, username)
        self.ui.type(self.PASSWORD_INPUT, password)
        self.ui.click(self.LOGIN_BUTTON)
