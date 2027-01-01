import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

type Section = { id: string; title: string; where: string; steps: string[] };

const SECTIONS: Section[] = [
  {
    id: 'start',
    title: '1. Start AutoQA Studio',
    where: 'Your computer',
    steps: [
      'Double-click AutoQAStudio.command on Mac, AutoQAStudio.bat on Windows or AutoQAStudio-Linux.sh on Linux.',
      'The first start installs what it needs in the background. This takes a few minutes once.',
      'Your browser opens AutoQA Studio at http://localhost:8000 by itself.',
      'To stop AutoQA Studio, close the window that the launcher opened.',
    ],
  },
  {
    id: 'ai',
    title: '2. Connect an AI (optional)',
    where: 'Left menu > AI providers and models',
    steps: [
      'Without an AI, AutoQA Studio uses its free built-in rule engine. Everything still works.',
      'In "Sign in with your AI plan", pick Claude, ChatGPT or Gemini.',
      'If the card says Not installed, click Install and wait about a minute, then click Check again.',
      'Click Connect. Your browser opens the provider\u2019s own sign-in page. Sign in with the plan you already pay for.',
      'Back in AutoQA Studio, click Check again. The card shows Ready.',
      'Choose Model and Effort, then click Use this. A quick test confirms the connection.',
      'To use an API key, GitHub Copilot, OpenRouter, Ollama or a company model instead, fill in "Other connections" lower on the same page.',
    ],
  },
  {
    id: 'git',
    title: '3. Connect Git (only if you use repositories)',
    where: 'Left menu > Git accounts',
    steps: [
      'Use "Sign in with OAuth" for GitHub, GitLab or Bitbucket, or add a fine-grained token.',
      'AutoQA Studio uses this to read the dev repo, read your existing QA framework and open pull requests.',
    ],
  },
  {
    id: 'project',
    title: '4. Create a project',
    where: 'Left menu > Projects > New project',
    steps: [
      'Step 1 of 4: enter the Project name, Client, Product, Domain and a short Description.',
      'Step 2 of 4: choose What will you test (web, API or both) and enter the Application URL of your test environment.',
      'Step 3 of 4: say where your automation framework is. Give a repository link, choose a folder on this computer, or let AutoQA Studio create a new framework in a folder you choose. You can also leave it open and choose later.',
      'Step 4 of 4: check the details and click Create project.',
      'The project opens on its Overview tab, which shows the gates G1 to G5 and the suggested order.',
    ],
  },
  {
    id: 'inputs',
    title: '5. Give AutoQA Studio its inputs',
    where: 'Project > Inputs tab',
    steps: [
      'Documents: click "Add requirement documents" (PDF, Word, Excel, Markdown or text). Pricing products can also use "Add rate table".',
      'Dev repository: paste the link of the application code, then click "Add and index".',
      'Automation framework: give the repository link, choose the folder, or create a new framework. Enter the name of the branch for the scripts and, if you want, the base branch. AutoQA Studio reads the whole framework and its coding rules.',
      'Coding standards: if your team has a standards document, add it with "Add coding standards". Written rules win over the style of the existing code, and the differences are shown on the Framework tab.',
      'If the folder is not a Git folder, AutoQA Studio asks before it sets up Git. If the folder has changes that are not committed, it lists the files, stops and touches nothing.',
      'Test environments (allowlist): click "Add environment", enter a name and the Base URL of the test site. AutoQA Studio never visits a site that is not on this list, and never production.',
      'On that environment, click "Set test account", enter the Username and Password, choose the OTP method if the site sends a code, then click "Save account". The details are encrypted and never sent to the AI.',
      'Full journey: the "Full journey" switch on each environment lets exploration and tests finish the whole flow, such as placing an order and reaching the confirmation page. It is on by default for test, QA and dev, off for staging and UAT, and never allowed on production.',
      'Test card: for payment steps, enter a sandbox test card (for example 4242 4242 4242 4242) with expiry, CVV and name on card in the same form. Real cards are refused. Card values are encrypted and reach the tests only as SP_CARD_* variables.',
      'To change saved details, click "Update account and card", type only the values you want to change and click "Save changes". A blank field keeps the saved value. Use "Delete sign-in details" or "Delete test card" to remove them.',
      'Postman collection: upload it here for API testing.',
      'Excel test case template (optional): upload your company template so exports use your columns.',
    ],
  },
  {
    id: 'generate',
    title: '6. Generate test cases in one click',
    where: 'Project > Inputs tab > Generate test cases (bottom of the page)',
    steps: [
      'AutoQA Studio picks the source in this order: 1. requirement documents, 2. the running app at its URL, 3. the dev repo implementation.',
      'The box above the button says which source it will use.',
      'For exploration, set "Most pages to visit" (25 by default). The browser signs in, follows menus and links, and records every screen.',
      'Leave "Use the three-agent panel" ticked when an AI is connected. Three AI testers work on your app: a functional analyst (business rules, flows, data), an adversarial tester (invalid and malicious input, boundaries, sessions, security) and a user advocate (usability, accessibility, error messages, devices). Each proposes scenarios the others missed, then they review each other and reject wrong or duplicate ones. The built-in rules always stay as the base, so the panel only adds coverage.',
      'Leave "Create the test cases right away" ticked to get requirements and test cases together. Untick it to review the requirements first.',
      'Each test case found by the panel says which agent found it in its comments.',
      'Click "Generate test cases" and watch the progress bar. When it finishes, use the link to open the test cases.',
      'To stop a long task, click Cancel next to its progress bar. AutoQA Studio stops the task and undoes what it changed: requirements, test cases, explored pages, generated script files and a half-finished test run. The project goes back to the stage it was in before. Actions already done on the test site itself, such as an order placed during Full journey, cannot be undone there.',
    ],
  },
  {
    id: 'g1',
    title: '7. Review requirements (gate G1)',
    where: 'Project > Requirements (G1) tab',
    steps: [
      'You can also generate here with "From documents", "Derive from code (DERIVED)" or "From app exploration (DERIVED)".',
      'DERIVED means the requirement came from code or from the app, not from a document. A subject matter expert should check it.',
      'Use the search box and filters, tick requirements, then click Approve or change the status.',
      'To review offline, click "Export for review (Excel)", fill in the decisions, then use "Import review decisions".',
    ],
  },
  {
    id: 'g2',
    title: '8. Review test cases (gate G2)',
    where: 'Project > Test cases (G2) tab',
    steps: [
      'Click "Generate test cases" if you did not create them in step 6. Only approved requirements are used.',
      'Open a test case to read its steps, test data and expected result.',
      'Every text (name), email, mobile number, number, date and file upload field gets the standard invalid value checklist, one test case per value, for example "username@@domain.com" or "29 February in a non leap year". Values whose rule depends on the business (such as country mobile prefixes) are marked manual so a person confirms the rule first.',
      'Mark each one Approve, Modify or Reject. Only approved and modified ones become scripts.',
      'Click "Export to Excel" to share them. The number on the button shows how many test cases will be exported.',
      'After an offline review, use "Import reviewed Excel".',
    ],
  },
  {
    id: 'code',
    title: '9. Dev repo scan (starts by itself)',
    where: 'Project > Automation tab',
    steps: [
      'When every test case has a decision, AutoQA Studio scans the dev repo against the approved test cases. Nothing needs to be clicked.',
      'Confirm the real issues and reject the others, one by one or all at once, then click Continue. Automation waits for this.',
      'A test case with a confirmed issue is still automated with the correct expected result. It fails until the developers fix the issue.',
      'When the dev repo is the only input, the test cases come from the code itself, so there is no scan.',
      'The Code review tab can still check the whole code at any time.',
    ],
  },
  {
    id: 'g3',
    title: '10. Choose the automation framework (gate G3)',
    where: 'Project > Framework (G3) tab',
    steps: [
      'If you added a QA repo, AutoQA Studio reads it and reuses its structure, base classes and utilities.',
      'Otherwise use the "New framework wizard": pick the Tool, language, Build tool, Test runner and Base package.',
      'Click "Confirm framework". Every generated framework follows widely used industry conventions and includes STANDARDS.md.',
    ],
  },
  {
    id: 'explore',
    title: '11. Explore the application (if not done in step 6)',
    where: 'Project > Exploration tab',
    steps: [
      'Check the Start URL and "Most pages to visit", then click "Start exploration".',
      'The browser signs in with the test account, follows menus and links, records each screen, ranks locators and captures API calls.',
      'It stops at CAPTCHA, stops after the allowed number of failed logins, and never clicks delete, pay or place-order actions.',
      'Each screen becomes a page object. The app is explored once and later steps reuse the result.',
      'With no documents, click "Generate requirements from these pages" here.',
    ],
  },
  {
    id: 'g4',
    title: '12. Automate (branch, scripts, run)',
    where: 'Project > Automation tab',
    steps: [
      'The list at the top shows what is done and what is still missing. Choose the Environment, then click "Start automation".',
      'The branch is created on this computer first. Then the page objects and tests are written in it and run.',
      'Your page objects and utilities are reused. When an existing file needs an addition, it is made directly and marked with a comment.',
      'Failing tests are repeated and every test runs once more at the end. AutoQA Studio stops when no flaky test and no false failure is left, or when it cannot fix more. Real issues may fail.',
      'Nothing is pushed. Without an automation framework chosen, the Scripts tab still works on its own and offers a zip.',
    ],
  },
  {
    id: 'g5',
    title: '13. Review the report and push',
    where: 'Project > Automation tab > Review and push',
    steps: [
      'Click "Open the execution report". Each test case shows its steps with the locator variable, the action and the value, then the logs and a screenshot of the last page. Passwords and codes are hidden.',
      'Look at "Existing files that were changed". View the changes, then click Keep or Undo.',
      'Click "Push the branch" when you are happy. Tick "Also open a pull request" if you want one. A new framework without a remote asks for its link here.',
      'To run again without writing scripts, use the Runs (G5) tab. Open a test there to see the same steps.',
      'A test case whose expected result cannot be proved automatically is listed as Not verified with the reason. It is never counted as passed.',
      'Made up emails and user names are new on every run. Write {{unique}} in the test data of a case when your own value must be new each time.',
    ],
  },
  {
    id: 'reports',
    title: '14. Reports, AI use and history',
    where: 'Project > Reports, AI models and Audit log tabs',
    steps: [
      'Reports: coverage from requirement to test case to script to result, plus the Excel workbook and HTML report.',
      'AI models: pick a model and effort for each task in this project, and set budgets.',
      'Audit log: every action, who did it and when. Passwords and codes are never shown.',
    ],
  },
  {
    id: 'manage',
    title: '15. Manage projects',
    where: 'Projects page, or the top right of any project',
    steps: [
      '"Remove from dashboard" hides a project. Use "Show removed projects" on the Projects page to restore it.',
      '"Delete permanently" asks you to type the project name, then removes the project and all its files.',
      'After deleting from inside a project you return to the Projects page.',
    ],
  },
  {
    id: 'framework-builder',
    title: '16. Build a framework on its own (no project needed)',
    where: 'Left menu > Framework builder',
    steps: [
      'Choose the Tool, Language, Build tool and Default browser. Only valid combinations are offered.',
      'Enter the Project name and the address of the application under test, and tick the CI systems you use.',
      'Keep "AutoQA standard framework" for the recommended structure, or pick "Describe your own structure" and write how your team wants it. The second option needs a connected AI.',
      'Click Download to get the zip. "What is inside" lists every file, and you can select one to read it.',
      'Unzip it and open README.md. Run the sample tests first: they use a public practice shop and need no setup.',
      'Push the folder to your repository. The CI file runs the tests and keeps reports/report.html as a downloadable artifact.',
    ],
  },
];

