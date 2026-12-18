"""Builds a standard framework from the stored templates.

Each stack (tool plus language) is a list of template layers. Later layers
replace files of earlier ones. Files that depend on the user's choices (build
file, environments, CI, README) are written here.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from ..generators.codegen import GenFile
from . import ci, docs

TEMPLATES = Path(__file__).parent / "templates"

# Library and image versions. Change them here to move every new framework.
V = {
    "playwright_npm": "1.66.1", "playwright_py": "1.66.0", "playwright_java": "1.66.0",
    "selenium_npm": "4.55.0", "selenium_py": "4.55.0", "selenium_java": "4.55.0",
    "cypress": "16.6.0", "cypress_grep": "7.0.0", "typescript": "5.9.3", "types_node": "22.15.0",
    "mocha": "11.8.0", "types_mocha": "10.0.10", "tsx": "4.23.16",
    "exceljs": "4.4.0", "yaml": "2.9.1", "pdf_parse": "1.1.4",
    "pytest": "9.2.0", "rerun": "16.7", "xdist": "3.9.0", "openpyxl": "3.1.5", "pyyaml": "6.0.5", "pypdf": "7.4.1",
    "testng": "7.12.0", "jackson": "2.23.1", "poi": "5.4.1", "pdfbox": "3.0.8", "commons_csv": "1.14.1", "slf4j": "2.0.17",
}
IMAGES = {
    "playwright-node": f"mcr.microsoft.com/playwright:v{V['playwright_npm']}-noble",
    "playwright-python": f"mcr.microsoft.com/playwright/python:v{V['playwright_py']}-noble",
    "playwright-java": f"mcr.microsoft.com/playwright/java:v{V['playwright_java']}-noble",
    "cypress": "cypress/browsers:22.21.0",
    "node": "node:22-bookworm",
    "python": "python:3.12-slim",
    "maven": "maven:3.9-eclipse-temurin-21",
    "gradle": "gradle:8.14-jdk21",
    "selenium": f"selenium/standalone-chrome:{V['selenium_java']}",
}

OPTIONS = {
    "tools": {
        "playwright": {"label": "Playwright", "languages": ["typescript", "javascript", "python", "java"]},
        "selenium": {"label": "Selenium", "languages": ["java", "python", "typescript", "javascript"]},
        "cypress": {"label": "Cypress", "languages": ["typescript", "javascript"]},
    },
    "languages": {
        "typescript": {"label": "TypeScript", "build": ["npm", "yarn", "pnpm"]},
        "javascript": {"label": "JavaScript", "build": ["npm", "yarn", "pnpm"]},
        "python": {"label": "Python", "build": ["pip", "poetry"]},
        "java": {"label": "Java", "build": ["maven", "gradle"]},
    },
    "runners": {
        ("playwright", "typescript"): "Playwright Test", ("playwright", "javascript"): "Playwright Test",
        ("playwright", "python"): "pytest", ("playwright", "java"): "TestNG",
        ("selenium", "java"): "TestNG", ("selenium", "python"): "pytest",
        ("selenium", "typescript"): "Mocha", ("selenium", "javascript"): "Mocha",
        ("cypress", "typescript"): "Cypress", ("cypress", "javascript"): "Cypress",
    },
    "ci": {
        "github": "GitHub Actions", "gitlab": "GitLab CI", "azure": "Azure Pipelines",
        "jenkins": "Jenkins", "bitbucket": "Bitbucket Pipelines",
    },
    "browsers": {
        "playwright": ["chromium", "chrome", "edge", "firefox", "webkit"],
        "selenium": ["chrome", "edge", "firefox", "safari"],
        "cypress": ["chrome", "edge", "firefox", "electron"],
    },
}

STACK_LAYERS = {
    ("playwright", "typescript"): ["ts-common", "playwright-typescript"],
    ("playwright", "javascript"): ["js/ts-common", "js/playwright-typescript"],
    ("selenium", "typescript"): ["ts-common", "selenium-typescript"],
    ("selenium", "javascript"): ["js/ts-common", "js/selenium-typescript"],
    ("cypress", "typescript"): ["ts-common", "cypress-typescript"],
    ("cypress", "javascript"): ["js/ts-common", "js/cypress-typescript"],
    ("playwright", "python"): ["python-common", "playwright-python"],
    ("selenium", "python"): ["python-common", "selenium-python"],
    ("playwright", "java"): ["java-common", "playwright-java"],
    ("selenium", "java"): ["java-common", "selenium-java"],
}

# Where the report template goes, relative to the project root.
REPORT_SHELL_PATH = {"typescript": "src/reporting/report-shell.html", "javascript": "src/reporting/report-shell.html",
                     "python": "framework/reporting/report_shell.html", "java": "src/main/resources/report-shell.html"}


@dataclass
class BuildOptions:
    tool: str = "playwright"
    language: str = "typescript"
    build_tool: str = ""
    project_name: str = "ui-automation"
    base_url: str = "https://example.com/"
    browser: str = ""
    ci: list[str] = field(default_factory=lambda: list(OPTIONS["ci"]))
    java_package: str = "com.company.automation"
    pages_job: bool = False
    #: The sample tests on the public practice shop. Off for project frameworks, whose own generated tests are the examples.
    include_sample: bool = True
    #: Extra packages the project needs, name to version. Java names are "group:artifact".
    extra_dependencies: dict[str, str] = field(default_factory=dict)

    def normalised(self) -> "BuildOptions":
        tool = (self.tool or "playwright").lower()
        lang = (self.language or "typescript").lower()
        if tool not in OPTIONS["tools"]:
            raise ValueError(f"Choose a tool: {', '.join(t['label'] for t in OPTIONS['tools'].values())}.")
        if lang not in OPTIONS["tools"][tool]["languages"]:
            names = ", ".join(OPTIONS["languages"][x]["label"] for x in OPTIONS["tools"][tool]["languages"])
            raise ValueError(f"{OPTIONS['tools'][tool]['label']} works with {names}.")
        builds = OPTIONS["languages"][lang]["build"]
        build = self.build_tool if self.build_tool in builds else builds[0]
        name = re.sub(r"[^a-z0-9-]+", "-", (self.project_name or "ui-automation").lower()).strip("-") or "ui-automation"
        pkg = self.java_package if re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", self.java_package or "") else "com.company.automation"
        browsers = OPTIONS["browsers"][tool]
        browser = self.browser if self.browser in browsers else browsers[0]
        url = (self.base_url or "https://example.com/").strip()
        if not re.match(r"^https?://", url):
            url = "https://" + url
        if not url.endswith("/"):
            url += "/"
        ci_list = [c for c in (self.ci or []) if c in OPTIONS["ci"]]
        return BuildOptions(tool, lang, build, name, url, browser, ci_list, pkg, bool(self.pages_job), bool(self.include_sample), {str(k): str(v) for k, v in (self.extra_dependencies or {}).items()})


def stack_label(o: BuildOptions) -> str:
    return f"{OPTIONS['tools'][o.tool]['label']} with {OPTIONS['languages'][o.language]['label']}"


def _substitute(text: str, o: BuildOptions) -> str:
    return (text.replace("__PROJECT_NAME__", o.project_name)
            .replace("__BASE_URL__", o.base_url)
            .replace("__PKG__", o.java_package)
            .replace("__BROWSER__", o.browser)
            .replace("__TOOL__", OPTIONS["tools"][o.tool]["label"]))


def _layer_files(layer: str, o: BuildOptions) -> dict[str, str]:
    root = TEMPLATES / layer
    out: dict[str, str] = {}
    if not root.exists():
        raise ValueError(f"Template {layer} is missing from this build of AutoQA Studio.")
    for f in sorted(root.rglob("*")):
        if f.is_dir() or "__pycache__" in f.parts or f.name == ".DS_Store":
            continue
        rel = f.relative_to(root).as_posix().replace("__PKG_PATH__", o.java_package.replace(".", "/"))
        out[rel] = _substitute(f.read_text(encoding="utf-8"), o)
    return out


def build(options: BuildOptions | dict) -> list[GenFile]:
    """All files of a standard framework for the chosen tool and language."""
    o = (BuildOptions(**options) if isinstance(options, dict) else options).normalised()
    files: dict[str, str] = {}
    for layer in STACK_LAYERS[(o.tool, o.language)]:
        files.update(_layer_files(layer, o))
    files[REPORT_SHELL_PATH[o.language]] = (TEMPLATES / "shared" / "report-shell.html").read_text(encoding="utf-8")
    files.update(_generated(o))
    files.update(ci.ci_files(o))
    if not o.include_sample:
        files = _without_sample(files)
    from .guide import guide

    files["FRAMEWORK_GUIDE.md"] = guide(o, files)
    return [GenFile(path, code) for path, code in sorted(files.items())]


SAMPLE_PARTS = ("sample-shop", "sample_shop", "sampleshop")


def _without_sample(files: dict[str, str]) -> dict[str, str]:
    """Removes the sample shop tests and every setting that only they use."""
    out: dict[str, str] = {}
    for path, code in files.items():
        if any(part in path for part in SAMPLE_PARTS):
            continue
        if path.startswith("environments/") or path.startswith("cypress.config."):
            keep = []
            for line in code.splitlines():
                if "SAMPLE_" in line or "Sample only" in line or "sample-shop" in line or "sample tests in the sample-shop" in line \
                        or "published practice account" in line or "together with the sample-shop folders" in line:
                    continue
                keep.append(line)
            code = "\n".join(keep).rstrip("\n") + "\n"
            if path.startswith("cypress.config.") and "readCsv(" not in code:
                code = re.sub(r"^(import \{ readCsv \} from '\./src/utils/files/csv-utils';|const \{ readCsv \} = require\('\./src/utils/files/csv-utils'\);)\n", "", code, flags=re.M)
        if path == "package.json":
            data = json.loads(code)
            data.get("scripts", {}).pop("test:sample", None)
            code = json.dumps(data, indent=2) + "\n"
        if path == "pytest.ini":
            code = "\n".join(ln for ln in code.splitlines() if not ln.strip().startswith("sample:")) + "\n"
        out[path] = code
    return out


def build_zip(options: BuildOptions | dict, files: list[GenFile] | None = None) -> tuple[str, bytes]:
    o = (BuildOptions(**options) if isinstance(options, dict) else options).normalised()
    files = files if files is not None else build(o)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            info = zipfile.ZipInfo(f"{o.project_name}/{f.path}", date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (0o755 if f.path.endswith((".sh", "gradlew", "mvnw")) else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.code)
    return f"{o.project_name}.zip", buf.getvalue()


# --------------------------------------------------------------------------- generated files


ENV_KEYS = """# Settings for this environment. Values here are shared with the team.
# Secrets (passwords, tokens) never go here. Put them in .env or in CI secrets.
BASE_URL={url}
BROWSER={browser}
HEADLESS=true
TIMEOUT_MS=30000

