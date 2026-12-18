"""README and STANDARDS files for a built framework."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .builder import BuildOptions

TREES = {
    "node": """{cfg}
src/
  config/config.{x}              settings from environments/<env>.env, .env and variables
  browser/{factory}           {factory_note}
  actions/{actions}              {actions_note}
  {fixtures}
  pages/base-page.{x}            small base class for page objects
  pages/login-page.{x}           example page object
  components/header-component.{x} example component used on many pages
  utils/date-utils.{x}           dates: format, parse, add days, business days, age
  utils/math-utils.{x}           money and numbers: round, tax, discount, EMI, totals
  utils/random-utils.{x}         random numbers, strings, items, unique values
  utils/data-utils.{x}           test data: people, emails, phone numbers, passwords
  utils/string-utils.{x}         text: normalise, parse prices, extract numbers, mask
  utils/log-utils.{x}            timestamped logging
  utils/files/                   json, csv, excel, yaml, pdf, txt, properties, folder utils
  reporting/                     results writer and the HTML report template
{tests}
environments/                    dev.env, qa.env, staging.env
test-data/                       data files used by tests
scripts/                         build checks (no fixed waits)""",
    "python": """conftest.py                      fixtures: config, browser, page objects
pytest.ini                       markers (smoke, regression) and the report plugin
framework/
  config/config.py               settings from environments/<env>.env, .env and variables
  browser/browser_factory.py     {factory_note}
  actions/{actions}           {actions_note}
  pages/base_page.py             small base class for page objects
  pages/login_page.py            example page object
  components/header_component.py example component used on many pages
  utils/date_utils.py            dates: format, parse, add days, business days, age
  utils/math_utils.py            money and numbers: round, tax, discount, EMI, totals
  utils/random_utils.py          random numbers, strings, items, unique values
  utils/data_utils.py            test data: people, emails, phone numbers, passwords
  utils/string_utils.py          text: normalise, parse prices, extract numbers, mask
  utils/log_utils.py             timestamped logging
  utils/files/                   json, csv, excel, yaml, pdf, txt, properties, folder utils
  reporting/                     pytest plugin, results writer and the HTML report template
tests/login/test_login.py        example tests
environments/                    dev.env, qa.env, staging.env
test-data/                       data files used by tests""",
    "java": """src/main/java/{pkg_path}/
  config/Config.java             settings from -D options, variables, .env, environments/<env>.env
  browser/BrowserFactory.java    {factory_note}
  {driver_manager}
  actions/{actions_note}
  pages/BasePage.java            small base class for page objects
  pages/LoginPage.java           example page object
  components/HeaderComponent.java example component used on many pages
  utils/DateUtils.java           dates: format, parse, add days, business days, age
  utils/MathUtils.java           money and numbers: round, tax, discount, EMI, totals
  utils/RandomUtils.java         random numbers, strings, items, unique values
  utils/DataUtils.java           test data: people, emails, phone numbers, passwords
  utils/StringUtils.java         text: normalise, parse prices, extract numbers, mask
  utils/files/                   Json, Csv, Excel, Yaml, Pdf, Txt, Properties, Folder utils
  reporting/                     TestNG listener, retry rule and results writer
src/test/java/{pkg_path}/
  base/BaseTest.java             opens and closes the browser for each test
  tests/login/LoginTest.java     example tests
src/test/resources/
  testng.xml                     suite, listeners, parallel settings
