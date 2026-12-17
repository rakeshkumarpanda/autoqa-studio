# SpecPilot: AI End-to-End QA Workflow Platform

Version 0.2 of the project plan, 17 December 2026. Owner: Rakesh. Earlier working title: QAForge.

Version 0.2 adds: AI model and effort selection (7.2.2), GitHub Copilot connection (7.2.3), budgets (7.2.4) and runtime credentials and OTP handling (7.13).

## 0. Name

Recommended name: SpecPilot. It says what the product does: it takes the spec (BRD, rules, code) and pilots the whole QA journey, with a person approving each gate. It also sits well beside GitHub Copilot, which it can run on.

Shortlist:

| Name | Meaning | Note |
| --- | --- | --- |
| SpecPilot | From spec to tested product, guided | Recommended. No testing product with this name found in a first web search |
| Testara | Short, brandable, "test" plus a soft ending | Not checked yet |
| QAstra | QA plus "astra" (star or tool) | Not checked yet |
| Assurely | Quality assurance, said with confidence | Not checked yet |
| CoverWise | Coverage plus judgement | Not checked yet |

Before final choice: check the domain, GitHub organisation name, package names and trademark records for the chosen name.

## 1. Summary and verdict

SpecPilot takes requirement documents, a development repo, a QA automation repo and an application URL, and produces test cases, page objects, automation scripts and a truthful test report, with a human approving each critical step.

Verdict: worth building, as a set of modules that each work and sell on their own. A single "do everything" release is too large for one person and would take too long to show value.

Why it is worth it:

1. The owner does this work every day in the insurance domain, so the problem, the users and the test data are known.
2. Most AI QA tools make teams adopt their own platform. SpecPilot adapts to the team's existing framework, which is a real gap.
3. Each module saves time on its own: test case generation, page object generation, script generation, execution triage.

What must change from the original idea:

1. "Run until every test passes" becomes "run until every failure is explained". An agent that chases a green report will weaken assertions and hide real defects. Product bugs are reported, never fixed inside the tests.
2. Requirements derived from code are labelled as derived and need human approval. Tests built only from code confirm what the code does, including its bugs.
3. Defects found in the dev code are "suspected defects" with evidence, triaged by a person.
4. The exploration agent runs only on approved test environments, never on production.
5. Cypress supports both JavaScript and TypeScript, so the framework wizard offers both.

## 2. Problem

1. Writing test cases from BRDs and business rule documents takes days per feature.
2. In a shared multi-client framework (for example, insurance with many clients and products), knowing which rules and pricing logic apply to one client and product is slow and error prone.
3. Page objects, scripts and test data are written by hand and drift from framework conventions.
4. Flaky tests and unclear failures waste hours of triage on each run.

## 3. Goals and non-goals

### Goals

1. Generate wide test case coverage from documents, code or both, exported to Excel in the team's template.
2. Learn the existing QA framework and generate page objects and scripts in its style.
3. Explore the application on a test environment to collect locators, field types and valid data.
4. Run the generated tests, classify every failure and fix only test-side problems.
5. Keep a person in control at every decision that changes scope, code or results.

### Non-goals for the first release

1. Mobile native apps.
2. Load and stress testing at scale. Basic response-time checks only.
3. Running against production environments.
4. Replacing human sign-off on releases.

## 4. Assumptions to confirm

1. The test case template was not attached. Section 9.3 defines a default column set and a mapping so any template can be used.
2. "Connection establishment as in the Lecture to Note Converter app" is taken to mean a pluggable AI provider layer: the user picks a free, local or paid model and connects with their own key or plan. Section 7.2 describes it. Confirm the details from that project.
3. Target user for version 1 is the owner and their team, then other QA teams.

## 5. Inputs

| Input | Required | Notes |
| --- | --- | --- |
| Application URL | Optional | Must be on the environment allowlist (test, QA, staging) |
| Requirement documents (BRD, business rules, specs) | One of documents or dev repo is required | Multiple files: PDF, DOCX, XLSX, MD, TXT |
| Dev repo URL | One of documents or dev repo is required | Read-only access |
| QA automation repo URL | Optional | If absent, the framework wizard creates a new framework |
| Client and product scope | Required for multi-client codebases | Example: client "ABC Insurance", product "Motor" |
| App type | Required | Web, API or both |
| Postman collection and environment file | Required for API testing | Environment secrets are masked |
| Test case template (Excel) | Optional | Default template used if absent |
| AI provider connection | Required | Free, local, own API key or subscription plan |

