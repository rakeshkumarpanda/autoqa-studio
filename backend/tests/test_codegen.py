import json
import py_compile
import subprocess
import shutil

import pytest

from specpilot.generators.codegen import page_object
from specpilot.generators.codegen import test_file as make_test_file
from specpilot.generators.scaffold import scaffold
from specpilot.wizard import MATRIX

LOGIN = {"login_path": "/login", "user": "#username", "password": "#password", "submit": "button[type=\"submit\"]", "otp_path": "/otp", "otp": "#code", "otp_submit": "button[type=\"submit\"]"}
ELEMENTS = [
    {"name": "driverAge", "label": "Driver age", "kind": "input", "data_type": "number", "locator": {"strategy": "testid", "value": "driver-age"}, "sample": "30"},
    {"name": "notes", "label": "Notes", "kind": "textarea", "data_type": "text", "locator": {"strategy": "id", "value": "notes"}, "sample": "hello"},
    {"name": "calculate", "label": "Calculate", "kind": "button", "data_type": "button", "locator": {"strategy": "testid", "value": "calculate"}},
]
CASES = [
    {"key": "TC-1", "title": "Worked example 1", "requirement_key": "PR-8", "steps": [], "expected": "", "test_type": "Pricing and rating", "automation_candidate": True,
     "test_data": json.dumps({"Driver age": "40", "Expected total premium": "784.00"})},
    {"key": "TC-2", "title": "SQL injection input is handled safely", "requirement_key": "REQ-1", "steps": [], "expected": "", "test_type": "Security", "automation_candidate": True, "test_data": ""},
    {"key": "TC-3", "title": "Manual check", "requirement_key": "REQ-1", "steps": [], "expected": "", "test_type": "Usability", "automation_candidate": False, "test_data": ""},
]
COMBOS = [(t, lang, o, r) for t, langs in MATRIX.items() for lang, o in langs.items() for r in o["runner"]]


@pytest.mark.parametrize("tool,lang,opts,runner", COMBOS, ids=[f"{c[0]}-{c[1]}-{c[3]}" for c in COMBOS])
def test_every_combination_generates_a_full_framework(tool, lang, opts, runner, tmp_path):
    prof = {"tool": tool, "language": lang, "build_tool": opts["build"][0], "runner": runner, "api_library": opts["api"][0], "app_type": "web", "scaffold": True, "login": LOGIN}
    files = scaffold(prof, "demo")
    po = page_object("Quote Page", "http://x/quote", ELEMENTS, prof)
    files += [po, make_test_file("Quote", CASES, {"name": "Quote Page", "url": "http://x/quote", "elements": ELEMENTS}, prof)]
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
    for f in files:
        p = tmp_path / f.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f.code)
        if p.suffix == ".py":
            py_compile.compile(str(p), doraise=True)
        elif p.suffix == ".js" and shutil.which("node"):
            res = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
            assert res.returncode == 0, res.stderr
