"""Sample only. The product list shown after sign in.

The page owns its locators and actions. It does not check results: the test does that.
"""

from __future__ import annotations

from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

from framework.components.sample_shop.shop_header import ShopHeader
from framework.pages.base_page import BasePage
from framework.pages.sample_shop.shop_url import shop_url


class ProductsPage(BasePage):
    path = shop_url("products.html")

    PRODUCT_GRID = (By.CSS_SELECTOR, '[data-testid="product-grid"]')
    RESULT_COUNT = (By.CSS_SELECTOR, '[data-testid="result-count"]')

    def __init__(self, driver: WebDriver):
        super().__init__(driver)
        self.header = ShopHeader(driver)

    @staticmethod
    def product_name(product_id: str) -> tuple[str, str]:
        return (By.CSS_SELECTOR, f'[data-testid="product-name-{product_id}"]')

    def wait_until_loaded(self) -> None:
        self.ui.wait_for_visible(self.PRODUCT_GRID)

    def add_to_cart(self, product_id: str) -> None:
        self.ui.click((By.CSS_SELECTOR, f'[data-testid="add-to-cart-{product_id}"]'))