Validation rule: a project cannot start test design unless at least one of requirement documents or dev repo is provided.

## 6. Architecture

```mermaid
flowchart TD
    UI[Web app: project wizard, review screens] --> API[Backend API]
    API --> ORCH[Workflow orchestrator]
    ORCH --> CONN[Connectors: GitHub, GitLab, Bitbucket, Azure DevOps]
    ORCH --> AIL[AI provider layer]
    ORCH --> ING[Ingestion and knowledge base]
    ING --> REQ[Requirements agent]
    REQ --> TD[Test design agent]
    ING --> CR[Code review agent]
    ING --> FA[Framework analysis agent]
    TD --> EXP[Exploration agent]
    FA --> GEN[Script generation agent]
    EXP --> GEN
    GEN --> EXE[Execution and stabilization agent]
    EXE --> REP[Reports and exports]
    TD --> REP
    CR --> REP
```

Every agent calls models only through the AI provider layer, and reads code and documents only through the knowledge base.

## 7. Modules

### 7.1 Connectors (version control)

1. Providers: GitHub, GitLab, Bitbucket, Azure DevOps. Start with GitHub, add the others in phase 5.
2. Sign-in through each provider's OAuth app flow in the browser. Never ask users to paste passwords.
3. Scopes: read-only on the dev repo. On the QA repo, write access only to create branches and pull requests.
4. Tokens are encrypted at rest and can be revoked from the settings screen.
5. Generated code reaches the QA repo only through a pull request.

### 7.2 AI provider layer

All agents call models through this layer only. It handles the connection, the model and effort choice, budgets and fallbacks.

#### 7.2.1 Connection options

| Option | How the user connects | Who pays |
| --- | --- | --- |
| GitHub Copilot (personal or company plan) | GitHub sign-in through the GitHub Copilot SDK (section 7.2.3) | The user's Copilot subscription |
| Own API key (BYOK) | Paste a key for a supported provider, stored encrypted | The key owner |
| Free hosted models | Sign in or free key, within the provider's free limits | Free tier |
| Local models | Point to a local server such as Ollama | No model fees |
| Self-hosted company model | Company endpoint and key | The company |

Rules:

1. Check each provider's terms before offering it. Many consumer chat subscriptions do not include API access for third-party apps.
2. One interface for all providers, so adding or swapping a provider never touches agent code.
3. A connection test runs on save: list models, send a short prompt, show the result.

#### 7.2.2 Model and effort selection

1. Model catalog: after connecting, the layer fetches the models the connection can use, where the provider exposes a list, and refreshes it daily. Otherwise the user types the model name.
2. Each model record keeps: name, context window, vision support, tool use support, effort support and price per token where known.
3. Effort levels: Low, Medium, High and Max. The layer maps them to each provider's own control (reasoning effort, thinking budget or output length). If a model has no effort control, the setting is shown as not supported and ignored.
4. Per-task defaults, editable per project and per run:

| Task | Model tier | Effort | Needs vision |
| --- | --- | --- | --- |
| Document extraction | Fast | Low | Only for scanned files |
| Code summarisation and indexing | Fast | Low | No |
| Requirements derivation from code | Strong | High | No |
| Pricing and rating rule extraction | Strong | High | No |
| Test case design | Strong | Medium to High | No |
| Suspected defect review | Strong | High | No |
| Page exploration and locator naming | Strong with vision | Medium | Yes |
| Script generation | Strong | Medium | No |
| Failure triage | Strong with vision | High | Yes, for screenshots |
| Excel export and formatting | No AI | Not used | No |

5. Cost estimate before each run: the layer estimates tokens and cost from the chosen model, effort and input size, and asks for confirmation above a set limit.
6. Context check: if an input is larger than the model's context window, the layer splits it (map and reduce) or asks the user to pick a larger model.
7. Fallbacks: on rate limits, quota exhaustion or errors, the layer retries with backoff, then switches to the fallback model set by the user. It never switches silently to a paid model the user did not approve.
8. Every AI call is logged with provider, model, effort, tokens, cost and duration, so results can be reproduced and audited.

