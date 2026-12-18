"""Example component object for a part that appears on many pages, such as the top menu.

Pages use components, so the same locators are never written twice.
"""

from __future__ import annotations

from playwright.sync_api import Locator, Page


class HeaderComponent:
    def __init__(self, page: Page):
        self.page = page
        self.root = page.locator("header, [role=banner], nav").first

    def link(self, name: str) -> Locator:
        return self.root.get_by_role("link", name=name)

    def open_menu(self, name: str) -> None:
        self.link(name).click()