export default function HelpPage() {
  return (
    <>
      <h1>How to use AutoQA Studio</h1>
      <p className="muted">Follow the steps in order. Each step says where to click. You can come back here any time from "How to use" in the left menu.</p>
      <div className="card">
        <strong>Quick path with only an app URL and a login</strong>
        <ul className="help-list">
          <li>Projects &gt; New project: enter the name and the Application URL, then click Create project.</li>
          <li>Inputs tab &gt; Test environments: click Add environment and enter the same URL.</li>
          <li>On that environment, click Set test account, enter the username and password, then click Save account.</li>
          <li>Inputs tab &gt; Generate test cases: click Generate test cases. The app is explored and the test cases are created.</li>
          <li>Test cases (G2) tab: approve them, then click Export to Excel if needed.</li>
          <li>Framework (G3) tab: confirm a framework. Then Scripts (G4) tab: click Generate scripts.</li>
          <li>Runs (G5) tab: click Run tests.</li>
        </ul>
      </div>
      <div className="card">
        <strong>Contents</strong>
        <ul className="help-list">
          {SECTIONS.map((s) => <li key={s.id}><a href={`#help-${s.id}`} onClick={(e) => { e.preventDefault(); document.getElementById(`help-${s.id}`)?.scrollIntoView({ behavior: 'smooth' }); }}>{s.title}</a></li>)}
        </ul>
      </div>
      {SECTIONS.map((s) => (
        <section key={s.id} id={`help-${s.id}`} className="card">
          <h3 style={{ marginTop: 0 }}>{s.title}</h3>
          <div className="small muted">Where: {s.where}</div>
          <ul className="help-list">
            {s.steps.map((t) => <li key={t}>{t}</li>)}
          </ul>
        </section>
      ))}
    </>
  );
}

