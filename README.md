# AutoQA Studio

AutoQA Studio turns requirement documents and source code into reviewed test cases and working automation scripts, runs them, and explains every failure. A person approves the output at five review gates. It follows the plan in [docs/SpecPilot_Project_Plan.md](docs/SpecPilot_Project_Plan.md).

## What it does

| Step | What happens | Gate |
| --- | --- | --- |
| Inputs | Upload BRDs, rate tables, coding standards, Postman collections and your Excel template. Connect the dev repo. Choose the automation framework: a repository link, a folder on this computer, or a new framework. Add test environments and test accounts. | |
| Requirements | Extract requirements, business rules and pricing rules from documents, or derive them from code (labelled DERIVED). Export as Word or Excel. | G1 |
| Code review | List suspected defects: calculation differences against approved pricing rules, missing validation and OWASP findings. | |
| Test design | Equivalence partitioning, boundary values, decision tables, state transitions, pricing (the rate manual is the oracle) and security, usability, accessibility, compatibility, performance and data integrity checks. Excel review round trip. | G2 |
| Framework | Analyse your existing framework, or choose a new one in the wizard (Selenium, Playwright or Cypress with Java, Python, JavaScript or TypeScript, or API only). | G3 |
| Exploration | A real browser signs in, records each screen, ranks locators and captures API calls. Test environments only. | |
| Automation | Dev repo scan against the approved test cases, your decision on each issue, then the branch, the scripts, the run and a check for flaky tests. It stops with an execution report. You review and push. | |
| Scripts | Page objects and tests in your framework's style, quality gates, download or pull request. | G4 |
| Runs | Runs the suite, reruns only the failed tests to find flaky ones and classifies every failure. Test cases without a provable result are listed as Not verified. Each product defect has one record that turns to fixed or reopened in later runs. | G5 |
| Reports | Coverage and traceability, run results, defects and AI usage as HTML, Excel and PDF. | |

## Quick start

No Terminal commands needed. Download the code (green Code button, then Download ZIP), unzip it, and double-click the launcher:

| System | Double-click |
| --- | --- |
| macOS | `AutoQAStudio.command` |
| Windows | `AutoQAStudio.bat` |
| Linux | `AutoQAStudio-Linux.sh` |

The first run installs everything AutoQA Studio needs in the background (a private copy of Python, the packages and a test browser). This takes a few minutes and needs internet. Later runs start in seconds. When it is ready, AutoQA Studio opens in your browser at http://localhost:8000, and the demo insurance app runs on http://localhost:8001. Keep the launcher window open while you work. Close it to stop AutoQA Studio.

Nothing is installed system-wide. The private Python, logs and your data live in `~/.specpilot` (on Windows `%USERPROFILE%\.specpilot`). Delete that folder to remove everything.

First run on macOS: the Mac may say it cannot check the file for malicious software, because the launcher is not signed by Apple. Right-click `AutoQAStudio.command`, choose Open, then Open again. You only do this once.

First run on Windows: if SmartScreen shows "Windows protected your PC", choose More info, then Run anyway.

Other ways to run it:

```bash
./start.sh --demo                             # from a terminal, macOS or Linux
docker compose --profile demo up --build      # Docker, with the demo app
```

## Try it with the demo app

The demo app is a motor insurance quote form with sign-in. Its rating code has two planted bugs: the no claims discount is capped at 60 percent instead of 50 percent, and the minimum premium is 250 instead of 300.

1. Create a project. Choose Web UI and API, URL `http://localhost:8001/`.
2. Inputs:
   - Add requirement documents: `demo/docs/ABC_Motor_BRD.md`
   - Postman collection and environment: the two JSON files in `demo/docs`
   - Dev repo: the `file://` URL that the launcher window prints (it points to `demo/acme_motor`)
   - Environment: name LOCAL, URL `http://localhost:8001`, kind test, OTP none. Set the test account to user `demo`, password `demo-pass-123`.
3. Requirements: Generate from documents, select all, Approve.
4. Code review: Review the dev code. Both planted bugs appear as calculation differences.
5. Test cases: Generate, select all, Approve. Try Export to Excel and Import to see the review round trip.
6. Framework: start the wizard, for example Playwright with Python, save and confirm.
7. Exploration: Start exploration. AutoQA Studio signs in and records the quote page.
8. Scripts: Generate scripts, then Approve all drafts (or download the zip).
9. Runs: choose LOCAL, untick Install dependencies if they are already installed, Run tests.

