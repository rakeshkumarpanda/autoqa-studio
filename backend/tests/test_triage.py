from specpilot.agents.triage import assertions_preserved, classify


def test_value_mismatch_is_a_product_defect_even_with_locator_log():
    msg = "AssertionError: Locator expected to contain text '784.00'\nActual value: Total premium: 627.20\nCall log:\n - waiting for locator(\"body\")\n - locator resolved to <body>"
    assert classify(msg)[0] == "product_defect"


def test_missing_element_is_a_locator_issue():
    msg = "Error: expect(locator).toBeVisible() failed\nLocator: getByTestId('x')\nExpected: visible\nReceived: <element(s) not found>"
    assert classify(msg)[0] == "locator_issue"


def test_flaky_when_passed_on_rerun():
    assert classify("AssertionError", ["failed", "passed"])[0] == "flaky"


def test_blocked_and_unattended():
    assert classify("SPECPILOT_BLOCKED: needs human input")[0] == "blocked"
    assert classify("SPECPILOT_BLOCKED: needs human input", unattended=True)[0] == "needs_human"


def test_environment_issue():
    assert classify("net::ERR_CONNECTION_REFUSED at http://qa")[0] == "environment_issue"


def test_compile_error_is_test_script_defect():
    assert classify("ModuleNotFoundError: No module named 'pages.x'")[0] == "test_script_defect"


def test_fix_may_not_remove_or_change_assertions():
    old = "p.fill_age('30')\nexpect(page.locator('body')).to_contain_text('784.00')\n"
    ok, _ = assertions_preserved(old, old.replace("fill_age", "fill_driver_age"))
    assert ok
    ok, missing = assertions_preserved(old, old.replace("784.00", "627.20"))
    assert not ok and missing
