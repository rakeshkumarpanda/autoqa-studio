"""Example tests. They show the pattern: fixtures give the page objects, the test does the actions
and the checks. Replace them with your own. Markers choose suites: pytest -m smoke
"""

import re

import pytest
from playwright.sync_api import Page, expect


@pytest.mark.smoke
def test_home_page_opens(page: Page):
    page.goto("")
    expect(page).to_have_title(re.compile(r".+"))


@pytest.mark.smoke
@pytest.mark.regression
def test_user_can_sign_in_with_a_valid_account(login_page, settings):
    if not settings.username:
        pytest.skip("Set TEST_USERNAME and TEST_PASSWORD in .env to run this test")
    login_page.open()
    login_page.login(settings.username, settings.password)
    expect(login_page.password_input).to_be_hidden()


@pytest.mark.regression
def test_wrong_password_shows_an_error(login_page, settings):
    if not settings.username:
        pytest.skip("Set TEST_USERNAME in .env to run this test")
    login_page.open()
    login_page.login(settings.username, "wrong-password-123")
    expect(login_page.error_message).to_be_visible()
