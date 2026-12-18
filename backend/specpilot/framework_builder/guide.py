"""FRAMEWORK_GUIDE.md: what every utility is for, and how a test runs from start to report.

The utility catalogue is read from the files of the framework being built, so it always matches the code.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .builder import BuildOptions

# When to reach for each utility file, by topic. Keys match the file name without suffix and case.
WHEN = {
    "date": "Dates in test data or on screen: today, a date 30 days ahead, working days, age checks, formatting and parsing.",
    "math": "Money and numbers: totals, tax, discount, EMI, rounding the way the app rounds, comparing amounts.",
    "random": "Unique values so tests never clash: random numbers, strings, items from a list, unique ids.",
    "data": "Realistic test data: people, emails, phone numbers, postcodes, strong passwords, text of a given length.",
    "string": "Reading text from the screen: tidy spaces, read prices such as $1,299.50, pull numbers out of a sentence, mask secrets.",
    "log": "Timestamped log lines that show up in the run output.",
    "folder": "Create, clean and list folders, for example for downloads.",
    "json": "Read and write JSON test data.",
    "csv": "Read rows of test data from CSV for data-driven tests, and write CSV files.",
    "excel": "Read and write Excel sheets, for example test data kept by business users.",
    "yaml": "Read and write YAML files.",
    "pdf": "Read the text of a PDF, for example a downloaded invoice, to check what it says.",
    "txt": "Read and write plain text files.",
    "properties": "Read and write .properties files.",
}

FLOW = {
    "playwright-ts": [
        ("Start", "`npx playwright test` reads `playwright.config.{x}`."),
        ("Settings", "`src/config/config.{x}` reads environment variables, `.env` and `environments/<ENV>.env`, then the defaults."),
        ("Browser", "`src/browser/browser-factory.{x}` turns BROWSER into Playwright projects (chromium, firefox, webkit, edge, mobile)."),
        ("Fixtures", "`src/fixtures/test-fixtures.{x}` gives each test a fresh page and the page objects it asks for."),
        ("Test", "The test in `tests/<feature>/` calls page object methods and checks results with `expect`."),
        ("Page objects", "Classes in `src/pages/` hold locators and user actions. Shared parts live in `src/components/`."),
        ("Actions", "`src/actions/ui-actions.{x}` performs each click and fill as a named step, so the report reads like the test steps."),
        ("Utilities", "Tests and pages call `src/utils/` for data, dates, money, text and files."),
        ("Report", "`src/reporting/playwright-reporter.{x}` collects results, retries, screenshots, traces and videos, then writes `reports/`."),
    ],
    "selenium-node": [
        ("Start", "`npm test` runs Mocha with `.mocharc.js` (test files, timeout, retries, the report)."),
        ("Settings", "`src/config/config.{x}` reads environment variables, `.env` and `environments/<ENV>.env`, then the defaults."),
        ("Browser", "`useBrowser()` in `src/fixtures/test-hooks.{x}` starts a browser for each test with `src/browser/browser-factory.{x}`, and closes it after."),
        ("Test", "The test in `tests/<feature>/` creates page objects with the driver and checks results with `assert`."),
        ("Page objects", "Classes in `src/pages/` hold locators and user actions. Shared parts live in `src/components/`."),
        ("Actions", "`src/actions/ui-actions.{x}` waits for each element before it acts. There are no fixed sleeps."),
        ("Utilities", "Tests and pages call `src/utils/` for data, dates, money, text and files."),
        ("On failure", "The hook saves a screenshot and the page address of the failed attempt."),
        ("Report", "`src/reporting/mocha-reporter.{x}` writes `reports/report.html`, `reports/results.json` and `reports/junit.xml`."),
    ],
    "cypress": [
        ("Start", "`npx cypress run` reads `cypress.config.{x}`."),
        ("Settings", "`src/config/config.{x}` reads environment variables, `.env` and `environments/<ENV>.env`. Secrets go to tests through `env` (read with `cy.env`), other values through `expose`."),
        ("Browser", "`src/browser/browser-factory.{x}` sets the browser launch options."),
        ("Support", "`cypress/support/e2e.{x}` loads the custom commands in `cypress/support/commands.{x}` before every spec."),
        ("Test", "The spec in `cypress/e2e/<feature>/` calls page object methods and checks results with `should`."),
        ("Page objects", "Classes in `src/pages/` hold selectors and user actions. Shared parts live in `src/components/`."),
        ("Actions", "`src/actions/ui-actions.{x}` wraps Cypress commands and logs a readable step for each one."),
        ("Utilities", "Specs call `src/utils/` in the browser. File utilities run in Node through `cy.task` (`src/reporting/file-tasks.{x}`)."),
        ("Report", "After the run, `src/reporting/cypress-reporter.{x}` writes `reports/report.html`, `reports/results.json` and `reports/junit.xml`."),
    ],
    "python": [
        ("Start", "`pytest` reads `pytest.ini`, which loads the report plugin `framework/reporting/pytest_plugin.py`."),
        ("Settings", "`framework/config/config.py` reads environment variables, `.env` and `environments/<ENV>.env`, then the defaults."),
        ("Browser", "`conftest.py` starts the browser with `framework/browser/browser_factory.py` and gives each test what it asks for."),
        ("Test", "The test in `tests/<feature>/` asks for fixtures by name and checks results with `assert` or `expect`."),
        ("Page objects", "Classes in `framework/pages/` hold locators and user actions. Shared parts live in `framework/components/`."),
        ("Actions", "`framework/actions/ui_actions.py` performs each action with the right waits."),
        ("Utilities", "Tests and pages import from `framework/utils/` for data, dates, money, text and files."),
        ("On failure", "The fixture saves a screenshot (and a trace for Playwright) of the failed attempt."),
        ("Report", "The plugin writes `reports/report.html`, `reports/results.json` and `reports/junit.xml`."),
    ],
    "java": [
        ("Start", "`mvn test` or `gradle test` runs TestNG with `src/test/resources/testng.xml` (classes, listeners, parallel threads)."),
        ("Settings", "`config/Config.java` reads -D options, environment variables, `.env` and `environments/<env>.env`."),
        ("Browser", "`base/BaseTest.java` starts a browser for each test through the browser manager and `browser/BrowserFactory.java`, one per thread."),
        ("Test", "The test class in `tests/<feature>/` extends BaseTest, creates page objects and checks results with asserts."),
        ("Page objects", "Classes in `pages/` hold locators and user actions. Shared parts live in `components/`."),
        ("Actions", "`actions/ElementActions.java` and `actions/BrowserActions.java` perform each action with waits and record it as a report step."),
        ("Utilities", "Tests and pages call `utils/` for data, dates, money, text and files."),
        ("Retries", "`reporting/RetryAnalyzer.java` retries a failed test once in CI. A test that fails and then passes is reported as Flaky."),
        ("Report", "`reporting/ReportListener.java` writes `reports/report.html`, `reports/results.json` and `reports/junit.xml`."),
    ],
}

_TS_FN = re.compile(r"^(?:export )?(?:async )?function (?P<name>\w+)(?:<[^>]*>)?\((?P<args>[^)]*)\)", re.M)
_PY_FN = re.compile(r'^def (?P<name>[a-z]\w*)\((?P<args>[^)]*)\)[^:]*:\n(?:\s+"""(?P<doc>[^\n]*))?', re.M)
_JAVA_FN = re.compile(r"^\s*public static (?:<[^>]+> )?[\w<>\[\], ?.]+ (?P<name>\w+)\((?P<args>[^)]*)\)", re.M)
_DOC_BEFORE = re.compile(r"/\*\*((?:(?!\*/)[\s\S])*)\*/\s*(?:@\w+(?:\([^)]*\))?\s*)*$")