environments/                    dev.env, qa.env, staging.env
test-data/                       data files used by tests""",
}


def _tree(o: "BuildOptions") -> str:
    if o.language in ("typescript", "javascript"):
        x = "ts" if o.language == "typescript" else "js"
        if o.tool == "playwright":
            return TREES["node"].format(
                x=x, cfg=f"playwright.config.{x}             browsers, retries, report",
                factory=f"browser-factory.{x}", factory_note="chromium, chrome, edge, firefox, webkit, mobile, remote",
                actions=f"ui-actions.{x}", actions_note="named steps for clicks, typing, tabs, frames, downloads",
                fixtures=f"fixtures/test-fixtures.{x}     gives each test its page objects",
                tests=f"tests/login/login.spec.{x}      example tests")
        if o.tool == "cypress":
            return TREES["node"].format(
                x=x, cfg=f"cypress.config.{x}               browsers, retries, report, file tasks",
                factory=f"browser-factory.{x}", factory_note="browser names and launch settings",
                actions=f"ui-actions.{x}", actions_note="clicks, typing, frames, tabs, uploads, tables",
                fixtures="",
                tests=f"cypress/e2e/login/login.cy.{x}   example tests\ncypress/support/                 commands and report hooks")
        return TREES["node"].format(
            x=x, cfg=".mocharc.json                    test files, timeout, retries, report",
            factory=f"browser-factory.{x}", factory_note="chrome, edge, firefox, safari, headless, remote grid",
            actions=f"ui-actions.{x}", actions_note="explicit waits for clicks, typing, frames, windows, alerts",
            fixtures=f"fixtures/test-hooks.{x}        opens a browser for each test, screenshot on failure",
            tests=f"tests/login/login.spec.{x}      example tests")
    if o.language == "python":
        if o.tool == "playwright":
            return TREES["python"].format(factory_note="chromium, chrome, edge, firefox, webkit, remote",
                                          actions="ui_actions.py", actions_note="named steps for clicks, typing, tabs, downloads")
        return TREES["python"].format(factory_note="chrome, edge, firefox, safari, headless, remote grid",
                                      actions="ui_actions.py", actions_note="explicit waits for every action")
    pkg_path = o.java_package.replace(".", "/")
    if o.tool == "playwright":
        return TREES["java"].format(pkg_path=pkg_path, factory_note="chromium, chrome, edge, firefox, webkit, remote",
                                    driver_manager="browser/PlaywrightManager.java one browser per thread for parallel runs",
                                    actions_note="ElementActions.java, BrowserActions.java  actions shown as report steps")
    return TREES["java"].format(pkg_path=pkg_path, factory_note="chrome, edge, firefox, safari, headless, remote grid",
                                driver_manager="browser/DriverManager.java     one driver per thread for parallel runs",
                                actions_note="ElementActions.java, BrowserActions.java  explicit waits for every action")


def _commands(o: "BuildOptions") -> dict[str, str]:
    if o.language in ("typescript", "javascript"):
        run = {"npm": "npm run", "yarn": "yarn", "pnpm": "pnpm"}[o.build_tool]
        install = {"npm": "npm install", "yarn": "yarn install", "pnpm": "pnpm install"}[o.build_tool]
        extra = "\nnpx playwright install          # first time only, downloads the browsers" if o.tool == "playwright" else ""
        return {"install": install + extra, "all": f"{run} test", "smoke": f"{run} test:smoke", "headed": f"{run} test:headed",
                "env": f"ENV=staging {run} test", "browser": f"BROWSER=firefox {run} test"}
    if o.language == "python":
        pre = "poetry run " if o.build_tool == "poetry" else ""
        install = "poetry install" if o.build_tool == "poetry" else "python -m venv .venv && . .venv/bin/activate\npip install -r requirements.txt"
        if o.tool == "playwright":
            install += f"\n{pre}python -m playwright install   # first time only"
        return {"install": install, "all": f"{pre}pytest", "smoke": f"{pre}pytest -m smoke", "headed": f"HEADLESS=false {pre}pytest",
                "env": f"ENV=staging {pre}pytest", "browser": f"BROWSER=firefox {pre}pytest"}
    if o.build_tool == "gradle":
        return {"install": "gradle build -x test", "all": "gradle test", "smoke": "gradle test -Dgroups=smoke", "headed": "gradle test -Dheadless=false",
                "env": "gradle test -Denv=staging", "browser": "gradle test -Dbrowser=firefox"}
    return {"install": "mvn -q -DskipTests install", "all": "mvn test", "smoke": "mvn test -Dgroups=smoke", "headed": "mvn test -Dheadless=false",
            "env": "mvn test -Denv=staging", "browser": "mvn test -Dbrowser=firefox"}


def _sample(o: "BuildOptions") -> dict[str, str]:
    """Where the sample tests and their parts live, and how to run them, for each stack."""
    if o.language in ("typescript", "javascript"):
        x = "ts" if o.language == "typescript" else "js"
        run = {"npm": "npm run", "yarn": "yarn", "pnpm": "pnpm"}[o.build_tool]
        test = f"cypress/e2e/sample-shop/shopping.cy.{x}" if o.tool == "cypress" else f"tests/sample-shop/shopping.spec.{x}"
        fixtures = {"playwright": f"src/fixtures/sample-shop-fixtures.{x} creates the page objects for each test",
                    "cypress": f"cypress.config.{x} passes the SAMPLE_* settings and the product rows to the tests",
                    "selenium": f"src/fixtures/test-hooks.{x} (useBrowser) starts and closes a browser for each test"}[o.tool]
        folders = (f"{test.rsplit('/', 1)[0]}/, src/pages/sample-shop/, src/components/sample-shop/"
                   + (f", src/fixtures/sample-shop-fixtures.{x}" if o.tool == "playwright" else ""))
        return {"run": f"{run} test:sample", "test": test, "fixtures": fixtures,
                "pages": "src/pages/sample-shop/ (shop-login-page, products-page, cart-page)",
                "component": f"src/components/sample-shop/shop-header.{x}", "actions": f"src/actions/ui-actions.{x}",
                "folders": folders}
    if o.language == "python":
        pre = "poetry run " if o.build_tool == "poetry" else ""
        return {"run": f"{pre}pytest -m sample", "test": "tests/sample_shop/test_shopping.py",
                "fixtures": "tests/sample_shop/conftest.py signs in and gives the test its page objects",
                "pages": "framework/pages/sample_shop/ (shop_login_page, products_page, cart_page)",
                "component": "framework/components/sample_shop/shop_header.py", "actions": "framework/actions/ui_actions.py",
                "folders": "tests/sample_shop/, framework/pages/sample_shop/, framework/components/sample_shop/"}
    pkg = o.java_package.replace(".", "/")
    run = "gradle test -Dgroups=sample" if o.build_tool == "gradle" else "mvn test -Dgroups=sample"
    return {"run": run, "test": f"src/test/java/{pkg}/tests/sampleshop/ShoppingTest.java",
            "fixtures": f"src/test/java/{pkg}/base/BaseTest.java starts and closes the browser for each test",
            "pages": f"src/main/java/{pkg}/pages/sampleshop/ (ShopLoginPage, ProductsPage, CartPage)",
            "component": f"src/main/java/{pkg}/components/sampleshop/ShopHeader.java",
            "actions": f"src/main/java/{pkg}/actions/ (ElementActions, BrowserActions)",
            "folders": f"the sampleshop packages under src/test/java/{pkg}/tests, pages and components"}


def _start_here(o: "BuildOptions", sample: dict[str, str]) -> str:
    if not o.include_sample:
        return """
