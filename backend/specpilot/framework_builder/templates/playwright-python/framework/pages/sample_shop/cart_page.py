"""Sample only. The cart page with one row per product.

Methods that read values return plain data (numbers, text) so tests can compare them.
"""

from __future__ import annotations

from playwright.sync_api import Locator, Page

from framework.pages.base_page import BasePage
from framework.pages.sample_shop.shop_url import shop_url
from framework.utils.string_utils import parse_amount


class CartPage(BasePage):
    path = shop_url("cart.html")

    def __init__(self, page: Page):
        super().__init__(page)
        self.empty_cart_message = page.get_by_test_id("empty-cart")

    def item_name(self, product_id: str) -> Locator:
        return self.page.get_by_test_id(f"cart-item-name-{product_id}")

    def quantity(self, product_id: str) -> Locator:
        return self.page.get_by_test_id(f"qty-value-{product_id}")

    def unit_price(self, product_id: str) -> float:
        return parse_amount(self.ui.text(self.page.get_by_test_id(f"cart-item-price-{product_id}")))

    def line_total(self, product_id: str) -> float:
        return parse_amount(self.ui.text(self.page.get_by_test_id(f"line-total-{product_id}")))

    def increase_quantity(self, product_id: str) -> None:
        self.ui.click(self.page.get_by_test_id(f"qty-increase-{product_id}"))

    def remove(self, product_id: str) -> None:
        self.ui.click(self.page.get_by_test_id(f"remove-{product_id}"))