# Plain descriptions for helpers whose names say it all, so the guide never shows an empty row.
_HINTS = {
    "firstname": "A realistic first name.",
    "lastname": "A realistic last name.",
    "person": "A full person record (name, email, phone, address) for a form. Override any field you need.",
    "postcode": "A postcode in the usual format.",
    "today": "Today's date with the time set to midnight.",
    "format": "Formats a date with a pattern such as dd/MM/yyyy.",
    "formatdate": "Formats a date with a pattern such as dd/MM/yyyy.",
    "adddays": "The date a number of days later (negative for earlier).",
    "addmonths": "The date a number of months later (negative for earlier).",
    "addyears": "The date a number of years later (negative for earlier).",
    "ageon": "Age in whole years on a given date, for age limit checks.",
    "daysbetween": "Whole days between two dates.",
    "daysinmonth": "How many days a month has.",
    "endofmonth": "The last day of the month.",
    "startofmonth": "The first day of the month.",
    "isleapyear": "True when the year is a leap year.",
    "isweekend": "True on Saturday or Sunday.",
    "timestamp": "A time stamp that is safe in file names.",
    "addtax": "The amount plus tax at the given percentage.",
    "taxon": "The tax on an amount at the given percentage.",
    "applydiscount": "The amount after a percentage discount.",
    "average": "The average of a list of numbers.",
    "clamp": "Keeps a number between a minimum and a maximum.",
    "linetotal": "Price times quantity, rounded like money.",
    "money": "Rounds to two decimals the way money is shown.",
    "percentageof": "What percentage one number is of another.",
    "round": "Rounds to a number of decimals.",
    "roundhalfup": "Rounds half up, the way most shops round prices.",
    "simpleinterest": "Simple interest for a principal, rate and time.",
    "sum": "Adds a list of numbers.",
    "total": "Adds a list of amounts and rounds like money.",
    "randomalphanumeric": "Random letters and digits of a given length.",
    "randombool": "True or false at random.",
    "randomboolean": "True or false at random.",
    "randomdecimal": "A random decimal number in a range.",
    "randomdigits": "A string of random digits of a given length.",
    "randomint": "A random whole number in a range, both ends included.",
    "randomitem": "One item picked at random from a list.",
    "randomstring": "Random letters of a given length.",
    "shuffle": "The list in a random order.",
    "shuffled": "A copy of the list in a random order.",
    "uuid": "A unique id.",
    "equalsignorecase": "True when two texts match, ignoring case.",
    "tocamelcase": "Converts text to camelCase.",
    "tokebabcase": "Converts text to kebab-case.",
    "tosnakecase": "Converts text to snake_case.",
    "totitlecase": "Converts text to Title Case.",
    "truncate": "Cuts text to a maximum length.",
    "cleanfolder": "Empties a folder, creating it if needed.",
    "deletefile": "Deletes a file if it exists.",
    "ensurefolder": "Creates a folder and its parents if they are missing.",
    "fileexists": "True when the file exists.",
    "filesizebytes": "The size of a file in bytes.",
    "listfiles": "The files in a folder.",
    "newestfile": "The most recently changed file in a folder, for example a download.",
    "getlogger": "A named logger.",
    "mapper": "The shared JSON mapper.",
    "readtree": "Reads the file as a tree you can walk.",
    "sheetnames": "The sheet names in a workbook.",
    "contains": "True when the file contains the text.",
    "pdfcontains": "True when the PDF contains the text.",
    "textcontains": "True when the file contains the text.",
    "pagecount": "The number of pages in the PDF.",
    "pdfpagecount": "The number of pages in the PDF.",
    "readpdftext": "All text from the PDF.",
    "readlines": "The file as a list of lines.",
    "append": "Adds text to the end of the file.",
    "appendtext": "Adds text to the end of the file.",
}
_KIND = {"csv": "CSV", "excel": "Excel", "json": "JSON", "yaml": "YAML", "properties": "properties",
         "txt": "text", "pdf": "PDF", "log": "log"}