# The sample tests in the sample-shop folders run against a public practice shop.
# testuser / Test@123 is the shop's published practice account, not a secret.
# Remove these three lines together with the sample-shop folders when you no longer need them.
SAMPLE_APP_URL=https://automation-practice-lab.onrender.com/e2e-shop/
SAMPLE_USERNAME=testuser
SAMPLE_PASSWORD=Test@123
"""

ENV_EXAMPLE = """# Copy this file to .env for local secrets. .env is never committed.
# In CI, add the same names as secret variables.
TEST_USERNAME=
TEST_PASSWORD=

# Optional overrides
# ENV=qa                 picks environments/qa.env
# BROWSER={browser}
# HEADLESS=false         watch the browser
# GRID_URL=              remote grid or Playwright server
# RETRIES=0              CI uses 1, local runs use 0
# WORKERS=4
# REPORT_SINGLE_FILE=true  put screenshots inside report.html
"""

GITIGNORE = """.env
reports/
downloads/
test-results/
node_modules/
cypress/screenshots/
cypress/videos/
cypress/downloads/
__pycache__/
.pytest_cache/
.venv/
target/
build/
.gradle/
.idea/
.vscode/
*.log
"""


def _generated(o: BuildOptions) -> dict[str, str]:
    out: dict[str, str] = {
        ".gitignore": GITIGNORE,
        ".env.example": ENV_EXAMPLE.format(browser=o.browser),
        "test-data/users.json": json.dumps({"standardUser": {"usernameEnv": "TEST_USERNAME", "passwordEnv": "TEST_PASSWORD"},
                                            "newCustomer": {"firstName": "Asha", "lastName": "Rao", "city": "Pune"}}, indent=2) + "\n",
        "test-data/sample-shop-products.csv": "id,name,price\n104,Classic Cotton T-Shirt,15.99\n108,Steel Water Bottle,18.00\n",
        "README.md": docs.readme(o),
        "STANDARDS.md": docs.standards(o),
    }
    for env in ("dev", "qa", "staging"):
        out[f"environments/{env}.env"] = ENV_KEYS.format(url=o.base_url, browser=o.browser)
    if o.language in ("typescript", "javascript"):
        out.update(_node_files(o))
    elif o.language == "python":
        out.update(_python_files(o))
    else:
        out.update(_java_files(o))
    return out


def _node_files(o: BuildOptions) -> dict[str, str]:
    ts = o.language == "typescript"
    deps = {"exceljs": V["exceljs"], "yaml": V["yaml"], "pdf-parse": V["pdf_parse"]}
    dev = {"@types/node": V["types_node"]}
    if ts:
        dev["typescript"] = V["typescript"]
    if o.tool == "playwright":
        dev["@playwright/test"] = V["playwright_npm"]
        scripts = {"test": "playwright test", "test:smoke": "playwright test --grep @smoke", "test:regression": "playwright test --grep @regression", "test:sample": "playwright test --grep @sample",
                   "test:headed": "playwright test --headed", "test:all-browsers": "cross-env BROWSER=all playwright test", "install:browsers": "playwright install --with-deps"}
        dev["cross-env"] = "10.1.0"
    elif o.tool == "cypress":
        dev["cypress"] = V["cypress"]
        dev["@cypress/grep"] = V["cypress_grep"]
        scripts = {"test": "cypress run", "test:smoke": "cypress run --expose grep=@smoke", "test:regression": "cypress run --expose grep=@regression", "test:sample": "cypress run --expose grep=@sample",
                   "test:headed": "cypress run --headed", "open": "cypress open"}
    else:
        dev["mocha"] = V["mocha"]
        deps["selenium-webdriver"] = V["selenium_npm"]
        if ts:
            dev["tsx"] = V["tsx"]
            dev["@types/mocha"] = V["types_mocha"]
            dev["@types/selenium-webdriver"] = "4.35.7"
        scripts = {"test": "mocha", "test:smoke": "mocha --grep @smoke", "test:regression": "mocha --grep @regression", "test:sample": "mocha --grep @sample",
                   "test:headed": "cross-env HEADLESS=false mocha"}
        dev["cross-env"] = "10.1.0"
    if ts:
        scripts["typecheck"] = "tsc --noEmit"
    scripts["lint:no-sleep"] = "node scripts/check-no-sleep.js"
    deps.update(o.extra_dependencies)
    pkg = {"name": o.project_name, "version": "1.0.0", "private": True, "description": f"UI test automation with {stack_label(o)}",
           "scripts": scripts, "dependencies": deps, "devDependencies": dict(sorted(dev.items())),
           "engines": {"node": ">=20"}}
    if o.build_tool == "pnpm":
        pkg["packageManager"] = "pnpm@9.15.0"
    out = {"package.json": json.dumps(pkg, indent=2) + "\n", "scripts/check-no-sleep.js": NO_SLEEP_JS}
    if o.tool == "selenium":
        x = "ts" if ts else "js"
        out[".mocharc.js"] = f"""// Mocha settings. Retries are 1 in CI and 0 on your machine. RETRIES overrides both.