#### 7.2.3 GitHub Copilot connection

The GitHub Copilot SDK lets an app use a person's Copilot subscription after they sign in with GitHub. It is in public preview, so features may change.

1. Sign-in: SpecPilot registers a GitHub App. The user signs in and authorises it, and SpecPilot passes the user access token to the SDK. Model keys are never handled by SpecPilot.
2. Billing: requests run on the signed-in user's Copilot plan. That can be a personal plan or a company Copilot Business or Enterprise seat. Company usage counts against the organisation's Copilot allowance.
3. Supported tokens: OAuth user tokens (gho_), GitHub App user tokens (ghu_) and fine-grained personal access tokens (github_pat_). Classic personal access tokens (ghp_) are not supported.
4. One sign-in, two uses: the same GitHub App can also serve as the GitHub repo connector (section 7.1), with separate permissions for repo access and Copilot use.
5. Company policy: for a company seat, the user confirms that their organisation allows Copilot use from third-party apps and that the code may be processed under the company's Copilot agreement. Admin model policies apply, so the model catalog shows only allowed models.
6. Tool restriction: the SDK can expose its own file system, Git and web tools by default. SpecPilot turns these off and gives the model only SpecPilot's own tools, which run inside the sandbox.
7. SDK languages: Java, Python, Node.js, Go and .NET SDKs exist, so the integration fits either backend choice in section 13.
8. No Copilot plan: the user falls back to BYOK, free or local models.

#### 7.2.4 Budgets and limits

1. Budget caps per project, per run and per day, with warnings at 80 percent.
2. Token and cost metering per task, shown on the run report.
3. Self-hosted or local model option for clients who cannot send code outside their network.

### 7.3 Ingestion and knowledge base

1. Document parsing: PDF, DOCX, XLSX, MD and TXT into sections with headings, tables and page references.
2. Code indexing: parse the repo with tree-sitter, build a symbol and call graph, and store embeddings for search.
3. Client and product scoping: map clients and products to code paths through config files, folder conventions, feature flags and rating tables. The user confirms the mapping.
4. Large codebases are processed in parts (map and reduce). The whole repo is never sent in one prompt.
5. Every extracted fact keeps a source reference: document page or file and line.

### 7.4 Requirements agent

1. With documents: extract requirements, business rules and calculations into a structured list with IDs.
2. Without documents: derive requirements, business rules and pricing calculations from code for the chosen client, product or feature.
3. Every derived item is marked DERIVED, with a confidence score and code references.
4. Pricing and rating: extract rate tables, factors, rounding and order of operations. Where a rate manual or table exists, it is the test oracle, not the code.
5. Output is saved as versioned documents (BRD, business rules, pricing specification) the user can edit.
6. Gate G1: the user approves derived requirements before test cases are generated from them.

### 7.5 Test design agent

1. Generates test cases per requirement with the coverage set in section 8.
2. Uses design techniques: equivalence partitioning, boundary value analysis, decision tables, state transitions and pairwise combinations.
3. Each case has detailed, executable steps, test data and expected results.
4. Builds a traceability matrix: requirement to test case.
5. Exports to Excel in the chosen template (section 9.3).

### 7.6 Code review agent (suspected defects)

1. Compares code behaviour with approved requirements and business rules.
2. Flags mismatches, missing validations, unhandled errors, calculation differences and common security weaknesses.
3. Each finding has: file and line, rule or requirement violated, evidence, severity and confidence.
4. Findings are suspected defects until a person confirms them (gate G5).

### 7.7 Framework analysis agent

1. Reads the QA repo: base classes, utilities, page objects, test scripts, data providers, config and reporting.
2. Builds a framework profile: language, build tool, runner, folder structure, naming rules, locator strategy, wait helpers and assertion style.
3. The profile drives all code generation. Reuses the POMForge style profile approach.
4. If no QA repo is given, the framework wizard (section 9.1) runs instead.

### 7.8 Exploration agent