def _hint(name: str, topic: str) -> str:
    key = name.replace("_", "").lower()
    if key in _HINTS:
        return _HINTS[key]
    kind = _KIND.get(topic, topic)
    kind = ("an " if kind[:1].lower() in "aeiou" else "a ") + kind
    if key.startswith("read"):
        return f"Reads {kind} file."
    if key.startswith("write"):
        return f"Writes {kind} file."
    return ""


def _flow_key(o: "BuildOptions") -> str:
    if o.language == "java":
        return "java"
    if o.language == "python":
        return "python"
    if o.tool == "cypress":
        return "cypress"
    return "playwright-ts" if o.tool == "playwright" else "selenium-node"


def _clean_doc(doc: str | None) -> str:
    if not doc:
        return ""
    text = " ".join(line.strip().lstrip("*").strip() for line in doc.splitlines())
    text = re.sub(r"\s+", " ", text).strip().strip('"')
    first = re.split(r"(?<=\.)\s", text, maxsplit=1)[0]
    return first[:160]


def _split_args(args: str) -> list[str]:
    parts, depth, cur = [], 0, ""
    for ch in args:
        if ch in "<([{":
            depth += 1
        elif ch in ">)]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return parts


def _short_args(args: str, language: str) -> str:
    names = []
    for part in _split_args(args):
        part = part.strip()
        if not part or part in ("self", "cls"):
            continue
        if language == "java":
            names.append(part.split()[-1])
        else:
            names.append(re.split(r"[:=]", part)[0].strip().lstrip("*").replace("?", ""))
    return ", ".join(names)