const SEEN_KEY = 'specpilot.helpSeen.v1';

/** Shown once on the home screen the first time AutoQA Studio opens. */
export function FirstRunPopup() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    try {
      if (!localStorage.getItem(SEEN_KEY)) setOpen(true);
    } catch {
      /* private mode: skip */
    }
  }, []);
  const close = () => {
    try { localStorage.setItem(SEEN_KEY, '1'); } catch { /* ignore */ }
    setOpen(false);
  };
  if (!open) return null;
  return (
    <div className="modal-back" role="dialog" aria-modal="true" aria-labelledby="welcome-title">
      <div className="modal">
        <h2 id="welcome-title" style={{ marginTop: 0 }}>Welcome to AutoQA Studio</h2>
        <p>AutoQA Studio turns your requirements, code or running app into test cases, automation scripts and test runs. Here is where each job happens:</p>
        <ul className="help-list">
          <li>Left menu &gt; Projects: create and open projects.</li>
          <li>Left menu &gt; AI providers and models: sign in with Claude, ChatGPT or Gemini (optional).</li>
          <li>Project &gt; Inputs: documents, repos, the test site, the test account, and one-click Generate test cases.</li>
          <li>Project &gt; Requirements (G1) and Test cases (G2): review and approve.</li>
          <li>Project &gt; Framework (G3), Exploration, Scripts (G4): build the automation.</li>
          <li>Project &gt; Runs (G5) and Reports: run tests and share results.</li>
        </ul>
        <p className="small muted">The full step-by-step guide is always under "How to use" in the left menu.</p>
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button onClick={close}>Close</button>
          <Link to="/help" onClick={close}><button className="primary">Open the step-by-step guide</button></Link>
        </div>
      </div>
    </div>
  );
}
