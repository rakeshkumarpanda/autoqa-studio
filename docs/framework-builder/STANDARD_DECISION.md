# How the AutoQA Studio standard framework was decided

Three review seats argued for different priorities. A judge ruled on every point
where they disagreed. The result is baked into the app as fixed templates, so no
agent runs when a user builds a framework.

## The seats

1. Scalability architect. Wanted component objects, one action layer for logging
   and steps, a browser factory with local and grid strategies, a thread safe
   driver, one typed config, and flaky shown as its own status.
2. Simplicity and robustness advocate. Wanted thin page objects with no
   assertions, fixtures instead of deep inheritance, no Screenplay or BDD by
   default, no sleeps, explicit waits only, and names a new tester can guess.
3. CI and reporting lead. Wanted a report with zero extra tools, one results
   schema for every language, upload steps that always run, pinned images,
   unique artifact names, and the test exit code kept.

## Rulings

| Topic | Ruling | Why |
|---|---|---|
| Report | Custom self-contained HTML report plus junit.xml. No Allure by default. | Opens from a zip with no server, works on offline runners, and junit.xml feeds every CI test tab. |
| Playwright actions | Thin wrapper: test steps, logging, and helpers Playwright lacks. No extra waits. | Playwright already waits. A second wait layer hides real failures. |
| Selenium and Cypress actions | Full wrapper with explicit waits. Implicit wait is 0. | Most junior flakiness comes from missing waits. |
| Java actions | Two classes: ElementActions and BrowserActions. | Easy to find, and neither grows into a god class. |
| Names | `<topic>-utils.ts`, `<topic>_utils.py`, `<Topic>Utils.java`. No helpers, common or misc files. | One predictable rule. |
| Config | Command line, then environment variables, then `environments/<env>.env`, then defaults. Secrets come only from the environment and are masked. | The same command works locally and in CI. |
| Retries | 0 locally, 1 in CI. A test that fails and then passes is Flaky, shown apart from Passed. | More retries hide real defects and cost CI time. |
| Components | Included, with one example (HeaderComponent). | Every real app has shared menus and dialogs. |
| Build file | Only the one the user picks. | Two build files drift apart. |
| Suites | Folders by feature. Smoke and regression are tags. | One test can be in both suites. |
| Patterns rejected | Screenplay, BDD by default, DI containers, generic base classes, element wrappers, static drivers. | Each one makes the code harder to follow for little gain. |

## CI rules

1. Tests, report and upload are separate steps. The upload always runs.
2. The test step keeps its exit code, so a failing run stays red.
3. Each run uploads `reports/` under a unique artifact name.
4. Images are pinned to the library version.
5. An optional Pages job publishes the report as a link.