1. Opens the application URL in Playwright on an allowlisted test environment only.
2. Captures network requests to learn each field's API name, data type, format and required flag.
3. Fills forms with valid data that matches those types, then records how the page responds.
4. Collects locators and builds page objects in the framework's style. This is the POMForge module.
5. Safety: no payment, deletion, email or other irreversible actions without user approval. Created test data is logged for cleanup.
6. Login, OTP and other verification steps follow section 7.13: stored test credentials first, otherwise the run pauses and asks the user.

### 7.9 Script generation agent

1. Web: test scripts built from approved test cases and generated page objects.
2. API: tests built from the Postman collection and environment file, in the framework's API library.
3. Uses existing utilities and base classes from the framework profile. Never duplicates them.
4. Passes quality gates before commit: style check, compile or lint, and a dry run.

### 7.10 Execution and stabilization agent

1. Runs the generated tests in an isolated container per language.
2. Classifies every failure into one of: product defect, test script defect, locator issue, test data issue, environment issue, flaky.
3. Fixes only test-side causes: locators, waits, test data and script logic.
4. Never changes an expected result or removes an assertion without user approval.
5. Product defects become draft bug reports with steps, evidence and screenshots.
6. Flakiness check: re-runs each test several times (default 3, configurable). Tests that pass and fail on the same build are marked flaky, then root-caused or quarantined.
7. Done means every failure is explained and every test-side issue is fixed. A run with open product defects is a correct result.
8. Steps waiting for credentials or an OTP (section 7.13) are marked Blocked, not Failed, and do not count as flaky.

### 7.11 Human review loop

1. Any step can export an Excel file with scenarios, steps and a Decision column (Approve, Modify, Reject) plus comments.
2. The user edits and uploads the file. The app applies the decisions and continues.
3. Review gates are listed in section 10.

### 7.12 Reports

1. Coverage report: requirements covered, by test type.
2. Run report: pass, fail and flaky counts with failure classes, plus model, effort, tokens and cost per task.
3. Defect report: confirmed and suspected defects.
4. Export to Excel, HTML and PDF. Push bugs to Jira or Azure Boards in a later phase.

### 7.13 Runtime credentials and OTP handling

When an agent reaches a login, OTP or other verification step, it uses a stored test credential if one is configured, and otherwise pauses and asks the user. Credentials and OTPs never reach the AI model.

#### 7.13.1 Credential sources, in order

1. Test accounts saved in the secrets store for that environment.
2. A saved login session (for example a Playwright storageState file), encrypted and with an expiry.
3. Ask the user at runtime.

#### 7.13.2 Detecting a verification step

The exploration and execution agents detect login and verification pages from password fields, OTP fields (for example autocomplete="one-time-code"), multi-factor URLs and page text. The agent then stops and does not guess values.

#### 7.13.3 Runtime prompt to the user

1. The run pauses, and the user gets an in-app prompt, with an optional email or push notification.
2. The prompt names the site, the environment, the field type (username, password, OTP, security answer) and why it is needed.
3. Input is masked. The value goes straight to the browser or test runner.
4. Values are never sent to an AI model, never written to logs, and masked in screenshots, videos and traces.
5. Passwords are not saved unless the user ticks "save to secrets store for this environment". OTPs are never saved.
6. OTP wait time is configurable, with a resend option. On timeout the step is marked Blocked, not Failed, and the run continues with other tests where possible.

#### 7.13.4 Unattended runs (CI or scheduled)

No one is there to type an OTP, so the project must use one of:

1. Test accounts with multi-factor turned off on the test environment.
2. A TOTP secret for a test account, stored in the secrets store, from which the framework generates codes.
3. A test mailbox or SMS testing service API that receives the OTP.

Tests that still need a person are skipped and reported as "needs human input".

#### 7.13.5 Safety rules

1. Stop after 2 failed login attempts (configurable) to avoid locking the account.
2. Never bypass CAPTCHA. Ask the team to turn it off or allowlist the test runner on the test environment, or ask the user to solve it.
3. Runtime credential prompts work only on allowlisted test environments.
4. Every prompt and its outcome is recorded in the audit log, without the values.

#### 7.13.6 Generated scripts

