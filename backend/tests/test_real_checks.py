"""A generated test either checks the expected result or says it is not verified."""

import pytest

from specpilot.field_rules import field_from_text, valid_value
from specpilot.agents.test_design import _numbers
from specpilot.generators.codegen import _fields, plan_case
from specpilot.generators.codegen import test_file as make_test_file

LOGIN = {"login_path": "/login", "user": "#user", "password": "#password", "submit": "#go"}


def el(name, label, data_type="text", kind="input", **more):
    return {"name": name, "label": label, "kind": kind, "data_type": data_type, "locator": {"strategy": "id", "value": name}, **more}


FORM = [
    el("age", "Driver age", "number", required=True, min="18", max="80", sample="49"),
    el("ncd", "No claims discount years", "number", required=True, min="0", max="9", sample="4"),
    el("cover", "Cover type", "select", "select", options=["Choose", "Comprehensive", "Third Party"], sample="Comprehensive"),
    el("notes", "Notes", sample="hello"),
    el("calculate", "Calculate", "button", "button"),
]


def case(title, tt="Positive", data="", expected=""):
    return {"key": "TC-0001", "title": title, "test_type": tt, "test_data": data, "steps": [], "expected": expected, "automation_candidate": True}


def plan(*args, fields=FORM, path="/quote", **kw):
    return plan_case(case(*args, **kw), _fields(fields), False, LOGIN, path)


def values(p):
    return {f["name"]: v for f, v, _ in p["fills"]}


@pytest.mark.parametrize(("title", "tt"), [
    ("Verify Drivers under 25 must pay a young driver loading of 25 percent.", "Positive"),
    ("Decision table: age under 25 = Yes, cover = No", "Functional"),
    ("State transitions for the quote", "Functional"),
    ("Rate row Comprehensive / 18-24 / 1.25", "Pricing and rating"),
    ("Rounding and minimum premium for the quote", "Pricing and rating"),
    ("Quote: User without permission cannot use the feature", "Security"),
    ("Quote: Session expires and sensitive data is protected", "Security"),
    ("Quote: Saved values match across screens and APIs", "Data integrity"),
    ("Quote: API status codes, schema and errors", "Integration and API"),
    ("Reject input that breaks: Drivers under 25 must pay a loading", "Negative"),
    ("Reject input that breaks: Cover type must be Comprehensive or Third Party", "Negative"),
    ("Boundary value 13 for Tax of 12 percent is added", "Boundary and edge"),
])
def test_a_case_without_a_checkable_result_is_not_verified(title, tt):
    p = plan(title, tt)
    assert p["unverified"] and p["skip"].startswith("Not verified: ")


def test_field_rules_check_the_right_side():
    good = plan("Verify The driver age is required and must be between 18 and 80")
    assert not good.get("skip") and good["error"] is False and good["submit"]
    assert plan("Verify The no claims discount (NCD) years must be between 0 and 9")["error"] is False
    bad = plan("Boundary value 81 for Driver age between 18 and 80", "Boundary and edge", data="Value: 81 (limits found: 18 to 80)", expected="The value is rejected with a range message.")
    assert bad["error"] is True and values(bad)["age"] == "81"
    assert values(bad)["ncd"] == "4", "only the field under test gets the limit value"


def test_worked_example_needs_every_input_on_the_screen():
    good = plan("Worked example", "Pricing and rating", data='{"Example": "1", "Driver age": "30", "Expected total premium": "784.00"}')
    assert not good.get("skip") and good["texts"] == ["784.00"] and values(good)["age"] == "30"
    bad = plan("Worked example", "Pricing and rating", data='{"Engine size": "2000", "Expected total premium": "784.00"}')
    assert "Engine size" in bad["unverified"]


def test_optional_field_is_left_empty():
    p = plan("Verify Notes is optional")
    assert p["error"] is False and values(p)["notes"] == ""


def test_script_and_injection_need_a_text_field():
    assert plan("Quote: Script input is encoded on display", "Security")["security"] == "xss"
    assert plan("Quote: SQL injection input is handled safely", "Security")["security"] == "sql"
    numbers_only = [f for f in FORM if f["name"] != "notes"]
    assert plan("Quote: SQL injection input is handled safely", "Security", fields=numbers_only)["unverified"]


def test_signed_out_check_uses_the_recorded_sign_in_form():
    assert plan("Quote: Access without signing in is blocked", "Security")["signed_out"] == "#password"
    assert plan("Quote: Access without signing in is blocked", "Security", path="/login")["unverified"]


@pytest.mark.parametrize(("tool", "lang"), [("playwright", "typescript"), ("playwright", "javascript"), ("playwright", "python"), ("playwright", "java"),
                                            ("cypress", "typescript"), ("selenium", "python"), ("selenium", "java"), ("selenium", "typescript")])
def test_every_stack_waits_before_it_says_no_error_and_reports_what_it_cannot_check(tool, lang):
    prof = {"tool": tool, "language": lang, "login": LOGIN}
    cases = [case("Verify The driver age must be between 18 and 80"), dict(case("State transitions for the quote", "Functional"), key="TC-0002"),
             dict(case("Quote: Script input is encoded on display", "Security"), key="TC-0003")]
    f = make_test_file("Quote", cases, {"name": "Quote", "url": "http://x/quote", "elements": FORM}, prof)
    assert set(f.unverified) == {"TC-0002"} and "Not verified: " in f.code
    assert "user-invalid" in f.code and ("settle(" in f.code or "waitForRequests(driver)" in f.code or "wait_for_requests(driver)" in f.code)
    assert "Script from user input ran in the page" in f.code


def test_limits_at_the_end_of_a_sentence_are_read():
    assert _numbers("must be between 18 and 80.") == [18, 80]
    f = field_from_text("The driver age is required and must be between 18 and 80.", "")
    assert (f["min"], f["max"]) == ("18", "80") and valid_value("number", f) == "49"
