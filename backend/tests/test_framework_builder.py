"""The standalone Framework builder: every stack builds a complete, runnable project."""

from __future__ import annotations

import ast
import io
import json
import zipfile

import pytest

from specpilot.framework_builder import OPTIONS, BuildOptions, build, build_zip

STACKS = [(tool, lang, build_tool)
          for tool, spec in OPTIONS["tools"].items()
          for lang in spec["languages"]
          for build_tool in OPTIONS["languages"][lang]["build"]]

CI_FILES = {"github": ".github/workflows/ui-tests.yml", "gitlab": ".gitlab-ci.yml", "azure": "azure-pipelines.yml",
            "jenkins": "Jenkinsfile", "bitbucket": "bitbucket-pipelines.yml"}


def _files(tool, lang, build_tool, **extra):
    options = {"tool": tool, "language": lang, "build_tool": build_tool, "project_name": "shop-tests",
               "base_url": "https://qa.example.com/", "ci": list(CI_FILES), **extra}
    return {f.path: f.code for f in build(options)}


@pytest.mark.parametrize("tool,lang,build_tool", STACKS)
def test_every_stack_builds_without_placeholders(tool, lang, build_tool):
    files = _files(tool, lang, build_tool, java_package="com.acme.qa")
    assert files, "no files were built"
    for path, code in files.items():
        assert "__PKG" not in path and "__PKG" not in code, path
        assert "__PROJECT_NAME__" not in code and "__BASE_URL__" not in code and "__TOOL__" not in code, path
    for name, path in CI_FILES.items():
        assert path in files, f"{name} CI file missing"
        assert "reports" in files[path], f"{name} CI file does not keep the report"
    for must in ("README.md", "STANDARDS.md", ".env.example", ".gitignore", "environments/qa.env",
                 "test-data/sample-shop-products.csv"):
        assert must in files, must
    assert any(p.endswith(("report-shell.html", "report_shell.html")) for p in files)


@pytest.mark.parametrize("tool,lang,build_tool", STACKS)
def test_every_stack_has_the_sample_shop_suite(tool, lang, build_tool):
    files = _files(tool, lang, build_tool)
    sample_tests = [p for p in files if ("sample-shop" in p or "sample_shop" in p or "sampleshop" in p)
                    and ("test" in p.lower() or ".cy." in p)]
    assert sample_tests, "no sample tests"
    sample_pages = [p for p in files if ("sample-shop" in p or "sample_shop" in p or "sampleshop" in p) and "page" in p.lower()]
    assert len(sample_pages) >= 3, sample_pages
    env = files["environments/qa.env"]
    assert "SAMPLE_APP_URL=https://automation-practice-lab.onrender.com/e2e-shop/" in env
    readme = files["README.md"]
    assert "## Start here: the sample tests" in readme
    assert "SAMPLE_" not in files[".env.example"]


@pytest.mark.parametrize("tool,lang,build_tool", [s for s in STACKS if s[1] == "python"])
def test_python_files_compile(tool, lang, build_tool):
    for path, code in _files(tool, lang, build_tool).items():
        if path.endswith(".py"):
            ast.parse(code, filename=path)
    assert "sample:" in _files(tool, lang, build_tool).get("pytest.ini", "")


@pytest.mark.parametrize("tool,lang,build_tool", [s for s in STACKS if s[1] in ("typescript", "javascript")])
def test_node_projects_have_the_standard_scripts(tool, lang, build_tool):
    files = _files(tool, lang, build_tool)
    scripts = json.loads(files["package.json"])["scripts"]
    for name in ("test", "test:smoke", "test:regression", "test:sample", "lint:no-sleep"):
        assert name in scripts, name
    if lang == "javascript":
        assert not any(p.endswith(".ts") for p in files), "a JavaScript project must not contain TypeScript files"


def test_java_package_becomes_folders():
    files = _files("selenium", "java", "maven", java_package="com.acme.qa")
    assert "src/main/java/com/acme/qa/config/Config.java" in files
    assert "src/test/java/com/acme/qa/tests/sampleshop/ShoppingTest.java" in files
    assert "pom.xml" in files and "build.gradle" not in files


def test_only_the_chosen_build_file():
    files = _files("playwright", "java", "gradle")
    assert "build.gradle" in files and "pom.xml" not in files
    files = _files("selenium", "python", "poetry")
    assert "pyproject.toml" in files and "requirements.txt" not in files


def test_zip_has_one_top_folder():
    name, data = build_zip({"tool": "playwright", "language": "typescript", "build_tool": "npm",
                            "project_name": "shop-tests", "ci": ["github"]})
    assert name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        tops = {n.split("/", 1)[0] for n in archive.namelist()}
    assert tops == {"shop-tests"}


@pytest.mark.parametrize("bad", [
    {"tool": "cypress", "language": "java"},
    {"tool": "nope", "language": "python"},
])
def test_bad_choices_are_refused_clearly(bad):
    with pytest.raises(ValueError):
        BuildOptions(**bad).normalised()


