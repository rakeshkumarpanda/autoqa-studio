"""Example page object for a sign-in screen. Change the path and locators to match your application.

Locators prefer data-testid, id and name, then CSS. XPath only when nothing else works.
"""

from __future__ import annotations

import os

from selenium.webdriver.common.by import By

from framework.pages.base_page import BasePage


class LoginPage(BasePage):
    #: Where the sign-in form is, relative to BASE_URL. Set LOGIN_PATH when it is not the start page.
    path = os.getenv("LOGIN_PATH", "")

    username_input = (By.CSS_SELECTOR, '[data-testid="username"], #username, input[name="username"], input[type="email"]')
    password_input = (By.CSS_SELECTOR, '[data-testid="password"], #password, input[type="password"]')
    login_button = (By.CSS_SELECTOR, '[data-testid="login-button"], button[type="submit"], input[type="submit"]')
    error_message = (By.CSS_SELECTOR, '[role="alert"]:not(.hidden), .error, .alert-error')

    def login(self, username: str, password: str) -> None:
        self.ui.type(self.username_input, username)
        self.ui.type(self.password_input, password)
        self.ui.click(self.login_button)