const retries = process.env.RETRIES !== undefined && process.env.RETRIES !== '' ? Number(process.env.RETRIES) : process.env.CI ? 1 : 0;

module.exports = {{
{"  require: ['tsx/cjs']," + chr(10) if ts else ""}  spec: ['tests/**/*.spec.{x}'],
  timeout: 120000,
  retries,
  reporter: './src/reporting/mocha-reporter.{x}',
}};
"""
    if ts:
        types = ["node"] + (["cypress"] if o.tool == "cypress" else ["mocha"] if o.tool == "selenium" else [])
        out["tsconfig.json"] = json.dumps({"compilerOptions": {"target": "ES2022", "module": "node16" if o.tool == "cypress" else "commonjs", "moduleResolution": "node16" if o.tool == "cypress" else "node", "strict": True,
                                                               "esModuleInterop": True, "skipLibCheck": True, "resolveJsonModule": True, "noEmit": True,
                                                               "types": types},
                                           "include": ["src", "tests", "cypress", "*.ts"]}, indent=2) + "\n"
    return out


NO_SLEEP_JS = """// Fails the build when a test waits a fixed time. Fixed sleeps make tests slow and flaky.
// Wait for an element, a URL or a response instead.
const fs = require('node:fs');
const path = require('node:path');

const banned = /waitForTimeout\\(|cy\\.wait\\(\\s*\\d|driver\\.sleep\\(|setTimeout\\(\\s*resolve/;
const roots = ['tests', 'cypress/e2e', 'src/pages', 'src/components'];
const hits = [];
function walk(dir) {
  if (!fs.existsSync(dir)) return;
  for (const name of fs.readdirSync(dir)) {
    const file = path.join(dir, name);
    if (fs.statSync(file).isDirectory()) walk(file);
    else if (/\\.(ts|js)$/.test(name)) {
      fs.readFileSync(file, 'utf8').split('\\n').forEach((line, i) => { if (banned.test(line)) hits.push(`${file}:${i + 1}: ${line.trim()}`); });
    }
  }
}
roots.forEach(walk);
if (hits.length) {
  console.error('Fixed waits found. Replace them with a wait for the element, URL or response:\\n' + hits.join('\\n'));
  process.exit(1);
}
console.log('No fixed waits found.');
"""


def _python_files(o: BuildOptions) -> dict[str, str]:
    reqs = [f"pytest=={V['pytest']}", f"pytest-rerunfailures=={V['rerun']}", f"pytest-xdist=={V['xdist']}",
            f"openpyxl=={V['openpyxl']}", f"PyYAML=={V['pyyaml']}", f"pypdf=={V['pypdf']}"]
    reqs.insert(0, f"playwright=={V['playwright_py']}" if o.tool == "playwright" else f"selenium=={V['selenium_py']}")
    reqs += [f"{name}=={version}" for name, version in o.extra_dependencies.items()]
    out = {"pytest.ini": PYTEST_INI, "scripts/check_no_sleep.py": NO_SLEEP_PY}
    if o.build_tool == "poetry":
        deps = "\n".join(f'{r.split("==")[0]} = "{r.split("==")[1]}"' for r in reqs)
        out["pyproject.toml"] = f"""[tool.poetry]
name = "{o.project_name}"
version = "1.0.0"
description = "UI test automation with {stack_label(o)}"
authors = ["QA team"]
package-mode = false

[tool.poetry.dependencies]
python = "^3.10"
{deps}

[build-system]
requires = ["poetry-core"]
build-backend = "poetry.core.masonry.api"
"""
    else:
        out["requirements.txt"] = "\n".join(reqs) + "\n"
    return out


PYTEST_INI = """[pytest]
testpaths = tests
pythonpath = .
addopts = -ra --strict-markers -p framework.reporting.pytest_plugin
markers =
    smoke: quick checks of the main paths
    regression: full checks
    sample: sample tests on the public practice shop (delete with tests/sample_shop)
"""

NO_SLEEP_PY = '''"""Fails the build when a test waits a fixed time. Wait for an element, a URL or a response instead."""
import pathlib
import re
import sys

BANNED = re.compile(r"time\\.sleep\\(|wait_for_timeout\\(")
hits = []
for root in ("tests", "framework/pages", "framework/components"):
    for file in pathlib.Path(root).rglob("*.py"):
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            if BANNED.search(line):
                hits.append(f"{file}:{number}: {line.strip()}")
if hits:
    print("Fixed waits found. Replace them with a wait for the element, URL or response:")
    print("\\n".join(hits))
    sys.exit(1)
print("No fixed waits found.")
'''


def _java_files(o: BuildOptions) -> dict[str, str]:
    deps = [
        ("com.microsoft.playwright", "playwright", V["playwright_java"]) if o.tool == "playwright" else ("org.seleniumhq.selenium", "selenium-java", V["selenium_java"]),
        ("org.testng", "testng", V["testng"]),
        ("com.fasterxml.jackson.core", "jackson-databind", V["jackson"]),
        ("com.fasterxml.jackson.dataformat", "jackson-dataformat-yaml", V["jackson"]),
        ("org.apache.poi", "poi-ooxml", V["poi"]),
        ("org.apache.pdfbox", "pdfbox", V["pdfbox"]),
        ("org.apache.commons", "commons-csv", V["commons_csv"]),
        ("org.slf4j", "slf4j-simple", V["slf4j"]),
    ]
    deps += [(*name.split(":", 1), version) for name, version in o.extra_dependencies.items() if ":" in name]
    out = {"scripts/check-no-sleep.sh": NO_SLEEP_SH}
    if o.build_tool == "gradle":
        lines = "\n".join(f"    implementation '{g}:{a}:{v}'" for g, a, v in deps)
        out["build.gradle"] = f"""plugins {{
    id 'java'
}}

group = '{o.java_package}'
version = '1.0.0'

java {{
    toolchain {{ languageVersion = JavaLanguageVersion.of(21) }}
}}

repositories {{
    mavenCentral()
}}

dependencies {{
{lines}
}}

test {{
    useTestNG() {{
        suites 'src/test/resources/testng.xml'
    }}
    // Pass settings such as -Denv=qa -Dbrowser=firefox to the tests.
    systemProperties System.getProperties().findAll {{ k, v -> k.toString() in ['env', 'browser', 'headless', 'baseUrl', 'gridUrl', 'retries', 'groups'] }}
    testLogging {{ events 'passed', 'skipped', 'failed'; exceptionFormat 'full' }}
    outputs.upToDateWhen {{ false }}
}}
"""
        if o.tool == "playwright":
            out["build.gradle"] += """
// Downloads the Playwright browsers and their system libraries: gradle installBrowsers
tasks.register('installBrowsers', JavaExec) {
    classpath = sourceSets.main.runtimeClasspath
    mainClass = 'com.microsoft.playwright.CLI'
    args 'install', '--with-deps', 'chromium'
}
"""
        out["settings.gradle"] = f"rootProject.name = '{o.project_name}'\n"
    else:
        dep_xml = "\n".join(f"""    <dependency>
      <groupId>{g}</groupId>
      <artifactId>{a}</artifactId>
      <version>{v}</version>
    </dependency>""" for g, a, v in deps)
        out["pom.xml"] = f"""<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>{o.java_package}</groupId>
  <artifactId>{o.project_name}</artifactId>
  <version>1.0.0</version>
  <name>{o.project_name}</name>
  <description>UI test automation with {stack_label(o)}</description>

  <properties>
    <maven.compiler.release>21</maven.compiler.release>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>

  <dependencies>
{dep_xml}
  </dependencies>

  <build>
    <plugins>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-surefire-plugin</artifactId>
        <version>3.5.4</version>
        <configuration>
          <suiteXmlFiles>
            <suiteXmlFile>src/test/resources/testng.xml</suiteXmlFile>
          </suiteXmlFiles>
          <trimStackTrace>false</trimStackTrace>
        </configuration>
      </plugin>
    </plugins>
  </build>
</project>
"""
    return out


NO_SLEEP_SH = """#!/usr/bin/env sh
# Fails the build when a test waits a fixed time. Wait for an element, a URL or a response instead.
if grep -rnE "Thread\\.sleep\\(|waitForTimeout\\(" src/test src/main/java/*/*/*/pages src/main/java/*/*/*/components 2>/dev/null; then
  echo "Fixed waits found. Replace them with a wait for the element, URL or response."
  exit 1
fi
echo "No fixed waits found."
"""
