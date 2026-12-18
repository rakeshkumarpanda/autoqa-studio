"""SAMPLE TESTS. Read these first to see how the framework fits together, then delete the
sample_shop folders (tests, pages, components) and the SAMPLE_* settings.

How one test runs, start to finish:
 1. pytest.ini loads framework/reporting/pytest_plugin.py. framework/config/config.py reads the settings.
 2. The test asks for fixtures by name (products, cart, ui). tests/sample_shop/conftest.py builds them
    on top of the root conftest.py, which starts the browser through framework/browser/browser_factory.py.
 3. Page objects (framework/pages/sample_shop) hold the locators and call UiActions
    (framework/actions/ui_actions.py), which waits for each element before it acts.
 4. The test checks the result with assert. Page objects never assert.
 5. On failure the driver fixture saves a screenshot. The plugin writes
    reports/report.html, reports/results.json and reports/junit.xml.

Run only these tests: pytest -m sample
"""

import pytest

from framework.utils.files.csv_utils import read_csv
from framework.utils.math_utils import line_total

# Data-driven example: one test per row of test-data/sample-shop-products.csv
PRODUCT_ROWS = read_csv("test-data/sample-shop-products.csv")

pytestmark = pytest.mark.sample


@pytest.mark.smoke
def test_signed_in_shopper_sees_the_product_list(products, ui):
    assert ui.text(products.header.USER_NAME) != ""
    assert "products" in ui.text(products.RESULT_COUNT)


@pytest.mark.regression
def test_search_finds_a_product_by_name(products, ui):
    products.header.search("jacket")
    ui.wait_for_text_containing(products.RESULT_COUNT, "1 product")
    assert ui.text(products.product_name("105")) == "Urban Denim Jacket"


@pytest.mark.regression
@pytest.mark.parametrize("item", PRODUCT_ROWS, ids=[row["name"] for row in PRODUCT_ROWS])
def test_add_to_cart_and_change_the_quantity(products, cart, ui, item):
    products.add_to_cart(item["id"])
    products.header.wait_for_cart_count("1")

    products.header.open_cart()
    assert ui.text(cart.item_name(item["id"])) == item["name"]
    assert cart.unit_price(item["id"]) == float(item["price"])

    cart.increase_quantity(item["id"])
    ui.wait_for_text(cart.quantity(item["id"]), "2")
    # The expected total is worked out with the math utils, not typed in by hand.
    assert cart.line_total(item["id"]) == line_total(float(item["price"]), 2)


@pytest.mark.regression
def test_removing_the_only_item_empties_the_cart(products, cart, ui):
    first = PRODUCT_ROWS[0]
    products.add_to_cart(first["id"])
    products.header.wait_for_cart_count("1")
    products.header.open_cart()
    cart.remove(first["id"])
    ui.wait_for_visible(cart.EMPTY_CART_MESSAGE)
    # The shop hides the cart badge when the cart is empty.
    ui.wait_for_hidden(products.header.CART_COUNT)
