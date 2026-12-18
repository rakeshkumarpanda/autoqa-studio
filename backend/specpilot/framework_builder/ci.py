"""CI files for the standard framework.

Rules from the review panel, applied to every CI system:
1. Install, test and upload are separate steps. The upload always runs, so the
   report is there when tests fail, which is when people need it most.
2. The test step keeps its exit code, so a failing run stays red.
3. The whole reports/ folder is uploaded under a unique name per run.
4. Images are pinned to the library version.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .builder import BuildOptions


def _images():
    from .builder import IMAGES
    return IMAGES


def plan(o: "BuildOptions") -> dict:
    """Install and test commands, image and needs for one stack."""
    images = _images()
    p: dict = {"selenium_service": o.tool == "selenium", "image": "", "install": [], "test": "", "browser_setup": []}
    if o.language in ("typescript", "javascript"):
        p["install"] = {
            "npm": ["if [ -f package-lock.json ]; then npm ci; else npm install --no-audit --no-fund; fi"],
            "yarn": ["corepack enable", "yarn install"],
            "pnpm": ["corepack enable", "pnpm install"],
        }[o.build_tool]
        p["test"] = {"npm": "npm test", "yarn": "yarn test", "pnpm": "pnpm test"}[o.build_tool]
        p["image"] = images["playwright-node"] if o.tool == "playwright" else images["cypress"] if o.tool == "cypress" else images["node"]
        p["lang_setup"] = "node"
        if o.tool == "playwright":
            p["browser_setup"] = ["npx playwright install --with-deps chromium"]
        if o.tool == "cypress":
            p["test"] += " -- --browser chrome" if o.build_tool == "npm" else " --browser chrome"
            p["browser_setup"] = []
    elif o.language == "python":
        poetry = o.build_tool == "poetry"
        p["install"] = ["pip install poetry", "poetry install"] if poetry else ["pip install -r requirements.txt"]
        p["test"] = ("poetry run " if poetry else "") + "pytest"
        p["image"] = images["playwright-python"] if o.tool == "playwright" else images["python"]
        p["lang_setup"] = "python"
        if o.tool == "playwright":
            p["browser_setup"] = [("poetry run " if poetry else "") + "python -m playwright install --with-deps chromium"]
    else:
        gradle = o.build_tool == "gradle"
        p["install"] = []
        p["test"] = "gradle test --no-daemon" if gradle else "mvn -B test"
        p["lang_setup"] = "java"
        if o.tool == "playwright" and not gradle:
            p["image"] = images["playwright-java"]
            p["browser_setup"] = ["mvn -B -q compile exec:java -e -Dexec.mainClass=com.microsoft.playwright.CLI -Dexec.args=\"install --with-deps chromium\""]
        elif o.tool == "playwright":
            p["image"] = images["gradle"]
            p["browser_setup"] = ["gradle installBrowsers --no-daemon"]
        else:
            p["image"] = images["gradle" if gradle else "maven"]
    # Playwright images already hold the browsers. Other images get them from browser_setup.
    p["image_has_browsers"] = p["image"].startswith("mcr.microsoft.com/playwright")
    return p


def ci_files(o: "BuildOptions") -> dict[str, str]:
    p = plan(o)
    out: dict[str, str] = {}
    makers = {"github": (".github/workflows/ui-tests.yml", github), "gitlab": (".gitlab-ci.yml", gitlab),
              "azure": ("azure-pipelines.yml", azure), "jenkins": ("Jenkinsfile", jenkins), "bitbucket": ("bitbucket-pipelines.yml", bitbucket)}
    for key in o.ci:
        path, maker = makers[key]
        out[path] = maker(o, p)
    return out


def _indent(lines: list[str], spaces: int) -> str:
    pad = " " * spaces
    return "\n".join(pad + line for line in lines)


def _shell_block(lines: list[str], spaces: int) -> str:
    return _indent([f"- {_yaml_str(c)}" for c in lines], spaces)


def _yaml_str(text: str) -> str:
    if any(c in text for c in ":#{}[]&*!|>'\"%@`") or text.startswith(("-", "?")):
        return "'" + text.replace("'", "''") + "'"
    return text


HEADER = "# Runs the UI tests and keeps the report as a download, even when tests fail.\n# Add TEST_USERNAME and TEST_PASSWORD as secret variables in your CI settings.\n"


def github(o: "BuildOptions", p: dict) -> str:
    container = p["image_has_browsers"]
    setup = {
        "node": ["      - uses: actions/setup-node@v4", "        with:", "          node-version: 22"],
        "python": ["      - uses: actions/setup-python@v5", "        with:", "          python-version: '3.12'"],
        "java": ["      - uses: actions/setup-java@v4", "        with:", "          distribution: temurin", "          java-version: '21'",
                 f"          cache: {'gradle' if o.build_tool == 'gradle' else 'maven'}"],
    }[p["lang_setup"]]
    if o.language == "java" and o.build_tool == "gradle":
        setup += ["      - uses: gradle/actions/setup-gradle@v4"]
    steps = ["      - uses: actions/checkout@v4"] + ([] if container else setup)
    install = p["install"] + ([] if container else p["browser_setup"])
    if install:
        steps += ["      - name: Install dependencies", "        run: |"] + [f"          {c}" for c in install]
    test_env = ["        env:", "          CI: 'true'", "          ENV: ${{ inputs.environment || 'qa' }}",
                "          TEST_USERNAME: ${{ secrets.TEST_USERNAME }}", "          TEST_PASSWORD: ${{ secrets.TEST_PASSWORD }}"]
    if container:
        test_env.append("          HOME: /root")
    lines = [HEADER.rstrip(), "name: UI tests", "", "on:", "  push:", "    branches: [main]", "  pull_request:", "  workflow_dispatch:",
             "    inputs:", "      environment:", "        description: Environment to test (dev, qa, staging)", "        default: qa", "",
             "permissions:", "  contents: read", "", "concurrency:", "  group: ui-tests-${{ github.ref }}", "  cancel-in-progress: true", "",
             "jobs:", "  ui-tests:", "    runs-on: ubuntu-latest", "    timeout-minutes: 60"]
    if container:
        lines += ["    container:", f"      image: {p['image']}", "      options: --ipc=host"]
    lines += ["    steps:"] + steps
    lines += ["      - name: Run tests", f"        run: {p['test']}"] + test_env
    lines += ["      - name: Upload report", "        if: ${{ !cancelled() }}", "        uses: actions/upload-artifact@v4", "        with:",
              "          name: test-report-${{ github.run_number }}-${{ github.run_attempt }}", "          path: reports/",
              "          if-no-files-found: warn", "          retention-days: 14"]
    if o.pages_job:
        lines += ["      - name: Prepare report for Pages", "        if: ${{ !cancelled() && github.ref == 'refs/heads/main' }}",
                  "        uses: actions/upload-pages-artifact@v3", "        with:", "          path: reports/", "",
                  "  publish-report:", "    # Publishes the report as a link. Turn on Pages (Settings, Pages, Source: GitHub Actions).",
                  "    # Pages sites are public unless your plan makes them private.",
                  "    needs: ui-tests", "    if: ${{ !cancelled() && github.ref == 'refs/heads/main' }}", "    runs-on: ubuntu-latest",
                  "    permissions:", "      pages: write", "      id-token: write", "    environment:", "      name: github-pages",
                  "      url: ${{ steps.deploy.outputs.page_url }}report.html", "    steps:", "      - id: deploy", "        uses: actions/deploy-pages@v4"]
    return "\n".join(lines) + "\n"


def gitlab(o: "BuildOptions", p: dict) -> str:
    image = p["image"]
    image_block = f"  image: {image}"
    services = ""
    env_extra = ""
    if p["selenium_service"]:
        services = f"  services:\n    - name: {_images()['selenium']}\n      alias: selenium\n"
        env_extra = "    GRID_URL: http://selenium:4444\n"
    before = p["install"] + ([] if p["image_has_browsers"] else p["browser_setup"])
    lines = HEADER + f"""
