import re
import json
import py_compile
import subprocess
import shutil

import pytest

from specpilot.generators.codegen import journey_test_file, page_object
from specpilot.generators.codegen import test_file as make_test_file
from specpilot.generators.scaffold import scaffold
from specpilot.wizard import MATRIX

LOGIN = {"login_path": "/login", "user": "#username", "password": "#password", "submit": "button[type=\"submit\"]", "otp_path": "/otp", "otp": "#code", "otp_submit": "button[type=\"submit\"]"}
ELEMENTS = [
    {"name": "driverAge", "label": "Driver age", "kind": "input", "data_type": "number", "locator": {"strategy": "testid", "value": "driver-age"}, "sample": "30"},
    {"name": "notes", "label": "Notes", "kind": "textarea", "data_type": "text", "locator": {"strategy": "id", "value": "notes"}, "sample": "hello"},
    {"name": "calculate", "label": "Calculate", "kind": "button", "data_type": "button", "locator": {"strategy": "testid", "value": "calculate"}},
    {"name": "email", "label": "Email", "kind": "input", "data_type": "email", "required": True, "locator": {"strategy": "id", "value": "email"}, "sample": "a@example.test"},
    {"name": "searchProducts", "label": "Search products", "kind": "input", "data_type": "search", "locator": {"strategy": "testid", "value": "header-search"}, "sample": "Test"},
    {"name": "searchButton", "label": "Search", "kind": "button", "data_type": "button", "locator": {"strategy": "testid", "value": "header-search-button"}},
]
JOURNEY = {"name": "Complete the journey from Checkout to Thank you", "final_path": "/shop/confirmation.html", "final_heading": "Thank you for your order!", "completed": True,
           "steps": [{"action": "goto", "path": "/shop/checkout.html"}, {"action": "fill", "css": "#name", "value": "Test User", "label": "Name"},
                     {"action": "select", "css": "#country", "value": "India", "label": "Country"}, {"action": "check", "css": "#terms", "label": "I agree"},
                     {"action": "fill", "css": "#card", "env": "SP_CARD_NUMBER", "label": "Card number"}, {"action": "click", "css": "[data-testid=\"pay\"]", "label": "Pay"}]}
SETUP = [{"path": "/products", "css": "[data-testid=\"add-to-cart-1\"]"}]
CASES = [
    {"key": "TC-1", "title": "Worked example 1", "requirement_key": "PR-8", "steps": [], "expected": "", "test_type": "Pricing and rating", "automation_candidate": True,
     "test_data": json.dumps({"Driver age": "40", "Expected total premium": "784.00"})},
    {"key": "TC-2", "title": "SQL injection input is handled safely", "requirement_key": "REQ-1", "steps": [], "expected": "", "test_type": "Security", "automation_candidate": True, "test_data": ""},
    {"key": "TC-4", "title": "Reject input that breaks: Email accepts only a valid email", "requirement_key": "BR-1", "steps": [], "expected": "The system rejects the input", "test_type": "Negative", "automation_candidate": True, "test_data": ""},
    {"key": "TC-5", "title": "Verify Quote shows the browser title \"Quote | Demo\"", "requirement_key": "REQ-2", "steps": [], "expected": "", "test_type": "Positive", "automation_candidate": True, "test_data": ""},
    {"key": "TC-3", "title": "Manual check", "requirement_key": "REQ-1", "steps": [], "expected": "", "test_type": "Usability", "automation_candidate": False, "test_data": ""},
]
COMBOS = [(t, lang, o, r) for t, langs in MATRIX.items() for lang, o in langs.items() for r in o["runner"]]


