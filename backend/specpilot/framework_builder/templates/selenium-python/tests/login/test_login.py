"""Example tests. They show the pattern: fixtures give the page objects, the test does the actions
and the checks. Replace them with your own. Markers choose suites: pytest -m smoke
"""

import pytest


@pytest.mark.smoke
def test_home_page_opens(ui):
    ui.open()
    assert ui.title() != ""


@pytest.mark.smoke
@pytest.mark.regression
def test_user_can_sign_in_with_a_valid_account(login_page, ui, settings):
    if not settings.username:
        pytest.skip("Set TEST_USERNAME and TEST_PASSWORD in .env to run this test")
    login_page.open()
    login_page.login(settings.username, settings.password)
    ui.wait_for_hidden(login_page.password_input)


@pytest.mark.regression
def test_wrong_password_shows_an_error(login_page, ui, settings):
    if not settings.username:
        pytest.skip("Set TEST_USERNAME in .env to run this test")
    login_page.open()
    login_page.login(settings.username, "wrong-password-123")
    assert ui.text(login_page.error_message), "An error message should be shown"