1. Scripts read credentials from environment variables or the framework's secret config, never hard-coded.
2. The framework gets an OTP provider interface with three implementations: manual prompt, TOTP generator and mailbox or SMS API.
3. The framework wizard asks which OTP method each environment uses.

## 8. Test coverage set

| Category | Examples |
| --- | --- |
| Positive | Valid end-to-end flows, valid data per field |
| Negative | Invalid formats, missing required fields, wrong types |
| Boundary and edge | Min and max lengths and values, empty, zero, special characters, Unicode, leap dates |
| Functional | Business rules, calculations, workflows, role-based access |
| Pricing and rating (domain) | Factor combinations, rounding, minimum premium, discounts, taxes |
| Security | Authentication, authorisation, session handling, injection inputs, XSS inputs, sensitive data exposure (OWASP Top 10 based) |
| Usability | Labels, error messages, navigation, field order |
| Accessibility | Keyboard use, labels, contrast (WCAG 2.1 AA based) |
| Compatibility | Browser and screen size combinations |
| Performance (basic) | Response-time checks on key pages and APIs |
| Integration and API | Status codes, schemas, contract checks, error responses |
| Data integrity | Values saved and shown correctly across screens and APIs |

## 9. Configuration rules

### 9.1 Framework wizard

The wizard asks for app type, then automation tool, then shows only the valid languages, build tools and API options.

| Automation tool | Languages | Build or package tool | Test runner | API testing |
| --- | --- | --- | --- | --- |
| Selenium | Java | Maven, Gradle | TestNG, JUnit 5 | Ask: REST Assured or Java HttpClient |
| Selenium | Python | pip, Poetry | pytest | Ask: requests or httpx |
| Selenium | JavaScript, TypeScript | npm, yarn, pnpm | Mocha, Jest | Ask: axios or SuperTest |
| Playwright | Java | Maven, Gradle | JUnit 5, TestNG | Built-in APIRequestContext, or REST Assured |
| Playwright | Python | pip, Poetry | pytest | Built-in APIRequestContext, or requests |
| Playwright | JavaScript, TypeScript | npm, yarn, pnpm | Playwright Test | Built-in request fixture |
| Cypress | JavaScript, TypeScript | npm, yarn, pnpm | Cypress runner | Built-in cy.request |

Rules:

1. Selenium has no API testing, so the API library question is mandatory.
2. Playwright and Cypress have built-in API support, so the API library question is optional.
3. API-only projects skip the UI tool and ask for language, build tool, runner and API library.

### 9.2 Client and product scope

1. The user picks a client and product from a list built from the codebase, or types them.
2. The scope filters code, documents, rules, pricing and test cases.
3. Pricing calculations are pulled only when the domain profile marks them as required (for example, insurance).

### 9.3 Test case template

Default columns: TC ID, Requirement ID, Module, Feature, Scenario, Test Case Title, Test Type, Priority, Preconditions, Test Data, Steps, Expected Result, Automation Candidate, Status, Decision, Comments.

A template mapping file links the user's own column names to these fields, so any Excel template works.

## 10. End-to-end workflow and gates

```mermaid
flowchart TD
    A[Create project and connect AI provider] --> B[Upload documents and or connect repos]
    B --> C[Pick client, product and app type]
    C --> D[Requirements agent]
    D --> G1{G1: approve requirements}
    G1 --> E[Test design agent and code review agent]
    E --> G2{G2: approve test cases via Excel}
    G2 --> F[Framework analysis or framework wizard]
    F --> G3{G3: confirm framework choice}
    G3 --> H[Exploration agent on test environment]
    H --> I[Script generation]
    I --> G4{G4: review pull request}
    G4 --> J[Execution and stabilization]
    J --> G5{G5: triage defects and flaky tests}
    G5 --> K[Final reports]
```

| Gate | Decision | Who |
| --- | --- | --- |
| G1 | Requirements and derived rules are correct | Business analyst or QA lead |
| G2 | Test cases are approved, modified or rejected | QA lead |
| G3 | Framework, language, build tool and API library | QA engineer |
| G4 | Generated page objects and scripts can merge | QA engineer |
| G5 | Suspected defects confirmed, flaky tests handled | QA engineer with developer |

## 11. Security, privacy and safety