## Start here: your generated tests

AutoQA Studio wrote the tests in the tests folder from your approved test cases, and the page objects from the
screens it explored. They use the same structure, utilities and report as any test you add by hand.
Read FRAMEWORK_GUIDE.md first: it lists every utility and shows how one test runs from start to report.

"""
    return f"""
## Start here: the sample tests

The framework comes with working sample tests against a public practice shop, so you can see a full run
before writing anything. They sign in, search, add products to the cart, change the quantity and empty the cart.
They need no setup: the shop address and its published practice account are in `environments/<env>.env`
(`SAMPLE_APP_URL`, `SAMPLE_USERNAME`, `SAMPLE_PASSWORD`).

Run them on their own with `{sample['run']}`, then follow one test through the framework:

1. The test: `{sample['test']}`. Read the comment at the top first.
2. Setup for each test: {sample['fixtures']}.
3. Page objects: {sample['pages']}. They hold locators and actions, never checks.
4. A component shared by many pages: {sample['component']}.
5. Every click and fill goes through {sample['actions']}, which adds waits and named report steps.
6. Settings come from the config file, and data from `test-data/sample-shop-products.csv` (one test per row).
7. The report plugin writes `reports/report.html`, `reports/results.json` and `reports/junit.xml`.

When you no longer need them, delete {sample['folders']},
`test-data/sample-shop-products.csv` and the three SAMPLE_* lines in each `environments/*.env` file.
"""


def readme(o: "BuildOptions") -> str:
    from .builder import OPTIONS, stack_label

    c = _commands(o)
    sample = _sample(o)
    start_here = _start_here(o, sample)
    ci_names = ", ".join(OPTIONS["ci"][k] for k in o.ci) or "none selected"
    return f"""# {o.project_name}

UI test automation with {stack_label(o)}, built by AutoQA Studio on the AutoQA standard framework.
The structure, patterns and tools were chosen by a review panel. See STANDARDS.md for the rules,
and FRAMEWORK_GUIDE.md for how a test runs and which utility to use for what.

