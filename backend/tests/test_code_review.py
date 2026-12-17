from types import SimpleNamespace

from conftest import DEMO

from specpilot.agents.code_review import CHECKS, offline_findings
from specpilot.ingestion.code_index import build_index


def _reqs():
    lines = (DEMO / "docs" / "ABC_Motor_BRD.md").read_text().splitlines()
    return [SimpleNamespace(key=f"PR-{i}", title=line[3:], description=line[3:]) for i, line in enumerate(lines) if line[:1].isdigit()]


def test_calculation_differences_find_exactly_the_planted_bugs():
    root = DEMO / "acme_motor"
    found = offline_findings(root, build_index(root), lambda p: True, _reqs())
    calc = sorted(f["title"].split(" is ")[0] for f in found if f["category"] == "Calculation difference")
    assert calc == ["MAX_NCD_DISCOUNT", "MIN_PREMIUM"]


def test_sensitive_logging_check_ignores_login_signatures():
    pat = next(c[3] for c in CHECKS if c[0].startswith("Sensitive"))
    assert not pat.search("def login(username: str = Form(...), password: str = Form(...)):")
    assert pat.search('logger.info("password %s", password)')
