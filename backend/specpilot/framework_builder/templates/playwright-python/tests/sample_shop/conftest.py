"""Sample only. Fixtures for the sample shop tests in this folder.

pytest finds this file because it sits next to the tests. The fixtures build on the standard
ones in the root conftest.py: every test gets a new browser context, so each test has its own
session and its own cart.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from framework.config import setting
from framework.pages.sample_shop.cart_page import CartPage
from framework.pages.sample_shop.products_page import ProductsPage
from framework.pages.sample_shop.shop_login_page import ShopLoginPage


@pytest.fixture()
def products(page: Page) -> ProductsPage:
    """Signs in to the practice shop and returns the product list page."""
    username, password = setting("SAMPLE_USERNAME"), setting("SAMPLE_PASSWORD")
    if not username or not password:
        pytest.skip("Set SAMPLE_USERNAME and SAMPLE_PASSWORD in environments/<env>.env")
    ShopLoginPage(page).sign_in(username, password)
    products_page = ProductsPage(page)
    expect(products_page.product_grid).to_be_visible()
    return products_page


@pytest.fixture()
def cart(page: Page) -> CartPage:
    return CartPage(page)