@pytest.mark.parametrize("tool,lang,opts,runner", COMBOS, ids=[f"{c[0]}-{c[1]}-{c[3]}" for c in COMBOS])
def test_every_combination_generates_a_full_framework(tool, lang, opts, runner, tmp_path):
    prof = {"tool": tool, "language": lang, "build_tool": opts["build"][0], "runner": runner, "api_library": opts["api"][0], "app_type": "web", "scaffold": True, "login": LOGIN}
    files = scaffold(prof, "demo")
    po = page_object("Quote Page", "http://x/quote", ELEMENTS, prof, setup=SETUP)
    assert "add-to-cart-1" in po.code, "recorded setup steps go into the page object"
    jf = journey_test_file("Full journey 1", [{"key": "TC-9", "title": "End-to-end: checkout"}], JOURNEY, prof)
    assert "SP_CARD_NUMBER" in jf.code and "4242" not in jf.code and "Thank you for your order!" in jf.code
    files += [po, jf, make_test_file("Quote", CASES, {"name": "Quote Page", "url": "http://x/quote", "elements": ELEMENTS}, prof)]
    paths = [f.path for f in files]
    assert "STANDARDS.md" in paths
    assert any("auth" in p.lower() or "login" in p.lower() for p in paths)
    code = "\n".join(f.code for f in files)
    # Secrets come from the environment only.
    assert "demo-pass" not in code and "SP_PASSWORD" in code
    test_code = files[-1].code
    assert "784.00" in test_code, "the worked example must be asserted"
    # The injection string never goes into a number field.
    for line in test_code.splitlines():
        if "OR '1'='1" in line:
            assert "notes" in line.lower() or "Notes" in line
    # The negative email case puts a broken email in the email field and never touches the header search.
    neg = test_code[test_code.index("TC-4"):test_code.index("TC-5")]
    assert "not-an-email" in neg
    assert "Test" not in [ln.strip() for ln in neg.splitlines()] and "header" not in neg.lower().replace("headers", "")
    assert "invalid" in neg, "native browser validation counts as a rejection"
    # The title case checks the title and fills nothing.
    title_case = test_code[test_code.index("TC-5"):test_code.index("TC-3")]
    assert "Quote | Demo" in title_case and "a@example.test" not in title_case
    for f in files:
        p = tmp_path / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f.code)
        if p.suffix == ".py":
            py_compile.compile(str(p), doraise=True)
        elif p.suffix == ".js" and shutil.which("node"):
            res = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
            assert res.returncode == 0, res.stderr


def test_plan_skips_form_check_that_needs_an_irreversible_button():
    from specpilot.generators.codegen import _fields, plan_case
    els = _fields([
        {"name": "phone", "label": "Phone *", "kind": "input", "data_type": "tel", "locator": {"strategy": "id", "value": "phone"}, "sample": "555"},
        {"name": "pay", "label": "Proceed to payment", "kind": "button", "data_type": "button", "irreversible": True, "locator": {"strategy": "id", "value": "pay"}},
        {"name": "menu", "label": "Test User", "kind": "button", "data_type": "button", "locator": {"strategy": "id", "value": "menu"}},
    ])
    case = {"key": "TC-9", "title": "Reject input that breaks: Phone is mandatory", "test_type": "Negative", "steps": [], "expected": "", "test_data": ""}
    plan = plan_case(case, els)
    assert plan["skip"] and "Proceed to payment" in plan["skip"]
    assert plan["submit"] is None, "never press a menu button as the submit"
    allowed = plan_case(case, els, allow_irreversible=True)
    assert not allowed.get("skip") and allowed["submit"]["label"] == "Proceed to payment"
    assert ("", False) == next((v, e) for f, v, e in allowed["fills"] if f["label"] == "Phone *")


def test_one_sided_limit_boundaries():
    from types import SimpleNamespace
    from specpilot.agents.test_design import offline_cases
    r = SimpleNamespace(id=1, key="BR-1", title="Quantity accepts only positive whole numbers", description="Quantity below 1 is rejected.",
                        feature="Cart", module="", kind="business_rule", priority="High", source_ref="", acceptance_criteria=[], derived=True)
    cases = [c for c in offline_cases(SimpleNamespace(app_url="", app_type="web", domain="", settings={}), [r]) if c["test_type"] == "Boundary and edge"]
    exp = {c["test_data"].split()[1]: c["expected"] for c in cases}
    assert "accepted" in exp["2"] and "rejected" in exp["0"]


