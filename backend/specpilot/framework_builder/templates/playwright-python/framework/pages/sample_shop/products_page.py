"""Sample only. The product list shown after sign in.

The page owns its locators and actions. It does not check results: the test does that.
"""

from __future__ import annotations

from playwright.sync_api import Locator, Page

from framework.components.sample_shop.shop_header import ShopHeader
from framework.pages.base_page import BasePage
from framework.pages.sample_shop.shop_url import shop_url


class ProductsPage(BasePage):
    path = shop_url("products.html")

    def __init__(self, page: Page):
        super().__init__(page)
        self.header = ShopHeader(page)
        self.product_grid = page.get_by_test_id("product-grid")
        self.result_count = page.get_by_test_id("result-count")

    def product_name(self, product_id: str) -> Locator:
        return self.page.get_by_test_id(f"product-name-{product_id}")

    def add_to_cart(self, product_id: str) -> None:
        self.ui.click(self.page.get_by_test_id(f"add-to-cart-{product_id}"))
