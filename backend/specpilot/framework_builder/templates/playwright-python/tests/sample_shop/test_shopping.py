"""SAMPLE TESTS. Read these first to see how the framework fits together, then delete the
sample_shop folders (tests, pages, components) and the SAMPLE_* settings.

How one test runs, start to finish:
 1. pytest.ini loads framework/reporting/pytest_plugin.py. framework/config/config.py reads the settings.
 2. The test asks for fixtures by name (products, cart). tests/sample_shop/conftest.py builds them
    on top of the root conftest.py, which opens the browser through framework/browser/browser_factory.py.
 3. Page objects (framework/pages/sample_shop) hold the locators and call UiActions
    (framework/actions/ui_actions.py) for each action.
 4. The test checks the result with expect() or assert. Page objects never assert.
 5. On failure the page fixture saves a screenshot and a trace. The plugin writes
    reports/report.html, reports/results.json and reports/junit.xml.

Run only these tests: pytest -m sample
"""

import re

import pytest
from playwright.sync_api import expect

from framework.utils.files.csv_utils import read_csv
from framework.utils.math_utils import line_total

# Data-driven example: one test per row of test-data/sample-shop-products.csv
PRODUCT_ROWS = read_csv("test-data/sample-shop-products.csv")

pytestmark = pytest.mark.sample


@pytest.mark.smoke
def test_signed_in_shopper_sees_the_product_list(products):
    expect(products.header.user_name).not_to_be_empty()
    expect(products.result_count).to_contain_text("products")


@pytest.mark.regression
def test_search_finds_a_product_by_name(products):
    products.header.search("jacket")
    expect(products.result_count).to_have_text(re.compile(r"1 product"))
    expect(products.product_name("105")).to_have_text("Urban Denim Jacket")


@pytest.mark.regression
@pytest.mark.parametrize("item", PRODUCT_ROWS, ids=[row["name"] for row in PRODUCT_ROWS])
def test_add_to_cart_and_change_the_quantity(products, cart, item):
    products.add_to_cart(item["id"])
    expect(products.header.cart_count).to_have_text("1")

    products.header.open_cart()
    expect(cart.item_name(item["id"])).to_have_text(item["name"])
    assert cart.unit_price(item["id"]) == float(item["price"])

    cart.increase_quantity(item["id"])
    expect(cart.quantity(item["id"])).to_have_text("2")
    # The expected total is worked out with the math utils, not typed in by hand.
    assert cart.line_total(item["id"]) == line_total(float(item["price"]), 2)


@pytest.mark.regression
def test_removing_the_only_item_empties_the_cart(products, cart):
    first = PRODUCT_ROWS[0]
    products.add_to_cart(first["id"])
    expect(products.header.cart_count).to_have_text("1")
    products.header.open_cart()
    cart.remove(first["id"])
    expect(cart.empty_cart_message).to_be_visible()
    # The shop hides the cart badge when the cart is empty.
    expect(products.header.cart_count).to_be_hidden()