You should see about 120 tests. The two rate manual worked examples that hit the planted bugs fail and are classed as Product defect. About 70 cases are listed as Not verified, because no automatic check can prove their expected result. Each one says why, and none of them counts as passed.

## AI providers

AutoQA Studio works without any AI using its built-in rule engine. To use a model, open AI providers and models and add a connection:

- Anthropic Claude with your API key
- OpenAI, Google Gemini, Groq, OpenRouter, Mistral or DeepSeek with your API key
- GitHub Copilot with a GitHub sign-in (check your plan or company policy allows third-party apps)
- Local or self-hosted models through Ollama, LM Studio or any OpenAI-compatible server

Each task (document extraction, test design, triage and so on) can use its own model, effort level and fallback. Budgets warn at 80 percent and stop before an overspend. Every call is logged with tokens, cost and time. Credentials, passwords and OTPs are never sent to a model.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SPECPILOT_DATA_DIR` | `./data` | Database, uploads, cloned repos and generated workspaces |
| `SPECPILOT_DATABASE_URL` | SQLite in the data folder | Use `postgresql+psycopg://...` for PostgreSQL |
| `SPECPILOT_SECRET_KEY` | key file in the data folder | Fernet key for the encrypted secret store. Set it in production. |
| `SPECPILOT_PUBLIC_URL` | `http://localhost:8000` | Used for OAuth callbacks and OTP prompts from test runs |
| `SPECPILOT_BLOCKED_HOSTS` | `prod.,production.,www.` | Host prefixes that are never explored or tested |
| `SPECPILOT_BROWSER_PATH` | Playwright's Chromium | Use an installed Chrome instead |
| `SPECPILOT_ALLOW_LOCAL_REPOS` | `0` (`1` in start scripts) | Allow `file://` repos for local use |
| `SPECPILOT_GITHUB_CLIENT_ID` and `_SECRET` | | OAuth sign-in. Same for GITLAB, BITBUCKET and AZURE. |

## Safety rules built in

- Exploration and runs only go to allowlisted test, QA, staging, UAT or dev environments. Production hosts are refused.
- Logins stop after the set number of failed attempts. CAPTCHA is never bypassed.
- OTPs come from a TOTP secret, a test mailbox, or a secure prompt in the app. They are never stored.
- Secrets are encrypted at rest, masked in logs, screenshots and Postman imports, and read from environment variables in generated code.
- Fixes for test-side failures may change locators only. Expected results and assertions are never changed or removed to make a test pass.

## From test cases to a pushed branch

1. Documents create the test cases. Without documents, the app URL does. Without both, the dev repo does.
2. When every test case has a decision, the dev repo is scanned against the approved ones. Confirm or reject each issue. There is no scan when the test cases came from the dev repo itself.
3. The branch you named is created on this computer, and the scripts are written in it. In an existing framework, page objects and utilities are reused, and additions to existing files are marked with a comment. Written coding rules win over the style of the code.
4. The tests run. Failures are repeated, and the whole suite runs once more at the end to find tests that pass only sometimes.
5. The execution report shows, for each test case, the steps (locator variable, action, value), the checks, the logs and the last page. Review it, then push with the button. AutoQA Studio never pushes by itself.

AutoQA Studio stops and touches nothing when the folder has changes that are not committed. It asks before it sets up Git in a folder. In Docker, only folders mounted into the container can be chosen.

## Generated frameworks

Every new framework follows the same conventions so any team can pick it up: Page Object Model, a shared base page, `data-testid` first locators, credentials from environment variables, OTP providers, JUnit XML results and test case IDs in test names. Each one includes a `STANDARDS.md` guide.

## Development

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
cd frontend && npm install && npm run dev      # web app on :5173, proxies /api to :8000
```

Layout:

- `backend/specpilot/` FastAPI app: `agents/` (requirements, test design, code review, exploration, script generation, execution, triage), `ai/` (provider layer), `ingestion/`, `generators/`, `exports/`, `connectors/`, `routers/`
- `frontend/` React and TypeScript web app
- `demo/` demo insurance app and documents
- `docs/` project plan

## Not in this version

- Local runner for test environments behind a VPN (plan phase 3)
- Load and stress testing