1. Client code and documents may be confidential. Get written approval before sending them to any external model. Offer the self-hosted model option.
2. Mask personal data, credentials and tokens in documents, code, DOM and network captures before any model call.
3. Store repo tokens, API keys and Postman secrets encrypted, never in logs or prompts.
4. Environment allowlist for the exploration and execution agents. Block known production hosts.
5. Audit log of every agent action: what was read, generated, run and changed.
6. Least-privilege repo access as in section 7.1.
7. Runtime credentials and OTPs follow section 7.13: masked input, never sent to a model, never logged, OTPs never stored.
8. GitHub Copilot SDK built-in tools are turned off. Models use only SpecPilot's sandboxed tools.
9. Company Copilot seats are used only where the organisation's policy allows third-party app access.

## 12. Data model (core entities)

Project, Connection, AIProviderConnection, ModelCatalogEntry, TaskModelSetting (task, model, effort, fallback), AICallLog, Budget, Repository, Document, Requirement, BusinessRule, PricingRule, TestCase, TestStep, SuspectedDefect, FrameworkProfile, PageObject, Script, Run, Result, FailureClassification, ReviewDecision, Environment, TestAccountRef (pointer to the secrets store, never the value), RuntimePrompt (type, status, timeout, no value), AuditEvent.

## 13. Proposed tech stack

| Area | Choice | Reason |
| --- | --- | --- |
| Backend | Python with FastAPI | Strong AI and document parsing ecosystem |
| Background jobs | Celery or RQ with Redis | Long-running agent tasks |
| Database | PostgreSQL with pgvector | Relational data and embeddings in one place |
| Frontend | React with TypeScript | Wizard, review and report screens |
| Document parsing | pdfplumber, python-docx, openpyxl | PDF, Word and Excel input |
| Code parsing | tree-sitter | Many languages with one parser |
| Exploration | Playwright for Python | Browser control and network capture |
| Test execution | Docker containers per language | Isolation and clean runs |
| Excel export | openpyxl | Template-based output |
| Secrets | Encrypted store or HashiCorp Vault | Tokens and keys |

Open decision: Java with Spring Boot is the alternative if staying in one language matters more than AI library support.

## 14. Roadmap

Each phase ships something usable on its own. A phase starts only when the previous gate is met.

| Phase | Scope | Exit gate |
| --- | --- | --- |
| 1. Requirements to test cases | Document upload, AI provider layer with model catalog, per-task model and effort, budgets, GitHub Copilot connection and BYOK, requirements agent, test design agent, Excel export with template mapping, Excel review round trip | Pilot on 3 real features, where the reviewer accepts most cases without rewriting them |
| 2. Code intelligence | GitHub connector, code index, client and product scope, derived requirements, suspected defects, framework analysis | Derived rules for one client and product confirmed by an SME |
| 3. Exploration and page objects | Exploration agent, network capture, field typing, POMForge page objects, runtime credential and OTP prompts, saved sessions | Page objects pass locator checks and compile on 10 real pages |
| 4. Scripts and execution | Script generation for Java with Playwright, OTP provider interface, execution, failure triage, flakiness checks | Every failure in a pilot run classified correctly by a reviewer |
| 5. Breadth | Framework wizard for all combinations, API tests from Postman, GitLab, Bitbucket, Azure DevOps, Jira push, domain packs | Two external teams use it on real projects |

## 15. Metrics

| Metric | Measure |
| --- | --- |
| Test case acceptance | Share of generated cases approved without edits |
| Coverage | Requirements with at least one test case, by category |
| Derived rule accuracy | Share of derived rules confirmed by an SME |
| Suspected defect precision | Share of suspected defects confirmed as real |
| Locator validity | Share of locators passing checks on first try |
| Script pass on first run | Share of scripts passing without fixes |
| Triage accuracy | Share of failures classified correctly |
| Time saved | Hours per feature compared with the manual baseline |
| Cost | Model cost per feature and per run |

Targets are set after the first pilot gives a baseline.

