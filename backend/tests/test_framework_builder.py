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


def test_wrong_build_tool_falls_back_to_the_default():
    options = BuildOptions(tool="playwright", language="python", build_tool="maven").normalised()
    assert options.build_tool == "pip"
