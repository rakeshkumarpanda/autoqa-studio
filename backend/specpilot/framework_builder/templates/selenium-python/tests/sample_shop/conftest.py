"""Sample only. Fixtures for the sample shop tests in this folder.

pytest finds this file because it sits next to the tests. The fixtures build on the standard
ones in the root conftest.py: every test gets a new browser, so each test has its own
session and its own cart.
"""

from __future__ import annotations

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from framework.config import setting
from framework.pages.sample_shop.cart_page import CartPage
from framework.pages.sample_shop.products_page import ProductsPage
from framework.pages.sample_shop.shop_login_page import ShopLoginPage


@pytest.fixture()
def products(driver: WebDriver) -> ProductsPage:
    """Signs in to the practice shop and returns the product list page."""
    username, password = setting("SAMPLE_USERNAME"), setting("SAMPLE_PASSWORD")
    if not username or not password:
        pytest.skip("Set SAMPLE_USERNAME and SAMPLE_PASSWORD in environments/<env>.env")
    ShopLoginPage(driver).sign_in(username, password)
    products_page = ProductsPage(driver)
    products_page.wait_until_loaded()
    return products_page


@pytest.fixture()
def cart(driver: WebDriver) -> CartPage:
    return CartPage(driver)
