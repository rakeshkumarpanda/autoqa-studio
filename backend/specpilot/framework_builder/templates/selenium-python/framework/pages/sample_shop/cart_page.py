"""Sample only. The cart page with one row per product.

Methods that read values return plain data (numbers, text) so tests can compare them.
"""

from __future__ import annotations

from selenium.webdriver.common.by import By

from framework.pages.base_page import BasePage
from framework.pages.sample_shop.shop_url import shop_url
from framework.utils.string_utils import parse_amount


def _testid(value: str) -> tuple[str, str]:
    return (By.CSS_SELECTOR, f'[data-testid="{value}"]')


class CartPage(BasePage):
    path = shop_url("cart.html")

    EMPTY_CART_MESSAGE = _testid("empty-cart")

    @staticmethod
    def item_name(product_id: str) -> tuple[str, str]:
        return _testid(f"cart-item-name-{product_id}")

    @staticmethod
    def quantity(product_id: str) -> tuple[str, str]:
        return _testid(f"qty-value-{product_id}")

    def unit_price(self, product_id: str) -> float:
        return parse_amount(self.ui.text(_testid(f"cart-item-price-{product_id}")))

    def line_total(self, product_id: str) -> float:
        return parse_amount(self.ui.text(_testid(f"line-total-{product_id}")))

    def increase_quantity(self, product_id: str) -> None:
        self.ui.click(_testid(f"qty-increase-{product_id}"))

    def remove(self, product_id: str) -> None:
        self.ui.click(_testid(f"remove-{product_id}"))