## Quick start

```bash
{c['install']}
cp .env.example .env               # add TEST_USERNAME and TEST_PASSWORD
{c['all']}
```

Open `reports/report.html` after the run.
{start_here}## Everyday commands

| What | Command |
|---|---|
| Run every test | `{c['all']}` |
| Run the smoke suite | `{c['smoke']}` |
{"| Run only the sample tests | `" + sample['run'] + "` |" if o.include_sample else ""}
| Watch the browser | `{c['headed']}` |
| Test another environment | `{c['env']}` |
| Use another browser | `{c['browser']}` |

Settings are read in this order, and the first one found wins:
command line or environment variable, then `.env` (your secrets, never committed),
then `environments/<env>.env`, then the defaults in the config file.

## Project layout

```
{_tree(o)}
```

## Adding tests

1. Add a page object for each new screen in the pages folder. It holds locators and user actions, no checks.
2. Put parts used on many screens (menus, dialogs, tables) in the components folder.
3. Write the test in the tests folder, grouped by feature. The test does the checks.
4. Tag tests `@smoke` or `@regression` (pytest markers, TestNG groups) to place them in suites.
5. Keep data in `test-data/` and secrets in `.env` or CI secret variables.

Tests written by hand and tests generated by AutoQA Studio use the same structure, so both run together.

## Report

Every run writes the `reports` folder:

1. `report.html` is the themed report: pass rate, passed, failed, flaky and skipped tests, failures grouped by cause,
   slowest tests, suites, screenshots, videos and other attachments. It has light and dark themes and Save as PDF.
2. `results.json` holds the same data for other tools.
3. `junit.xml` feeds the test tab of your CI system.

A test that fails and then passes on retry is shown as Flaky, never as Passed. Retries are 0 on your machine and 1 in CI.

To share the report, zip the `reports` folder or download it from the CI run. Set `REPORT_SINGLE_FILE=true`
to place screenshots inside `report.html`, so it can be sent as one file.

## CI

Included: {ci_names}. Each file installs, runs the tests and uploads the `reports` folder as a build artifact,
even when tests fail. A failing test still marks the run as failed. Add `TEST_USERNAME` and `TEST_PASSWORD`
as secret variables in your CI settings.
"""


def standards(o: "BuildOptions") -> str:
    from .builder import stack_label

    return f"""# Automation standards

These rules apply to every AutoQA standard framework, whatever the tool or language ({stack_label(o)} here).
They were agreed by a review panel of a scalability architect, a simplicity advocate and a CI and reporting lead.

## Design

1. Page Object Model. One class per screen. It holds locators and user actions. It never checks results.
2. Component objects for parts that appear on many screens, such as menus, dialogs and tables.
3. Tests do the checks, one behaviour per test, in the order arrange, act, assert.
4. Fixtures or one base test give each test a fresh browser. No test depends on another test or on order.
5. One browser per thread, so tests can run in parallel. No static or shared browser.
   Page objects are created inside each test or fixture, never kept in shared fields.
6. One typed config. Secrets only come from `.env` or CI secret variables, and are masked in logs.
7. Not used, on purpose: Screenplay, BDD by default, dependency injection containers, deep inheritance.
   Each one makes the code harder to follow for little gain.

## Names

1. Files: `<topic>-utils.ts`, `<topic>_utils.py`, `<Topic>Utils.java`. Pages end in page, components in component.
2. Never name a file helpers, common or misc. A name says what is inside.
3. Locators are named for what the user sees, for example `loginButton`. Methods are verbs, for example `login()`.
4. Test titles say the expected result, for example "wrong password shows an error".

## Locators

Prefer, in this order: role with name, label, `data-testid`, id, name, CSS. Use XPath only when nothing else works.
Never use positions such as nth-child. Ask developers for `data-testid` where a stable locator is missing.

## Waits

1. Never wait a fixed time. A build check fails on sleep calls.
2. Wait for something you can see: an element, a URL, a response.
3. Selenium uses explicit waits only. Implicit wait stays at 0.

## Results

1. Retries are 0 locally and 1 in CI. A test that fails then passes is Flaky and is reported as Flaky.
2. Every failure keeps a screenshot. Traces and videos are kept for failures only.
3. CI uploads the report on every run, and a failing test keeps the run red.
"""