def _functions(code: str, language: str) -> list[tuple[str, str]]:
    pattern = {"python": _PY_FN, "java": _JAVA_FN}.get(language, _TS_FN)
    seen: dict[str, tuple[str, str]] = {}
    for m in pattern.finditer(code):
        name = m.group("name")
        sig = f"{name}({_short_args(m.group('args'), language)})"
        if name in seen and len(seen[name][0]) >= len(sig):
            continue
        if language == "python":
            doc = m.group("doc")
        else:
            before = _DOC_BEFORE.search(code[: m.start()].rstrip() + "\n")
            doc = before.group(1) if before else ""
        seen[name] = (sig, _clean_doc(doc))
    return list(seen.values())


def _header_doc(code: str, language: str) -> str:
    if language == "python":
        m = re.match(r'\s*"""([^\n]*)', code)
        return m.group(1).strip() if m else ""
    m = re.search(r"/\*\*([\s\S]*?)\*/\s*(?:public |export |const |function |class )", code)
    return _clean_doc(m.group(1)) if m else ""


def _topic(path: str) -> str:
    stem = PurePosixPath(path).stem
    stem = re.sub(r"(-utils|_utils|Utils)$", "", stem)
    return stem.lower()


def _utility_files(o: "BuildOptions", files: dict[str, str]) -> list[str]:
    out = []
    for path in sorted(files):
        name = PurePosixPath(path).name
        if "/utils/" in f"/{path}" and re.search(r"(-utils\.(ts|js)|_utils\.py|Utils\.java)$", name):
            out.append(path)
    # Common utilities first, then file utilities.
    return sorted(out, key=lambda p: ("/files/" in p, p))


def _actions_files(files: dict[str, str]) -> list[str]:
    return [p for p in sorted(files) if "/actions/" in f"/{p}" and not p.endswith("__init__.py")]


