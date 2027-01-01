"""New scripts in a framework that a team already has: reuse, commented additions, written rules, step records."""

import json
import re

import pytest

from specpilot.agents import evidence, existing, standards_rules
from specpilot.agents.execution import repo_commands
from specpilot.agents.framework_analysis import analyse
from specpilot.generators import codegen as g
from specpilot.generators.steps import record_steps, recorder_file
from specpilot.models import Project, Result, Script

LOGIN = [{"name": "username", "label": "Username", "kind": "input", "data_type": "text", "sample": "abc", "locator": {"strategy": "id", "value": "username"}},
         {"name": "city", "label": "City", "kind": "input", "data_type": "text", "sample": "Pune", "required": True, "locator": {"strategy": "id", "value": "city"}},
         {"name": "save", "label": "Save", "kind": "button", "locator": {"strategy": "testid", "value": "save"}}]
CASE = {"key": "TC-0001", "title": "City left empty is rejected", "test_type": "Negative", "requirement_key": "R1", "steps": [{"action": "Leave City empty and save", "expected": "An error message is shown"}], "expected": "An error message is shown", "test_data": "{}", "automation_candidate": True}

PAGE_TS = """import { Page, Locator } from '@playwright/test';

export class LoginPage {
  readonly page: Page;
  readonly username: Locator;

  constructor(page: Page) {
    this.page = page;
    this.username = page.locator('#username');
  }

  async open() {
    await this.page.goto('/login.html');
  }

  async enterUsername(value: string) {
    await this.username.fill(value);
  }
}
"""


@pytest.fixture
def repo(tmp_path):
    for path, text in {"package.json": json.dumps({"devDependencies": {"@playwright/test": "1.50.0", "typescript": "5.0.0"}}), "playwright.config.ts": "import { defineConfig } from '@playwright/test';\nexport default defineConfig({ testDir: './tests' });\n",
                       "pages/login.page.ts": PAGE_TS, "tests/login.spec.ts": "import { test } from '@playwright/test';\nimport { LoginPage } from '../pages/login.page';\n\ntest('opens', async ({ page }) => {\n  await new LoginPage(page).open();\n});\n",
                       "CONTRIBUTING.md": "# Coding standards\n- Use 4 spaces for indentation.\n- Use double quotes for strings.\n"}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    return tmp_path


def fit(root):
    profile = analyse(root)
    profile["login"] = {}
    rules = standards_rules.read(root, profile)
    r = existing.Repo(root, profile, {}, rules["follow"])
    gp = r.profile
    url = "http://localhost:9/login.html"
    page = g.page_object("Login", url, LOGIN, gp)
    test = g.test_file("Login", [CASE], {"name": "Login", "url": url, "elements": LOGIN}, gp)
    test.kind, test.cases = "web", ["TC-0001"]
    files, reused, browser = existing.fit(r, [page, test], [(page, "Login", url, LOGIN, None)], "http://localhost:9")
    gp.update(helper_dir=r.helpers, browser_expr=browser, steps_module="")
    return r, r.finish(record_steps(files, gp, reused)), rules


def test_page_object_is_reused_and_additions_are_commented(repo):
    r, files, _ = fit(repo)
    change = next(c for c in r.changes if c.path == "pages/login.page.ts")
    assert "Added by AutoQA Studio" in change.code and "Please review" in change.code
    assert change.original == PAGE_TS
    for line in PAGE_TS.splitlines():
        assert line in change.code  # nothing of the team was changed or removed
    assert not any(f.path.endswith("login.page.ts") for f in files)
    test = next(f for f in files if f.kind == "web")
    assert "enterUsername(" in test.code and "startCase(" in test.code and "finishCase(" in test.code


def test_written_rules_win_and_the_difference_is_shown(repo):
    _, files, rules = fit(repo)
    assert "CONTRIBUTING.md" in rules["documents"]
    assert any(d["written"] == "double" and d["code"] == "single" for d in rules["differences"])
    test = next(f for f in files if f.kind == "web")
    assert 'from "@playwright/test"' in test.code and re.search(r"^    \S", test.code, re.M) and not re.search(r"^  \S", test.code, re.M)


@pytest.mark.parametrize("tool,language,runner", [("playwright", "typescript", "playwright-test"), ("playwright", "python", "pytest"), ("selenium", "python", "pytest"), ("selenium", "java", "testng"), ("selenium", "typescript", "mocha"), ("cypress", "typescript", "cypress")])
def test_every_tool_gets_a_step_recorder(tool, language, runner):
    f = recorder_file({"tool": tool, "language": language, "runner": runner, "base_package": "com.shop.qa", "build_tool": "maven"})
    assert "AUTOQA_STEPS_DIR" in f.code and "******" in f.code


def test_a_success_message_in_an_alert_is_not_an_error():
    hit = re.compile(g.SUCCESS_TEXT, re.I)
    assert all(hit.search(t) for t in ("Contact saved", "Your order was submitted successfully", "Welcome back"))
    assert not any(hit.search(t) for t in ("Contact not saved", "Email is required", "Could not be updated", "We couldn't save. Nothing was added", "Invalid value", ""))


def test_only_our_tests_are_run_in_a_repository(tmp_path):
    def scripts(*paths):
        for p in paths:
            (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / p).write_text("x")
        return [Script(path=p, kind="web") for p in paths]

    assert repo_commands({"tool": "playwright", "language": "typescript"}, tmp_path, scripts("tests/a.spec.ts"))[1] == ["npx", "playwright", "test", "tests/a.spec.ts", "--reporter=junit"]
    (tmp_path / "pom.xml").write_text("<project/>")
    assert "-Dtest=com.x.ATest" in repo_commands({"tool": "selenium", "language": "java"}, tmp_path, scripts("src/test/java/com/x/ATest.java"))[1]


def test_step_record_hides_secrets_and_keeps_test_data(tmp_path):
    project = Project(id=987, name="x", settings={"element_map": {"#email": {"name": "ContactPage.email", "label": "Email", "locator": "id: email"}}, "login_flow": {"user": "#u"}})
    e = evidence.Evidence(project, 1, tmp_path, ["Secret1!"])
    e.begin()
    rows = [{"t": 1, "kind": "step", "element": "#email", "action": "fill", "value": "john@example.test"}, {"t": 2, "kind": "step", "element": "LOGIN.user", "action": "fill", "value": "Secret1!"}, {"t": 3, "kind": "step", "element": "A.b", "action": "fill", "value": "  "}]
    (e.work / "TC-0007.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n{broken")
    e.end()
    res = Result(test_name="tests.test_a::test_tc_0007_x", status="passed")
    e.fill(res, ["passed"])
    assert [(s["element"], s["value"]) for s in res.steps] == [("ContactPage.email", "john@example.test"), ("LOGIN.user", "[MASKED]"), ("A.b", "(2 spaces)")]
    assert res.steps[1]["locator"] == "css: #u"