## 16. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Scope too large for one builder | Phased plan, each phase useful alone |
| Tests confirm code bugs when built only from code | DERIVED label, SME approval, independent oracle for pricing |
| Agent hides defects to get a green report | Strict rule: no assertion or expected result changes without approval |
| False positives in suspected defects | Evidence and confidence per finding, human triage |
| Client code confidentiality | Written approval, masking, self-hosted model option |
| Agent harms a real environment | Allowlist, production block, approval for irreversible actions |
| Large codebases exceed model context | Code index, scoping, map and reduce processing |
| Model cost grows with repo size | Model routing, caching, budget caps |
| Strong competitors | Focus on adapting to existing frameworks and domain packs |
| GitHub Copilot SDK is in public preview and may change | Keep it behind the provider interface, with BYOK as fallback |
| Company blocks Copilot use from third-party apps | Policy check at connection time, BYOK or self-hosted model as alternatives |
| Wrong model or effort choice raises cost or lowers quality | Per-task defaults, cost estimate before runs, metrics per model |
| Credentials or OTPs leak through logs, prompts or screenshots | Masked input, never sent to models, masking in all artifacts, audit without values |
| Unattended runs stall on OTP | TOTP or test mailbox options, Blocked status, "needs human input" report |
| Repeated failed logins lock test accounts | Stop after 2 failed attempts |

## 17. Market position

Many funded products already generate tests from requirements and run them, for example Tricentis, Testsigma, Autify, AcceliQA, Virtuoso and MuukTest. SpecPilot competes on:

1. Adapting to the team's existing in-house framework instead of a new platform.
2. Bring-your-own model and a self-hosted option for confidential codebases.
3. Domain packs, starting with insurance rating and business rules.
4. Excel-first review that fits how QA teams already work.

Selling path: use it internally, publish phase 1 as a standalone product, then sell team licences with the self-hosted option.

## 18. Working conventions for AI assistants

These rules apply when this file is loaded as project context.

1. This plan is the source of truth for scope, phases and rules. Flag requests that conflict with it.
2. Build in phase order. Do not start a phase before the previous exit gate is met.
3. Never change expected results or remove assertions to make tests pass.
4. Label anything derived from code as DERIVED with source references.
5. Keep all model calls behind the AI provider layer interface.
6. Never place real credentials, tokens or personal data in code, prompts, logs or test data.
7. Write tests first for core logic: parsers, scoping, coverage rules, failure classification.
8. Small, reviewable changes. One module or feature per change.
9. Reuse POMForge for page object generation in phase 3.

## 19. Open decisions

- [ ] Final product name: SpecPilot recommended, after domain and trademark checks (section 0).
- [ ] Test case template: attach the real template to replace the default columns.
- [ ] Exact AI connection model from the Lecture to Note Converter project.
- [ ] Backend language: Python (proposed) or Java.
- [ ] Hosting: SaaS, self-hosted or both for version 1.
- [ ] Which client and product to use for the phase 2 pilot, and approval to use its code with an AI model.
- [ ] Pricing for the standalone phase 1 product.
- [ ] Default model and effort per task for each supported provider, after the phase 1 pilot.
- [ ] Whether the company's GitHub organisation allows Copilot SDK use from third-party apps.
- [ ] OTP method per test environment: manual, TOTP, or test mailbox or SMS API.
- [ ] Default OTP wait time.

## 20. Glossary

1. BRD: Business Requirements Document.
2. Derived requirement: a requirement written from code, not from a business document.
3. Test oracle: the trusted source of the expected result.
4. Flaky test: a test that passes and fails on the same build without code changes.
5. Gate: a point where a person must approve before the workflow continues.
6. Framework profile: the learned conventions of an existing automation framework.

## Sources

1. Cypress TypeScript support: https://docs.cypress.io/app/tooling/typescript-support
2. Tricentis agentic quality platform: https://www.tricentis.com/blog/enterprise-agentic-ai-quality-platform
3. Autify AI test case generation: https://autify.com/blog/ai-test-case-generation
4. AcceliQA: https://www.accelirate.com/acceliqa/
5. GitHub Copilot SDK, GitHub OAuth setup: https://docs.github.com/en/copilot/how-tos/copilot-sdk/set-up-copilot-sdk/github-oauth
6. GitHub Copilot SDK, authentication methods: https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/authenticate
7. GitHub Copilot SDK repository: https://github.com/github/copilot-sdk