@pytest.mark.parametrize("tool,lang,build_tool", STACKS)
def test_every_framework_has_a_guide_with_flow_and_utilities(tool, lang, build_tool):
    guide = _files(tool, lang, build_tool)["FRAMEWORK_GUIDE.md"]
    for heading in ("How a test runs", "What goes where", "Utilities: which one to use for what", "Settings",
                    "Adding a test", "When a test fails"):
        assert heading in guide, heading
    rows = [r for r in guide.splitlines() if r.startswith("| `") and "(" in r.split("|")[1]]
    assert len(rows) > 40, "utility functions missing from the guide"
    assert not [r for r in rows if r.rstrip().endswith("|  |")], "a utility has no description"


@pytest.mark.parametrize("tool,lang,build_tool", STACKS)
def test_without_the_sample_no_sample_files_or_settings_remain(tool, lang, build_tool):
    files = _files(tool, lang, build_tool, include_sample=False)
    leftovers = [p for p in files if any(k in p.lower() for k in ("sample-shop", "sample_shop", "sampleshop"))]
    assert not leftovers, leftovers
    for path, code in files.items():
        if path.startswith("environments/") or path.startswith("cypress.config") or path == "package.json":
            assert "SAMPLE_" not in code and "test:sample" not in code, path
    assert "your generated tests" in files["README.md"]
    assert "FRAMEWORK_GUIDE.md" in files


def test_wrong_build_tool_falls_back_to_the_default():
    options = BuildOptions(tool="playwright", language="python", build_tool="maven").normalised()
    assert options.build_tool == "pip"


# ------------------------------------------------------------------ API and custom mode

def _wait(client, job_id, limit=200):
    import time

    for _ in range(limit):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_api_options_preview_and_download():
    from fastapi.testclient import TestClient

    from specpilot.main import app

    with TestClient(app) as c:
        opts = c.get("/api/framework-builder/options").json()
        assert "playwright" in opts["tools"] and opts["runners"]
        body = {"tool": "selenium", "language": "python", "project_name": "my-tests", "ci": ["github"]}
        prev = c.post("/api/framework-builder/preview", json=body).json()
        assert "tests/sample_shop/test_shopping.py" in prev["files"] and prev["stack"]
        one = c.get("/api/framework-builder/preview-file", params={"path": "README.md", "tool": "selenium", "language": "python"}).json()
        assert "Start here" in one["content"]
        res = c.post("/api/framework-builder/download", json=body)
        assert res.status_code == 200 and res.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
            assert "my-tests/conftest.py" in archive.namelist()
        assert c.post("/api/framework-builder/preview", json={"tool": "cypress", "language": "java"}).status_code == 400


def test_custom_mode_without_ai_returns_the_standard_framework():
    from fastapi.testclient import TestClient

    from specpilot.main import app

    with TestClient(app) as c:
        assert c.post("/api/framework-builder/custom", json={"instructions": "short"}).status_code == 400
        job_id = c.post("/api/framework-builder/custom", json={
            "tool": "playwright", "language": "typescript", "project_name": "custom-one",
            "instructions": "Put page objects under src/screens and add a folder for API tests."}).json()["job_id"]
        job = _wait(c, job_id)
        assert job["status"] == "done", job
        assert not job["result"]["used_ai"] and "standard framework" in job["result"]["summary"]
        zip_res = c.get(job["result"]["download"])
        assert zip_res.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_res.content)) as archive:
            assert "custom-one/playwright.config.ts" in archive.namelist()


class _FakeAI:
    def __init__(self, answer):
        self.answer = answer

    def is_offline(self, task):
        return False

    def complete_json(self, task, system, prompt, offline, max_tokens=0):
        assert "Put pages under screens" in prompt and "README.md" in prompt
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_custom_mode_applies_safe_changes_and_skips_broken_ones():
    from specpilot.framework_builder.custom import build_custom

    plan = {
        "summary": "Pages moved to screens.",
        "move": [{"from": "src/pages", "to": "src/screens"}, {"from": "../etc", "to": "x"}],
        "write": [
            {"path": "tests/api/health.spec.ts", "content": "import { test } from '@playwright/test';\ntest('ok', async () => {});\n"},
            {"path": "package.json", "content": "{ not json"},
            {"path": "/etc/passwd", "content": "x"},
            {"path": "src/config/secret.ts", "content": "export const password = 'SuperSecret123';\n"},
        ],
        "delete": ["STANDARDS.md"],
    }
    result = build_custom({"tool": "playwright", "language": "typescript"}, "Put pages under screens", _FakeAI(plan))
    files = result.files
    assert result.used_ai and result.summary == "Pages moved to screens."
    assert "src/screens/login-page.ts" in files and "src/pages/login-page.ts" not in files
    assert "tests/api/health.spec.ts" in files
    assert files["package.json"].startswith("{") and '"scripts"' in files["package.json"]
    assert "src/config/secret.ts" not in files and "STANDARDS.md" not in files
    notes = " ".join(result.notes)
    assert "package.json" in notes and "password" in notes and "unsafe" in notes


def test_custom_mode_survives_a_broken_ai():
    from specpilot.framework_builder.custom import build_custom

    result = build_custom({"tool": "selenium", "language": "java"}, "Put pages under screens", _FakeAI(RuntimeError("model timed out")))
    assert not result.used_ai and "standard framework" in result.summary
    assert any("model timed out" in n for n in result.notes)
    assert any(p.endswith("ShoppingTest.java") for p in result.files)
