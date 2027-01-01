"""Framework analysis agent (plan section 7.7).

Reads a QA automation repo and builds a framework profile: language, build
tool, runner, folder structure, naming rules, locator strategy, wait helpers,
assertion style, base classes, utilities and reporting. All code generation
follows this profile.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from ..ingestion.code_index import walk

DEP_HINTS = {
    "tool": [("cypress", "cypress"), ("@playwright/test", "playwright"), ("com.microsoft.playwright", "playwright"), ("playwright", "playwright"), ("selenium", "selenium"), ("webdriverio", "selenium")],
    "runner": [("testng", "testng"), ("junit-jupiter", "junit5"), ("junit.jupiter", "junit5"), ("@playwright/test", "playwright-test"), ("cypress", "cypress"), ("pytest", "pytest"), ("jest", "jest"), ("mocha", "mocha")],
    "api": [("rest-assured", "rest-assured"), ("io.rest-assured", "rest-assured"), ("supertest", "supertest"), ("axios", "axios"), ("httpx", "httpx"), ("requests", "requests"), ("java.net.http", "java-httpclient")],
    "reporting": [("allure", "Allure"), ("extentreports", "Extent Reports"), ("extent", "Extent Reports"), ("mochawesome", "Mochawesome"), ("pytest-html", "pytest-html"), ("reportportal", "ReportPortal"), ("cucumber", "Cucumber reports")],
    "bdd": [("cucumber", "Cucumber"), ("pytest-bdd", "pytest-bdd"), ("behave", "behave"), ("specflow", "SpecFlow")],
}
LOCATOR_PATTERNS = {
    "data-testid": r"data-test(id)?|getByTestId|get_by_test_id|data-qa|data-cy",
    "id": r"By\.id\(|By\.ID|#[a-zA-Z][\w-]+['\"]|@FindBy\(\s*id",
    "css": r"By\.cssSelector|By\.CSS_SELECTOR|By\.css\(|@FindBy\(\s*css|\.locator\(['\"][.#\[]",
    "xpath": r"By\.xpath|By\.XPATH|@FindBy\(\s*xpath|xpath=|//\w+\[",
    "role": r"getByRole|get_by_role|findByRole",
    "label": r"getByLabel|get_by_label|findByLabelText",
    "name": r"By\.name\(|By\.NAME|@FindBy\(\s*name",
}
WAIT_PATTERNS = r"(WebDriverWait|ExpectedConditions|FluentWait|waitFor\w*|wait_for_\w+|waitUntil|wait_until|cy\.wait|implicitlyWait|expect\([^)]*\)\.toBeVisible|toBeVisible)"
ASSERT_STYLES = {
    "AssertJ assertThat": r"assertThat\(",
    "TestNG Assert": r"Assert\.assert\w+\(",
    "JUnit Assertions": r"Assertions\.assert\w+\(|assertEquals\(",
    "Playwright expect": r"expect\(.*\)\.to(Have|Be)\w+",
    "Jest/Chai expect": r"expect\(.*\)\.(to\.|toBe|toEqual)",
    "Cypress should": r"\.should\(",
    "pytest assert": r"^\s*assert\s",
    "Hamcrest": r"MatcherAssert|is\(equalTo",
}


def _read(p: Path, limit: int = 400_000) -> str:
    try:
        if p.stat().st_size > limit:
            return ""
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def analyse(root: Path) -> dict:
    files = list(walk(root))
    rels = [r for _, r in files]
    ext = Counter(Path(r).suffix.lower() for r in rels)
    lang_counts = {"java": ext[".java"], "python": ext[".py"], "typescript": ext[".ts"] + ext[".tsx"], "javascript": ext[".js"] + ext[".jsx"], "csharp": ext[".cs"], "kotlin": ext[".kt"]}
    language = max(lang_counts, key=lang_counts.get) if any(lang_counts.values()) else ""
    names = {Path(r).name for r in rels}
    build = ""
    if "pom.xml" in names:
        build = "maven"
    elif any(n.startswith("build.gradle") for n in names):
        build = "gradle"
    elif "pnpm-lock.yaml" in names:
        build = "pnpm"
    elif "yarn.lock" in names:
        build = "yarn"
    elif "package.json" in names:
        build = "npm"
    elif "poetry.lock" in names or ("pyproject.toml" in names and "poetry" in _read(root / "pyproject.toml")):
        build = "poetry"
    elif "requirements.txt" in names or "pyproject.toml" in names or "setup.py" in names:
        build = "pip"
    dep_text = ""
    for p, rel in files:
        if p.name in ("pom.xml", "package.json", "requirements.txt", "pyproject.toml", "build.gradle", "build.gradle.kts", "Pipfile", "setup.py") or p.suffix == ".csproj":
            dep_text += "\n" + _read(p).lower()
    found = {k: "" for k in DEP_HINTS}
    for key, hints in DEP_HINTS.items():
        for needle, value in hints:
            if needle in dep_text:
                found[key] = value
                break
    if found["tool"] == "playwright" and language in ("javascript", "typescript") and not found["runner"]:
        found["runner"] = "playwright-test"
    if found["tool"] == "playwright" and found["api"] in ("", "axios") and language in ("javascript", "typescript", "python", "java"):
        found["api"] = found["api"] or "playwright-request"
    if found["tool"] == "cypress":
        found["runner"] = "cypress"
        found["api"] = found["api"] or "cy-request"

    code_files = [(p, r) for p, r in files if Path(r).suffix.lower() in (".java", ".py", ".ts", ".js", ".cs", ".kt", ".tsx")]
    locators: Counter = Counter()
    asserts: Counter = Counter()
    waits: Counter = Counter()
    base_classes: list[dict] = []
    page_objects: list[str] = []
    tests: list[str] = []
    utilities: list[dict] = []
    data_providers: list[str] = []
    class_suffix: Counter = Counter()
    method_case: Counter = Counter()
    packages: Counter = Counter()
    for p, rel in code_files:
        src = _read(p)
        if not src:
            continue
        for k, pat in LOCATOR_PATTERNS.items():
            locators[k] += len(re.findall(pat, src))
        for k, pat in ASSERT_STYLES.items():
            n = len(re.findall(pat, src, re.M))
            if n:
                asserts[k] += n
        for m in re.findall(WAIT_PATTERNS, src):
            waits[m if isinstance(m, str) else m[0]] += 1
        low = rel.lower()
        for m in re.finditer(r"(?:abstract\s+)?class\s+(\w+)(?:\s*(?:extends|:|\()\s*(\w+))?", src):
            cname, parent = m.group(1), m.group(2) or ""
            if re.match(r"(?i)base|abstract|common", cname):
                methods = re.findall(r"(?:public|protected|def|async)\s+(?:[\w<>\[\]]+\s+)?(\w+)\s*\(", src)
                base_classes.append({"name": cname, "path": rel, "extends": parent, "methods": sorted(set(methods))[:40]})
            if re.search(r"(?i)page$|screen$|component$", cname) or "/pages/" in low or "pageobject" in low:
                page_objects.append(rel)
                suffix = re.search(r"(Page|Screen|Component|PO)$", cname)
                if suffix:
                    class_suffix[suffix.group(1)] += 1
            if re.search(r"(?i)util|helper|support|common|factory|manager|reader|generator", cname) or re.search(r"(?i)/(utils?|helpers?|support|common)/", low):
                methods = re.findall(r"(?:public|static|def|export\s+function|function)\s+(?:[\w<>\[\]]+\s+)?(\w+)\s*\(", src)
                utilities.append({"name": cname, "path": rel, "methods": sorted(set(methods))[:40]})
        if Path(rel).name not in ("conftest.py", "__init__.py") and re.search(r"(?i)(test|spec)s?[/\\.]|_test\.py$|test_\w+\.py$|\.cy\.[jt]s$|\.spec\.[jt]s$|Test\.java$|Tests?\.cs$", rel):
            tests.append(rel)
        if re.search(r"@DataProvider|@pytest\.mark\.parametrize|@ParameterizedTest|test\.each|\.forEach\(", src):
            data_providers.append(rel)
        for m in re.findall(r"(?:public|private|protected)\s+[\w<>]+\s+(\w+)\s*\(|def\s+(\w+)\s*\(|async\s+(\w+)\s*\(", src):
            name = next((x for x in m if x), "")
            if name:
                method_case["snake_case" if "_" in name else "camelCase"] += 1
        pm = re.search(r"^package\s+([\w.]+);", src, re.M)
        if pm:
            packages[pm.group(1).rsplit(".", 1)[0]] += 1
    dirs = Counter("/".join(r.split("/")[:-1]) for r in rels if "/" in r)
    page_dir = Counter("/".join(r.split("/")[:-1]) for r in page_objects).most_common(1)
    test_dir = Counter("/".join(r.split("/")[:-1]) for r in tests).most_common(1)
    config_files = [r for r in rels if re.search(r"(?i)(config|\.env|properties|settings|playwright\.config|cypress\.config|testng\.xml|pytest\.ini|conftest\.py|jest\.config|\.mocharc)", Path(r).name)][:30]
    test_data_files = [r for r in rels if re.search(r"(?i)(testdata|test-data|fixtures|data)/", r) and Path(r).suffix.lower() in (".json", ".csv", ".xlsx", ".yaml", ".yml", ".properties")][:30]
    tool = found["tool"]
    profile = {
        "source": "repo",
        "app_type": "",
        "tool": tool,
        "language": language,
        "build_tool": build,
        "runner": found["runner"],
        "api_library": found["api"],
        "reporting": found["reporting"],
        "bdd": found["bdd"],
        "locator_strategy": [k for k, v in locators.most_common() if v][:3] or ["data-testid", "id", "css"],
        "page_factory": bool(re.search(r"@FindBy", "".join(_read(p)[:20000] for p, _ in code_files[:200]))),
        "wait_helpers": [k for k, _ in waits.most_common(5)],
        "assertion_style": asserts.most_common(1)[0][0] if asserts else "",
        "naming": {"page_suffix": class_suffix.most_common(1)[0][0] if class_suffix else "Page", "method_case": method_case.most_common(1)[0][0] if method_case else ("snake_case" if language == "python" else "camelCase")},
        "base_package": packages.most_common(1)[0][0] if packages else "",
        "folders": {"page_objects": page_dir[0][0] if page_dir else "", "tests": test_dir[0][0] if test_dir else "", "top": [d for d, _ in dirs.most_common(12)]},
        "base_classes": base_classes[:20],
        "utilities": utilities[:40],
        "page_objects": page_objects[:100],
        "tests": tests[:100],
        "data_providers": data_providers[:30],
        "config_files": config_files,
        "test_data_files": test_data_files,
        "file_count": len(rels),
    }
    return profile


def summary(profile: dict) -> str:
    keys = ["tool", "language", "build_tool", "runner", "api_library", "locator_strategy", "assertion_style", "wait_helpers", "naming", "base_package", "folders"]
    return json.dumps({k: profile.get(k) for k in keys}, indent=1)
