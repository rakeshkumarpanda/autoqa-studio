"""Failure classification (plan 7.10.2) and the assertion guard (7.10.4).

Classes: product_defect, test_script_defect, locator_issue, test_data_issue,
environment_issue, flaky, blocked. Pure functions, so they are easy to test.
"""

from __future__ import annotations

import re

CLASSES = ["product_defect", "test_script_defect", "locator_issue", "test_data_issue", "environment_issue", "flaky", "blocked", "needs_human"]
LABELS = {
    "product_defect": "Product defect", "test_script_defect": "Test script defect", "locator_issue": "Locator issue",
    "test_data_issue": "Test data issue", "environment_issue": "Environment issue", "flaky": "Flaky", "blocked": "Blocked", "needs_human": "Needs human input",
}

# The tools that run the tests are missing or broken. Nothing was checked in the app.
SETUP = re.compile(
    r"Command not found|command not found|is not recognized as an internal or external command|No module named '?\"?(pytest|playwright|selenium|_pytest|xdist)"
    r"|npm (ERR!|error) (code E|network|404)|could not determine executable to run|Cannot find module '@?(playwright|cypress|selenium-webdriver|mocha)"
    r"|Cypress (executable|verification)|binary is missing|JAVA_HOME|Could not resolve dependencies|Unsupported class file major version"
    r"|Executable doesn't exist|browserType\.launch|SessionNotCreated|Unable to obtain driver|Docker is not installed|the Docker daemon", re.I)

RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("blocked", re.compile(r"SPECPILOT_BLOCKED", re.I), "Waiting for credentials or an OTP"),
    ("environment_issue", SETUP, "The test tools are not installed or could not start, so the app was not tested. Tick Install dependencies first and check the log"),
    ("test_data_issue", re.compile(r"Precondition not met", re.I), "The screen needs app state the test could not set up (for example items in a cart)"),
    ("environment_issue", re.compile(r"\b(ECONNREFUSED|ENOTFOUND|EAI_AGAIN|ETIMEDOUT)\b|net::ERR_|Connection refused|ConnectException|UnknownHostException|Name or service not known|getaddrinfo|\b50[234]\b.*(Gateway|Service Unavailable)|SSLHandshake|certificate (has expired|verify failed)|browserType\.launch|Executable doesn't exist|chrome not reachable|SessionNotCreated|DevToolsActivePort|Docker daemon", re.I), "The environment or browser could not be reached"),
    ("locator_issue", re.compile(r"NoSuchElement|Unable to locate element|no such element|waiting for (locator|selector)|locator\.(click|fill|selectOption|check)|strict mode violation|resolved to \d+ elements|Timed out retrying.*(cy\.get|find)|Expected to find element|StaleElementReference|ElementNotInteractable|element not interactable|ElementClickIntercepted|is not clickable at point|getByTestId|getByRole|get_by_role|element is not attached", re.I), "The element could not be found or used"),
    ("test_script_defect", re.compile(r"SyntaxError|TypeError: (?!.*expect)|ReferenceError|NameError|ImportError|ModuleNotFoundError|Cannot find module|cannot find symbol|compilation (error|failure)|COMPILATION ERROR|AttributeError|is not a function|is not defined|NullPointerException[\s\S]{0,400}(Test|Page)\.java|IndentationError|fixture '.*' not found|TS\d{4}:", re.I), "The test code itself is broken"),
    ("test_data_issue", re.compile(r"already exists|duplicate (key|entry|record)|\b409\b|Conflict|constraint violation|record not found|no test data|invalid test data|expired (card|policy|account)|account (is )?locked|unique constraint", re.I), "The test data is missing, used up or invalid"),
    ("product_defect", re.compile(r"AssertionError|AssertionFailedError|assert(Equals|True|That|ion)|expected[\s\S]{0,80}(but (was|got|found)|received|to (equal|be|have|contain))|toHave(Text|Count|URL|Value)|toBe(Visible|Truthy)|toEqual|toContain|should\(|\b500\b.*Internal Server Error|Internal Server Error|status code 5\d\d|Expected: .*\n.*Received", re.I), "The app did not behave as the test expects"),
]

VALUE_MISMATCH = re.compile(r"(AssertionError|AssertionFailedError|ComparisonFailure|expect\(|Expect \")[\s\S]{0,6000}(Actual value|unexpected value|but was|but found|Received( string| value)?:|expected:<|Expected: )", re.I)
# The rejection check: error message selectors plus the browser's own :invalid state.
NO_REJECTION = re.compile(r"(\.field-error|\.invalid-feedback)[\s\S]{0,300}(input|textarea|select):invalid", re.I)
ELEMENT_MISSING = re.compile(r"resolved to 0 elements|element\(s\) not found|element not found|NoSuchElement|Unable to locate element|Expected to find element|Timed out retrying.*(cy\.get|find)", re.I)


def classify(message: str, attempts: list[str] | None = None, unattended: bool = False) -> tuple[str, str]:
    """Return (class, reason). ``attempts`` lists per-attempt outcomes ('passed'/'failed')."""
    attempts = attempts or []
    if "passed" in attempts and any(a in ("failed", "error") for a in attempts):
        return "flaky", f"Passed {attempts.count('passed')} of {len(attempts)} runs on the same build"
    text = message or ""
    if re.search(r"OPENED WITHOUT SIGN-IN", text):
        return "needs_human", "The screen opened without signing in. Decide if it is meant to be public. If not, raise a security defect."
    if re.search(r"Script from user input ran|UnexpectedAlertPresent|UnhandledAlert|unexpected alert open", text, re.I):
        return "product_defect", "An alert opened that the test did not expect. In the script input test this means text typed by a user runs as code."
    # An assertion that found its element but saw a different value is about the app,
    # even though the call log mentions locators.
    if VALUE_MISMATCH.search(text) and not ELEMENT_MISSING.search(text) and not any(p.search(text) for _, p, _ in RULES[:3]):
        return "product_defect", "The app showed a different value than the expected result"
    # A negative test waited for a validation message and none appeared: the app accepted invalid input.
    if NO_REJECTION.search(text) and ELEMENT_MISSING.search(text) and not re.search(r"Precondition not met|SPECPILOT_BLOCKED", text):
        return "product_defect", "The app accepted an invalid value: no validation message appeared. Confirm the rule, then raise a defect."
    for cls, pat, reason in RULES:
        if pat.search(text):
            if cls == "blocked" and unattended:
                return "needs_human", "Unattended run reached a step that needs a person (credentials or OTP)"
            return cls, reason
    if re.search(r"Timeout|timed out|exceeded", text, re.I):
        return "environment_issue", "The step timed out. The environment may be slow."
    return "needs_human", "Unrecognised failure. A person must check it before it counts as a defect."


TEST_SIDE = {"test_script_defect", "locator_issue", "test_data_issue"}

_ASSERT_LINE = re.compile(r"\b(assert\w*|expect\s*\(|\.should\s*\(|verify\w*\s*\(|Assert\.\w+|Assertions\.\w+|assertThat|to(Have|Be|Equal|Contain)\w*|statusCode\s*\(|\.then\(\)\.)", re.I)


def assertions(code: str) -> list[str]:
    return [re.sub(r"\s+", " ", ln.strip()) for ln in code.splitlines() if _ASSERT_LINE.search(ln) and not ln.strip().startswith(("//", "#", "*"))]


def assertions_preserved(old: str, new: str) -> tuple[bool, list[str]]:
    """A test-side fix may never change or remove an assertion or expected result."""
    before, after = assertions(old), assertions(new)
    missing = [a for a in before if a not in after]
    return (not missing, missing)