# --------------------------------------------------------------------------- standard framework projects

from specpilot.framework_builder.project import STANDARD_RUNNERS, adapt, prepare_profile, project_framework, python_packages  # noqa: E402


def _resolves(path: str, spec: str, paths: set[str]) -> bool:
    import posixpath

    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
    return any(target + ext in paths for ext in (".ts", ".js", ".d.ts", "")) or any(p.startswith(target + "/index.") for p in paths)


@pytest.mark.parametrize("tool,lang", list(STANDARD_RUNNERS), ids=[f"{t}-{lang}" for t, lang in STANDARD_RUNNERS])
def test_project_flow_uses_the_standard_framework(tool, lang, tmp_path):
    prof = prepare_profile({"tool": tool, "language": lang, "build_tool": "", "runner": STANDARD_RUNNERS[(tool, lang)], "app_type": "web", "login": LOGIN})
    files = project_framework(prof, "Demo Shop", "https://qa.example.com/")
    po = page_object("Login", "http://x/login", ELEMENTS, prof, setup=SETUP)
    jf = journey_test_file("Full journey 1", [{"key": "TC-9", "title": "End-to-end: checkout"}], JOURNEY, prof)
    tf = make_test_file("Quote", CASES, {"name": "Login", "url": "http://x/login", "elements": ELEMENTS}, prof)
    generated = [adapt(f, prof) for f in (po, jf, tf)]
    files += generated
    files += python_packages([f.path for f in files]) if lang == "python" else []
    paths = {f.path for f in files}
    # The same standard framework as the Framework builder, without the practice-shop sample.
    for must in ("FRAMEWORK_GUIDE.md", "STANDARDS.md", ".github/workflows/ui-tests.yml"):
        assert must in paths, must
    assert not [p for p in paths if "sample" in p.lower()]
    assert not [p for p in paths if "/login/" in p and ("tests/" in p or "e2e/" in p) and p not in {f.path for f in generated}]
    # A generated page never replaces a standard class.
    assert "AppLoginPage" in po.code
    # Tests sit in feature folders and read values through the framework settings.
    assert "/quote" in tf.path.lower() and "/full-journey-1" in jf.path.replace("_", "-").replace("fulljourney1", "full-journey-1")
    for f in generated:
        assert "process.env" not in f.code and "Cypress.env(" not in f.code and "os.environ" not in f.code and "System.getenv" not in f.code, f.path
        assert "SP_USERNAME" not in f.code and "SP_PASSWORD" not in f.code
    assert "SP_CARD_NUMBER" in jf.code and "4242" not in jf.code
    env = next(code for p, code in ((f.path, f.code) for f in files) if p == ".env.example")
    assert "TEST_USERNAME" in env and "SP_CARD_NUMBER=" in env
    # Relative imports point at files that exist.
    for f in files:
        if f.path.endswith((".ts", ".js")):
            for spec in re.findall(r"(?:from |require\()'(\.[^']+)'", f.code):
                assert _resolves(f.path, spec, paths), f"{f.path} imports {spec}"
    if lang == "java":
        pkg = prof["base_package"]
        assert f"package {pkg}.tests." in tf.code and "WebDriver driver = driver();" in tf.code or "Page page = page();" in tf.code
    for f in files:
        p = tmp_path / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f.code)
        if p.suffix == ".py":
            py_compile.compile(str(p), doraise=True)
        elif p.suffix == ".js" and shutil.which("node"):
            res = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
            assert res.returncode == 0, (f.path, res.stderr)
    if lang == "python":
        mods = [p for p in paths if p.endswith(".py") and p.startswith("tests/")]
        assert all(any(q == posixpath_dir(m) + "/__init__.py" for q in paths) for m in mods)


def posixpath_dir(path: str) -> str:
    import posixpath

    return posixpath.dirname(path)