def guide(o: "BuildOptions", files: dict[str, str]) -> str:
    from .builder import OPTIONS, stack_label

    x = "ts" if o.language == "typescript" else "js"
    lang = o.language
    flow = FLOW[_flow_key(o)]
    lines = [f"# Framework guide: {o.project_name}", "",
             f"{stack_label(o)}. This guide explains how a test runs, what each folder is for, and which utility to use for what.",
             "Read it once before writing tests. README.md has the commands, STANDARDS.md has the rules.", "",
             "## How a test runs, start to finish", ""]
    for i, (step, text) in enumerate(flow, start=1):
        lines.append(f"{i}. {step}: {text.format(x=x)}")
    lines += ["", "In short: test, then page object, then actions, then the browser. Settings and utilities are used along the way,",
              "and the reporter records everything into `reports/`.", "",
              "## What goes where", "",
              "| Part | What it holds | When you change it |", "|---|---|---|",
              "| Tests | One behaviour per test, grouped by feature. The test does the checks. | Every new test |",
              "| Page objects | Locators and user actions for one screen. No checks. | A new screen, or a screen that changed |",
              "| Components | Parts used on many screens: menus, dialogs, tables. | A shared part changed |",
              "| Actions | Clicks, typing, waits, frames, tabs, downloads in one place. | Rarely. Add a new kind of action here |",
              "| Browser factory | How each browser starts, locally or on a remote grid. | A new browser or option |",
              "| Config | Every setting in one typed place. | A new setting |",
              "| Utilities | Data, dates, money, text and files. | A new helper that more than one test needs |",
              "| Reporting | The HTML report, results.json and junit.xml. | Rarely |",
              "| environments/*.env | Address and options per environment. No secrets. | A new environment |",
              "| test-data/ | Data files for data-driven tests. | New data |",
              ""]

    actions = _actions_files(files)
    if actions:
        lines += ["## The action layer", "",
                  "Page objects call these instead of the raw tool, so waits, logging and report steps are the same everywhere.", ""]
        for path in actions:
            code = files[path]
            if lang == "python":
                methods = re.findall(r"^    def ([a-z]\w*)\(", code, re.M)
            elif lang == "java":
                methods = re.findall(r"^    public (?!static)[\w<>\[\], ?.]+ (\w+)\(", code, re.M)
            elif o.tool == "cypress":
                methods = re.findall(r"^  (\w+)\(", code, re.M)
            else:
                methods = re.findall(r"^  (?:async )?(\w+)(?:<\w+>)?\(", code, re.M)
            methods = [m for m in dict.fromkeys(methods) if m not in ("constructor", "__init__", "step", "by", "locate")]
            lines.append(f"`{path}`: {', '.join(f'`{m}`' for m in methods)}")
            lines.append("")

    lines += ["## Utilities: which one to use for what", ""]
    for path in _utility_files(o, files):
        code = files[path]
        topic = _topic(path)
        when = WHEN.get(topic, "")
        about = _header_doc(code, lang)
        lines.append(f"### `{path}`")
        lines.append("")
        if when:
            lines.append(f"Use it for: {when}")
        if about and about != when:
            lines.append(f"{about}")
        lines.append("")
        fns = _functions(code, lang)
        if fns:
            lines += ["| Function | What it does |", "|---|---|"]
            for sig, doc in fns:
                lines.append(f"| `{sig}` | {doc or _hint(sig.split('(')[0], topic)} |")
            lines.append("")

    browsers = ", ".join(OPTIONS["browsers"][o.tool])
    lines += ["## Settings", "",
              "Values are read in this order, and the first one found wins: command line or environment variable, then `.env`,",
              "then `environments/<env>.env`, then the defaults in the config file. Secrets only go in `.env` or CI secret variables.", "",
              "| Setting | Meaning |", "|---|---|",
              "| ENV | Which `environments/<env>.env` file to use (dev, qa, staging) |",
              "| BASE_URL | Address of the application under test |",
              f"| BROWSER | {browsers} |",
              "| HEADLESS | false shows the browser |",
              "| GRID_URL | Remote Selenium Grid or Playwright server |",
              "| TIMEOUT_MS | How long actions and waits may take |",
              "| RETRIES | Retries of a failed test. 0 locally, 1 in CI |",
              "| TEST_USERNAME, TEST_PASSWORD | Test account, from `.env` or CI secrets only |",
              "| REPORT_SINGLE_FILE | true puts screenshots inside report.html |", "",
              "## Adding a test", "",
              "1. Find or create the page object for the screen. Add locators and actions, no checks.",
              "2. Put a part used on many screens in a component instead.",
              "3. Create the test in the feature folder. Arrange the data, act through the page object, then assert.",
              "4. Need data? Use the data and random utilities for unique values, or a CSV, Excel or JSON file in `test-data/`.",
              "5. Comparing money or dates? Work out the expected value with the math or date utilities, not by hand.",
              "6. Tag it smoke or regression. Run it alone, then the whole suite.", "",
              "## When a test fails", "",
              "1. Open `reports/report.html`. The Failures tab groups failures by cause.",
              "2. Open the test: the steps show where it stopped, with the error and a screenshot of the failed attempt.",
              "3. A test marked Flaky failed once and then passed. Treat it as a defect in the test or the app, not as a pass.",
              "4. Run it again with HEADLESS=false to watch it.", ""]
    return "\n".join(lines)
