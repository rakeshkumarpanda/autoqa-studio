"""Example page object for a sign-in screen. Change the path and locators to match your application.

Locators prefer what the user sees (label, role, text), then data-testid, then CSS.
"""

from __future__ import annotations

import os
import re

from playwright.sync_api import Page

from framework.pages.base_page import BasePage


class LoginPage(BasePage):
    #: Where the sign-in form is, relative to BASE_URL. Set LOGIN_PATH when it is not the start page.
    path = os.getenv("LOGIN_PATH", "")

    def __init__(self, page: Page):
        super().__init__(page)
        self.username_input = page.get_by_label(re.compile(r"user ?name|email", re.I)).first
        self.password_input = page.get_by_label(re.compile(r"password", re.I)).first
        self.login_button = page.get_by_role("button", name=re.compile(r"log ?in|sign ?in", re.I)).first
        self.error_message = page.get_by_role("alert").first

    def login(self, username: str, password: str) -> None:
        self.ui.fill(self.username_input, username)
        self.ui.fill(self.password_input, password)
        self.ui.click(self.login_button)