stages:
  - test{chr(10) + '  - publish' if o.pages_job else ''}

ui-tests:
  stage: test
{image_block}
{services}  variables:
    CI: 'true'
    ENV: qa
{env_extra}  script:
{_shell_block(before + [p['test']], 4)}
  artifacts:
    name: test-report-$CI_PIPELINE_ID
    when: always
    expire_in: 14 days
    paths:
      - reports/
    reports:
      junit: reports/junit.xml
"""
    if o.pages_job:
        lines += """
pages:
  # Publishes the report as a link on GitLab Pages for the default branch.
  stage: publish
  image: alpine:3.20
  needs:
    - job: ui-tests
      artifacts: true
  when: always
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
  script:
    - mkdir -p public && cp -r reports/* public/ && cp public/report.html public/index.html
  artifacts:
    paths:
      - public
"""
    return lines


def azure(o: "BuildOptions", p: dict) -> str:
    setup = {
        "node": "  - task: NodeTool@0\n    inputs:\n      versionSpec: '22.x'\n",
        "python": "  - task: UsePythonVersion@0\n    inputs:\n      versionSpec: '3.12'\n",
        "java": "  - task: JavaToolInstaller@0\n    inputs:\n      versionSpec: '21'\n      jdkArchitectureOption: x64\n      jdkSourceOption: PreInstalled\n",
    }[p["lang_setup"]]
    install = p["install"] + p["browser_setup"]
    install_step = ("  - script: |\n" + _indent(install, 6) + "\n    displayName: Install dependencies\n") if install else ""
    return HEADER + f"""
trigger:
  - main

pr:
  - main

parameters:
  - name: environment
    displayName: Environment to test
    default: qa
    values: [dev, qa, staging]

pool:
  vmImage: ubuntu-latest

steps:
{setup}{install_step}  - script: {p['test']}
    displayName: Run tests
    env:
      CI: 'true'
      ENV: ${{{{ parameters.environment }}}}
      TEST_USERNAME: $(TEST_USERNAME)
      TEST_PASSWORD: $(TEST_PASSWORD)

  - task: PublishTestResults@2
    displayName: Show results in the Tests tab
    condition: succeededOrFailed()
    inputs:
      testResultsFormat: JUnit
      testResultsFiles: reports/junit.xml
      failTaskOnFailedTests: false

  - task: PublishPipelineArtifact@1
    displayName: Upload report
    condition: succeededOrFailed()
    inputs:
      targetPath: reports
      artifact: test-report-$(Build.BuildId)-$(System.JobAttempt)
"""


def jenkins(o: "BuildOptions", p: dict) -> str:
    if p["selenium_service"]:
        agent = "    // The agent needs the language runtime and Chrome. Or set GRID_URL to your Selenium Grid.\n    agent any"
    else:
        agent = f"    agent {{\n        docker {{\n            image '{p['image']}'\n            args '--ipc=host'\n        }}\n    }}"
    steps = p["install"] + ([] if p["image_has_browsers"] else p["browser_setup"])
    install = "\n".join(f"                sh '{c.replace(chr(39), chr(92) + chr(39))}'" for c in steps) or "                echo 'Nothing to install'"
    return f"""// Runs the UI tests and keeps the report, even when tests fail.
// Add credentials with the IDs test-username and test-password (Secret text) in Jenkins.
// The report opens best from the archived zip. Jenkins blocks scripts in archived HTML by default.
pipeline {{
{agent}

    parameters {{
        choice(name: 'ENV', choices: ['qa', 'dev', 'staging'], description: 'Environment to test')
        string(name: 'GRID_URL', defaultValue: '', description: 'Optional remote grid')
    }}

    options {{
        timeout(time: 60, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '30'))
    }}

    environment {{
        CI = 'true'
        TEST_USERNAME = credentials('test-username')
        TEST_PASSWORD = credentials('test-password')
    }}

    stages {{
        stage('Install') {{
            steps {{
{install}
            }}
        }}
        stage('Test') {{
            steps {{
                sh '{p['test']}'
            }}
        }}
    }}

    post {{
        always {{
            junit allowEmptyResults: true, testResults: 'reports/junit.xml'
            zip zipFile: "test-report-${{env.BUILD_NUMBER}}.zip", dir: 'reports', archive: true, overwrite: true
            archiveArtifacts artifacts: 'reports/**', allowEmptyArchive: true
        }}
    }}
}}
"""


def bitbucket(o: "BuildOptions", p: dict) -> str:
    services = ""
    defs = ""
    env = "export CI=true ENV=${ENV:-qa}"
    if p["selenium_service"]:
        services = "        services:\n          - selenium\n"
        defs = f"""
definitions:
  services:
    selenium:
      image: {_images()['selenium']}
      memory: 2048
"""
        env += " GRID_URL=http://localhost:4444"
    script = p["install"] + ([] if p["image_has_browsers"] else p["browser_setup"]) + [env, p["test"]]
    # Bitbucket picks up JUnit results from test-results folders, so a copy is placed there.
    after = ["mkdir -p test-results && cp reports/junit.xml test-results/ 2>/dev/null || true"]
    return HEADER + f"""
image: {p['image']}
{defs}
pipelines:
  default:
    - step:
        name: UI tests
        size: 2x
{services}        script:
{_shell_block(script, 10)}
        after-script:
{_shell_block(after, 10)}
        artifacts:
          - reports/**
          - test-results/**
"""
