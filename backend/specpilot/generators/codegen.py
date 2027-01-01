"""Code generation for every framework combination in the wizard (plan 9.1).

Output follows the framework profile: language, tool, runner, folders,
naming, base classes and locator strategy. Credentials always come from
environment variables, never from code. Every framework gets the OTP
provider interface with manual, TOTP and mailbox implementations (7.13.6).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from functools import wraps
from string import Template

from .naming import camel, comment_safe, java_str, js_str, pascal, py_str, snake, unique

AUTOMATABLE = {"Positive", "Negative", "Boundary and edge", "Functional", "Pricing and rating", "Data integrity", "Security", "Integration and API"}
ERROR_SELECTOR = "[role=alert], .error, .invalid-feedback, .field-error, [aria-invalid=true]"
# Pages often keep an empty, hidden error box in the markup. Only visible errors count.
ERROR_SELECTOR_VISIBLE = ", ".join(f"{part.strip()}:visible" for part in ERROR_SELECTOR.split(","))


# After a submit, valid input must not leave an error on screen or a field the browser refused.
# :user-invalid only matches fields the user has tried to send, so an empty form on the next page does not count.
ACCEPT_SELECTOR = ("[role=alert]:not([class*=success i]):not([class*=info i]), .error, .invalid-feedback, .field-error, [aria-invalid=true], "
                   "input:user-invalid, select:user-invalid, textarea:user-invalid")
ACCEPT_SELECTOR_VISIBLE = ", ".join(f"{part.strip()}:visible" for part in ACCEPT_SELECTOR.split(","))
# Many apps show "Contact saved" in the same alert box as their errors. A message that only reports success is no error.
SUCCESS_TEXT = (r"^(?![\s\S]*\b(not|error|fail(ed|ure)?|invalid|required|must|cannot|unable|wrong|missing)\b)(?![\s\S]*n['\u2019]t\b)"
                r"[\s\S]*\b(success(ful|fully)?|saved|added|updated|created|submitted|sent|thanks|thank you|welcome|confirmed|completed|deleted|removed|signed in|logged in)\b")
SQL_ERROR = "SQL|syntax error|stack trace|Traceback|Internal Server Error"
NOT_VERIFIED = "Not verified: "


@dataclass
class GenFile:
    path: str
    code: str
    kind: str = "support"  # support | page | web | api
    cases: list = field(default_factory=list)
    unverified: dict = field(default_factory=dict)  # test case key -> why no test can check its expected result


def T(s: str, **kw) -> str:
    return Template(s).substitute(**kw).lstrip("\n")


def family(profile: dict) -> str:
    tool = profile.get("tool") or "api"
    lang = profile.get("language") or "typescript"
    return f"{tool}-{lang}"


def ext(profile: dict) -> str:
    return {"typescript": "ts", "javascript": "js", "python": "py", "java": "java"}.get(profile.get("language", ""), "ts")


def java_pkg(profile: dict) -> str:
    return profile.get("base_package") or "com.specpilot.qa"


def java_dir(profile: dict, sub: str) -> str:
    return "src/test/java/" + java_pkg(profile).replace(".", "/") + (f"/{sub}" if sub else "")


#: Classes the standard framework already defines in its pages folder.
STANDARD_CLASSES = {"BasePage", "LoginPage", "AppBasePage", "AppAppBasePage"}


def standard(profile: dict) -> bool:
    """True when the project uses the AutoQA Studio standard framework (Framework builder layout)."""
    return bool(profile.get("standard"))


def main_java_dir(profile: dict, sub: str) -> str:
    return "src/main/java/" + java_pkg(profile).replace(".", "/") + (f"/{sub}" if sub else "")


def page_dir(profile: dict) -> str:
    if standard(profile):
        lang = profile.get("language")
        if lang == "java":
            return main_java_dir(profile, "pages")
        return "framework/pages" if lang == "python" else "src/pages"
    if profile.get("folders", {}).get("page_objects"):
        return profile["folders"]["page_objects"]
    lang = profile.get("language")
    if profile.get("tool") == "cypress":
        return "cypress/support/pages"
    if lang == "java":
        return java_dir(profile, "pages")
    if lang == "python":
        return "pages"
    return "src/pages"


def test_dir(profile: dict) -> str:
    if standard(profile):
        if profile.get("tool") == "cypress":
            return "cypress/e2e"
        return java_dir(profile, "tests") if profile.get("language") == "java" else "tests"
    if profile.get("folders", {}).get("tests"):
        return profile["folders"]["tests"]
    lang = profile.get("language")
    if profile.get("tool") == "cypress":
        return "cypress/e2e"
    if lang == "java":
        return java_dir(profile, "tests")
    if lang == "python":
        return "tests"
    return "tests"


def feature_dir(profile: dict, feature: str) -> str:
    """Standard projects keep each feature's tests in its own folder (tests/<feature>/)."""
    if not standard(profile):
        return test_dir(profile)
    if profile.get("language") == "java":
        return f"{test_dir(profile)}/{snake(feature, 'feature').replace('_', '')}"
    if profile.get("language") == "python":
        return f"{test_dir(profile)}/{snake(feature, 'feature')}"
    return f"{test_dir(profile)}/{snake(feature, 'feature').replace('_', '-')}"


def java_test_pkg(folder: str) -> str:
    return folder.split("src/test/java/", 1)[1].replace("/", ".")


def network_path(profile: dict) -> str:
    """The helper that runs a click and waits for the requests it starts."""
    lang = profile.get("language")
    if profile.get("tool") == "cypress":
        return f"cypress/support/network.{ext(profile)}"
    if lang == "java":
        return (main_java_dir if standard(profile) else java_dir)(profile, "support") + "/Network.java"
    if lang == "python":
        return ("framework/support" if standard(profile) else "support") + "/network.py"
    return f"src/support/network.{ext(profile)}"


def page_file(cls: str, profile: dict) -> str:
    """File name (no extension) of a page object. Standard TS and JS projects use kebab case."""
    if standard(profile) and profile.get("language") in ("typescript", "javascript"):
        return snake(cls).replace("_", "-")
    return cls


def support_module(profile: dict) -> str:
    return "framework.support" if standard(profile) else "support"


def page_class(name: str, profile: dict) -> str:
    suffix = profile.get("naming", {}).get("page_suffix", "Page")
    base = pascal(name, "Home")
    cls = base if base.endswith(suffix) else base + suffix
    if standard(profile) and cls in STANDARD_CLASSES:
        # The standard framework already has a class with this name. Keep both: the generated one gets an App prefix.
        cls = "App" + cls
    while cls in (profile.get("taken_classes") or ()):  # a class of the existing repository has this name
        cls = "App" + cls
    return cls


def base_page(profile: dict) -> tuple[str, str]:
    """Return (class name, import path or package) of the base page to extend."""
    for b in profile.get("base_classes", []):
        if re.search(r"(?i)page", b["name"]):
            return b["name"], b["path"]
    return "BasePage", ""


# --------------------------------------------------------------------------- locators


def locator_expr(el: dict, profile: dict) -> str:
    loc = el.get("locator") or {}
    strategy, value = loc.get("strategy", "css"), loc.get("value", "")
    tool, lang = profile.get("tool"), profile.get("language")
    css = {"testid": f"[data-testid=\"{value}\"]", "id": f"#{value}", "name": f"[name=\"{value}\"]", "css": value}.get(strategy)
    if strategy in ("testattr",):
        css = value
    if tool == "playwright":
        if lang in ("typescript", "javascript"):
            if strategy == "testid":
                return f"page.getByTestId({js_str(value)})"
            if strategy == "role":
                return f"page.getByRole({js_str(loc.get('role', 'button'))}, {{ name: {js_str(loc.get('name', value))} }})"
            if strategy == "label":
                return f"page.getByLabel({js_str(value)})"
            if strategy == "xpath":
                return f"page.locator({js_str('xpath=' + value)})"
            return f"page.locator({js_str(css or value)})"
        if lang == "python":
            if strategy == "testid":
                return f"page.get_by_test_id({py_str(value)})"
            if strategy == "role":
                return f"page.get_by_role({py_str(loc.get('role', 'button'))}, name={py_str(loc.get('name', value))})"
            if strategy == "label":
                return f"page.get_by_label({py_str(value)})"
            if strategy == "xpath":
                return f"page.locator({py_str('xpath=' + value)})"
            return f"page.locator({py_str(css or value)})"
        if lang == "java":
            if strategy == "testid":
                return f"page.getByTestId({java_str(value)})"
            if strategy == "role":
                return f"page.getByRole(AriaRole.{loc.get('role', 'button').upper()}, new Page.GetByRoleOptions().setName({java_str(loc.get('name', value))}))"
            if strategy == "label":
                return f"page.getByLabel({java_str(value)})"
            if strategy == "xpath":
                return f"page.locator({java_str('xpath=' + value)})"
            return f"page.locator({java_str(css or value)})"
    if tool == "cypress":
        if strategy == "xpath":
            return f"cy.xpath({js_str(value)})"
        if strategy == "role":
            return f"cy.contains({js_str(loc.get('name', value))})"
        if strategy == "label":
            return f"cy.contains('label', {js_str(value)}).invoke('attr', 'for').then((id) => cy.get('#' + id))"
        return f"cy.get({js_str(css or value)})"
    # selenium
    if strategy == "role":
        strategy, value = "xpath", f"//*[@role='{loc.get('role', 'button')}' or self::{loc.get('role', 'button')}][normalize-space()='{loc.get('name', value)}']"
    if strategy == "label":
        strategy, value = "xpath", f"//*[@id=//label[normalize-space()='{value}']/@for]"
    if lang == "java":
        if strategy == "id":
            return f"By.id({java_str(value)})"
        if strategy == "name":
            return f"By.name({java_str(value)})"
        if strategy == "xpath":
            return f"By.xpath({java_str(value)})"
        return f"By.cssSelector({java_str(css or value)})"
    if lang == "python":
        by = {"id": "By.ID", "name": "By.NAME", "xpath": "By.XPATH"}.get(strategy, "By.CSS_SELECTOR")
        return f"({by}, {py_str(value if strategy in ('id', 'name', 'xpath') else (css or value))})"
    by = {"id": "By.id", "name": "By.name", "xpath": "By.xpath"}.get(strategy, "By.css")
    return f"{by}({js_str(value if strategy in ('id', 'name', 'xpath') else (css or value))})"


def _fields(elements: list[dict]) -> list[dict]:
    names = unique([camel(e.get("name") or e.get("label") or e.get("kind", "field")) for e in elements])
    out = []
    for e, n in zip(elements, names):
        e = dict(e)
        e["ident"] = n
        e["snake"] = snake(n)
        out.append(e)
    return out


def _fillable(e: dict) -> bool:
    return e.get("kind") in ("input", "textarea", "select") and e.get("data_type") not in ("checkbox", "radio", "file", "hidden", "submit", "button")


def _submit(fields: list[dict]) -> dict | None:
    buttons = [e for e in fields if e.get("kind") == "button" and not e.get("irreversible")]
    for b in buttons:
        if re.search(r"(?i)submit|save|continue|next|search|sign in|log ?in|calculate|quote|apply|create|add", b.get("label", "") + b.get("name", "")):
            return b
    return buttons[0] if buttons else None


def env_name(e: dict) -> str:
    return "SP_" + snake(e.get("name") or e.get("label") or "secret").upper()


# --------------------------------------------------------------------------- fresh data

#: Stands for a value that is new on every run. It also works in the test data of a test case.
UNIQUE = "{{unique}}"
_SAMPLE_EMAIL = re.compile(r"specpilot\.\d+@example\.test")
_ONE_OF_A_KIND = re.compile(r"(?i)\b(user ?name|user ?id|login ?(name|id)|nick ?name|(project|team|company|organi[sz]ation|group|product|item|category|campaign|workspace|board|list|task|event|policy|record|file) ?name|title)\b")


def _fresh_sample(f: dict, value: str) -> str:
    """A made up user name or record name often has to be unique, so a second run would be refused with a fixed one."""
    words = f"{f.get('label') or ''} {(f.get('name') or '')}".replace("_", " ")
    limit = str(f.get("maxlength") or "")
    if (not value or value != str(f.get("sample") or "") or f.get("kind") == "select" or f.get("data_type") not in ("text", "", None) or f.get("pattern")
            or (limit.isdigit() and int(limit) < len(value) + 16) or not _ONE_OF_A_KIND.search(words)):
        return value
    return re.sub(r"\s+", "", value).lower() + UNIQUE if re.search(r"(?i)user|login|nick", words) else f"{value} {UNIQUE}"


def fresh_values(make):
    """Turn every made up email, and every ``{{unique}}`` marker, into a value that is new on each run."""
    @wraps(make)
    def wrapped(*args, **kw):
        f, profile = make(*args, **kw), kw.get("profile") or args[-1]
        lang, std = profile.get("language"), standard(profile)
        call = {"java": "RandomUtils.uniqueSuffix()" if std else "java.util.UUID.randomUUID().toString().substring(0, 8)",
                "python": "unique_suffix()" if std else "uuid.uuid4().hex[:8]"}.get(lang, "uniqueSuffix()" if std else "Math.random().toString(36).slice(2, 10)")
        literal = re.compile(r"""(['"])((?:\\.|(?!\1).)*?)\{\{unique\}\}((?:\\.|(?!\1).)*)\1""")
        out, used = [], False
        for line in f.code.split("\n"):
            if not line.lstrip().startswith(("//", "#", "*", "/*")):
                line = _SAMPLE_EMAIL.sub(f"specpilot.{UNIQUE}@example.test", line)
                while (m := literal.search(line)):
                    q, before, after = m.groups()
                    parts = ([f"{q}{before}{q}"] if before else []) + [call] + ([f"{q}{after}{q}"] if after else [])
                    line, used = line[: m.start()] + " + ".join(parts) + line[m.end():], True
            out.append(line)
        if not used:
            return f
        code = "\n".join(out)
        if lang == "java" and std:
            code = re.sub(r"^(package [\w.]+;\n)", rf"\1\nimport {java_pkg(profile)}.utils.RandomUtils;", code, count=1, flags=re.M)
        elif lang == "python":
            line = "from framework.utils.random_utils import unique_suffix" if std else "import uuid"
            code = re.sub(r"^(?=(?:import|from) (?!__future__))", line + "\n", code, count=1, flags=re.M)
        elif std:
            module = _rel_import(f.path.rsplit("/", 1)[0], "src/utils/random-utils")
            es = lang == "typescript" or profile.get("tool") == "cypress"
            code = (f"import {{ uniqueSuffix }} from '{module}';\n" if es else f"const {{ uniqueSuffix }} = require('{module}');\n") + code
        return replace(f, code=code)
    return wrapped


# --------------------------------------------------------------------------- page objects


def _setup_steps(setup: list | None) -> list[tuple[str, str]]:
    """Clicks recorded by exploration that put the app in the state a screen needs."""
    out = []
    for st in setup or []:
        if isinstance(st, dict) and st.get("css") and st.get("path"):
            out.append((str(st["path"]), str(st["css"])))
    return out[:3]


def _cy_setup(cls: str, steps: list[tuple[str, str]]) -> str:
    """Cypress: replay recorded setup clicks when the app redirects away from the screen."""
    if not steps:
        return ""
    arr = ", ".join("[" + js_str(a) + ", " + js_str(b) + "]" for a, b in steps)
    return ("\n    // Steps that put the app in the state this screen needs (recorded by exploration). Missing elements are skipped."
            f"\n    [{arr}].forEach(([stepPath, css]) => {{\n      cy.visit(stepPath);\n      cy.get('body').then(($b) => {{\n        if ($b.find(css).length) cy.get(css).first().click();\n      }});\n    }});\n    cy.visit({cls}.path);")


def page_object(name: str, url: str, elements: list[dict], profile: dict, setup: list | None = None) -> GenFile:
    fields = _fields(elements)
    steps = _setup_steps(setup) if profile.get("scaffold") else []
    setup_note = "Steps that put the app in the state this screen needs (recorded by exploration). Missing elements are skipped."
    cls = page_class(name, profile)
    tool, lang = profile.get("tool"), profile.get("language")
    base_name, base_path = base_page(profile)
    path_url = re.sub(r"^https?://[^/]+", "", url) or "/"
    if tool == "playwright" and lang in ("typescript", "javascript"):
        ts = lang == "typescript"
        imp = f"import {{ {base_name} }} from '{('./' + base_name) if not base_path else _rel_import(page_dir(profile), base_path)}';"
        decls = "\n".join(f"  readonly {f['ident']}{': Locator' if ts else ''};" if ts else "" for f in fields).strip("\n")
        inits = "\n".join(f"    this.{f['ident']} = {locator_expr(f, profile)};" for f in fields)
        actions = []
        for f in fields:
            if _fillable(f):
                if f.get("kind") == "select":
                    actions.append(f"  async select{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    await this.{f['ident']}.selectOption(value);\n  }}")
                else:
                    actions.append(f"  async fill{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    await this.{f['ident']}.fill(value);\n  }}")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"  async click{pascal(f['ident'])}() {{\n    await this.{f['ident']}.click();\n  }}")
        code = T("""
import { ${types}Page } from '@playwright/test';
${imp}

/** Page object for ${url}. Generated by AutoQA Studio from exploration. */
export class ${cls} extends ${base} {
  static readonly path = ${path};
${setup_decl}
${decls}

  constructor(page${pt}) {
    super(page);
${inits}
  }

  async open() {
    ${open_call}
  }

${actions}
}
""", types="Locator, " if ts else "", imp=imp, url=comment_safe(url), cls=cls, base=base_name, path=js_str(path_url), setup_decl=(f"  /** {setup_note} */\n  static readonly setup{': [string, string][]' if ts else ''} = [{', '.join('[' + js_str(a) + ', ' + js_str(b) + ']' for a, b in steps)}];" if steps else ""), open_call=(f"await this.goto({cls}.path{', ' + cls + '.setup' if steps else ''});" if profile.get("scaffold") else f"await this.page.goto({cls}.path);"), decls=decls if ts else "", pt=": Page" if ts else "", inits=inits, actions="\n\n".join(actions))
        if not ts:
            code = code.replace("import { Page } from '@playwright/test';\n", "")
        return GenFile(f"{page_dir(profile)}/{page_file(cls, profile)}.{ext(profile)}", code, "page")
    if tool == "playwright" and lang == "python":
        inits = "\n".join(f"        self.{f['snake']} = {locator_expr(f, profile)}" for f in fields)
        actions = []
        for f in fields:
            if _fillable(f):
                op = "select_option" if f.get("kind") == "select" else "fill"
                actions.append(f"    def {'select' if op == 'select_option' else 'fill'}_{f['snake']}(self, value: str) -> None:\n        self.{f['snake']}.{op}(value)")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"    def click_{f['snake']}(self) -> None:\n        self.{f['snake']}.click()")
        base_mod = "pages.base_page" if not base_path else base_path.replace("/", ".").removesuffix(".py")
        code = T('''
from playwright.sync_api import Page

from ${base_mod} import ${base}


class ${cls}(${base}):
    """Page object for ${url}. Generated by AutoQA Studio from exploration."""

    PATH = ${path}
${setup_decl}
    def __init__(self, page: Page) -> None:
        super().__init__(page)
${inits}

    def open(self) -> None:
        ${open_call}

${actions}
''', base_mod=base_mod, base=base_name, cls=cls, url=comment_safe(url), path=py_str(path_url), setup_decl=(f"    # {setup_note}\n    SETUP = [{', '.join('(' + py_str(a) + ', ' + py_str(b) + ')' for a, b in steps)}]\n" if steps else ""), open_call=("self.goto(self.PATH, self.SETUP)" if steps else "self.goto(self.PATH)") if profile.get("scaffold") else "self.page.goto(self.PATH)", inits=inits or "        pass", actions="\n\n".join(actions))
        return GenFile(f"{page_dir(profile)}/{snake(cls)}.py", code, "page")
    if tool == "playwright" and lang == "java":
        pkg = java_pkg(profile)
        decls = "\n".join(f"    public final Locator {f['ident']};" for f in fields)
        inits = "\n".join(f"        this.{f['ident']} = {locator_expr(f, profile)};" for f in fields)
        actions = []
        for f in fields:
            if _fillable(f):
                op = "selectOption" if f.get("kind") == "select" else "fill"
                actions.append(f"    public void {'select' if op == 'selectOption' else 'fill'}{pascal(f['ident'])}(String value) {{\n        {f['ident']}.{op}(value);\n    }}")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"    public void click{pascal(f['ident'])}() {{\n        {f['ident']}.click();\n    }}")
        code = T("""
package ${pkg}.pages;

import com.microsoft.playwright.Locator;
import com.microsoft.playwright.Page;
import com.microsoft.playwright.options.AriaRole;

/** Page object for ${url}. Generated by AutoQA Studio from exploration. */
public class ${cls} extends ${base} {
    public static final String PATH = ${path};
${setup_decl}
${decls}

    public ${cls}(Page page) {
        super(page);
${inits}
    }

    public void open() {
        ${open_call}
    }

${actions}
}
""", pkg=pkg, url=comment_safe(url), cls=cls, base=base_name, path=java_str(path_url), setup_decl=(f"    /** {setup_note} */\n    public static final String[][] SETUP = {{{', '.join('{' + java_str(a) + ', ' + java_str(b) + '}' for a, b in steps)}}};\n" if steps else ""), open_call=("goTo(PATH, SETUP);" if steps else "goTo(PATH);") if profile.get("scaffold") else "page.navigate(baseUrl() + PATH);", decls=decls, inits=inits, actions="\n\n".join(actions))
        return GenFile(f"{page_dir(profile)}/{cls}.java", code, "page")
    if tool == "cypress":
        ts = lang == "typescript"
        getters = "\n\n".join(f"  {f['ident']}() {{\n    return {locator_expr(f, profile)};\n  }}" for f in fields)
        actions = []
        for f in fields:
            if _fillable(f):
                if f.get("kind") == "select":
                    actions.append(f"  select{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    this.{f['ident']}().select(value);\n    return this;\n  }}")
                else:
                    actions.append(f"  fill{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    this.{f['ident']}().clear().type(value, {{ log: false }});\n    return this;\n  }}")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"  click{pascal(f['ident'])}() {{\n    this.{f['ident']}().click();\n    return this;\n  }}")
        code = T("""
/** Page object for ${url}. Generated by AutoQA Studio from exploration. */
export class ${cls} {
  static readonly path = ${path};

  open() {
    ${open_call}
    return this;
  }

${getters}

${actions}
}
""", url=comment_safe(url), cls=cls, path=js_str(path_url), open_call=f"cy.visit({cls}.path);\n    cy.loginIfNeeded();\n    cy.visit({cls}.path);" + _cy_setup(cls, steps) if profile.get("scaffold") else f"cy.visit({cls}.path);", getters=getters, actions="\n\n".join(actions))
        if not ts:
            code = code.replace("static readonly path", "static path")
        return GenFile(f"{page_dir(profile)}/{page_file(cls, profile)}.{ext(profile)}", code, "page")
    # selenium
    if lang == "java":
        pkg = java_pkg(profile)
        if profile.get("page_factory"):
            decls = "\n\n".join(f"    @FindBy({_findby(f)})\n    public WebElement {f['ident']};" for f in fields)
            inits = "        PageFactory.initElements(driver, this);"
            imports = "import org.openqa.selenium.WebElement;\nimport org.openqa.selenium.support.FindBy;\nimport org.openqa.selenium.support.PageFactory;"
            acc = lambda f: f["ident"]  # noqa: E731
        else:
            decls = "\n".join(f"    public static final By {f['ident'].upper() if False else f['ident']} = {locator_expr(f, profile)};" for f in fields)
            inits = ""
            imports = "import org.openqa.selenium.By;"
            # Standard projects pass the locator, so ElementActions waits, scrolls and retries the click.
            acc = (lambda f: f["ident"]) if standard(profile) else (lambda f: f"find({f['ident']})")  # noqa: E731
        actions = []
        for f in fields:
            if _fillable(f):
                if f.get("kind") == "select":
                    elem = f"find({f['ident']})" if standard(profile) and not profile.get("page_factory") else acc(f)
                    body = f"choose({f['ident']}, value);" if standard(profile) and not profile.get("page_factory") else f"new org.openqa.selenium.support.ui.Select({elem}).selectByVisibleText(value);"
                    actions.append(f"    public void select{pascal(f['ident'])}(String value) {{\n        {body}\n    }}")
                else:
                    actions.append(f"    public void fill{pascal(f['ident'])}(String value) {{\n        type({acc(f)}, value);\n    }}")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"    public void click{pascal(f['ident'])}() {{\n        click({acc(f)});\n    }}")
        code = T("""
package ${pkg}.pages;

import org.openqa.selenium.WebDriver;
${imports}

/** Page object for ${url}. Generated by AutoQA Studio from exploration. */
public class ${cls} extends ${base} {
    public static final String PATH = ${path};
${setup_decl}
${decls}

    public ${cls}(WebDriver driver) {
        super(driver);
${inits}
    }

    public void open() {
        ${open_call}
    }

${actions}
}
""", pkg=pkg, imports=imports, url=comment_safe(url), cls=cls, base=base_name, path=java_str(path_url), setup_decl=(f"    /** {setup_note} */\n    public static final String[][] SETUP = {{{', '.join('{' + java_str(a) + ', ' + java_str(b) + '}' for a, b in steps)}}};\n" if steps else ""), open_call=("goTo(PATH, SETUP);" if steps else "goTo(PATH);") if profile.get("scaffold") else "driver.get(baseUrl() + PATH);", decls=decls, inits=inits, actions="\n\n".join(actions))
        return GenFile(f"{page_dir(profile)}/{cls}.java", code, "page")
    if lang == "python":
        decls = "\n".join(f"    {f['snake'].upper()} = {locator_expr(f, profile)}" for f in fields)
        actions = []
        for f in fields:
            if _fillable(f):
                if f.get("kind") == "select":
                    body = f"self.choose(self.{f['snake'].upper()}, value)" if standard(profile) else f"Select(self.find(self.{f['snake'].upper()})).select_by_visible_text(value)"
                    actions.append(f"    def select_{f['snake']}(self, value: str) -> None:\n        {body}")
                else:
                    actions.append(f"    def fill_{f['snake']}(self, value: str) -> None:\n        self.type(self.{f['snake'].upper()}, value)")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"    def click_{f['snake']}(self) -> None:\n        self.click(self.{f['snake'].upper()})")
        code = T('''
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from ${base_mod} import ${base}


class ${cls}(${base}):
    """Page object for ${url}. Generated by AutoQA Studio from exploration."""

    PATH = ${path}
${setup_decl}${decls}

    def open(self) -> None:
        ${open_call}

${actions}
''', base_mod=("pages.base_page" if not base_path else base_path.replace("/", ".").removesuffix(".py")), base=base_name, cls=cls, url=comment_safe(url), path=py_str(path_url), setup_decl=(f"    # {setup_note}\n    SETUP = [{', '.join('(' + py_str(a) + ', ' + py_str(b) + ')' for a, b in steps)}]\n" if steps else ""), open_call=("self.goto(self.PATH, self.SETUP)" if steps else "self.goto(self.PATH)") if profile.get("scaffold") else "self.driver.get(self.base_url + self.PATH)", decls=decls, actions="\n\n".join(actions))
        return GenFile(f"{page_dir(profile)}/{snake(cls)}.py", code, "page")
    ts = lang == "typescript"
    decls = "\n".join(f"  static readonly {f['ident']} = {locator_expr(f, profile)};" if ts else f"  static {f['ident']} = {locator_expr(f, profile)};" for f in fields)
    actions = []
    for f in fields:
        if _fillable(f) and f.get("kind") == "select" and (standard(profile) or "taken_classes" in profile):
            actions.append(f"  async fill{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    await this.choose({cls}.{f['ident']}, value);\n  }}")
        elif _fillable(f):
            actions.append(f"  async fill{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    await this.type({cls}.{f['ident']}, value);\n  }}")
        elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
            actions.append(f"  async click{pascal(f['ident'])}() {{\n    await this.click({cls}.{f['ident']});\n  }}")
    base_imp = _rel_import(page_dir(profile), base_path) if base_path else "./BasePage"
    imp = f"import {{ By, WebDriver }} from 'selenium-webdriver';\nimport {{ {base_name} }} from '{base_imp}';" if ts else f"const {{ By }} = require('selenium-webdriver');\nconst {{ {base_name} }} = require('{base_imp}');"
    exp = "export class" if ts else "class"
    tail = "" if ts else f"\n\nmodule.exports = {{ {cls} }};\n"
    code = T("""
${imp}

/** Page object for ${url}. Generated by AutoQA Studio from exploration. */
${exp} ${cls} extends ${base} {
  static ${ro}path = ${path};
${setup_decl}
${decls}

  async open() {
    ${open_call}
  }

${actions}
}
""", imp=imp, url=comment_safe(url), exp=exp, cls=cls, base=base_name, ro="readonly " if ts else "", path=js_str(path_url), setup_decl=(f"  /** {setup_note} */\n  static {'readonly ' if ts else ''}setup{': [string, string][]' if ts else ''} = [{', '.join('[' + js_str(a) + ', ' + js_str(b) + ']' for a, b in steps)}];" if steps else ""), open_call=(f"await this.goto({cls}.path{', ' + cls + '.setup' if steps else ''});") if profile.get("scaffold") else f"await this.driver.get(this.baseUrl + {cls}.path);", decls=decls, actions="\n\n".join(actions)) + tail
    return GenFile(f"{page_dir(profile)}/{page_file(cls, profile)}.{ext(profile)}", code, "page")


def _findby(f: dict) -> str:
    loc = f.get("locator") or {}
    s, v = loc.get("strategy"), loc.get("value", "")
    if s == "id":
        return f"id = {java_str(v)}"
    if s == "name":
        return f"name = {java_str(v)}"
    if s == "xpath":
        return f"xpath = {java_str(v)}"
    if s == "testid":
        return f"css = {java_str(f'[data-testid=\"{v}\"]')}"
    return f"css = {java_str(v)}"


def _rel_import(from_dir: str, target: str) -> str:
    a = [p for p in from_dir.split("/") if p]
    b = [p for p in target.split("/") if p]
    i = 0
    while i < min(len(a), len(b) - 1) and a[i] == b[i]:
        i += 1
    up = [".."] * (len(a) - i)
    rel = "/".join(up + b[i:])
    rel = re.sub(r"\.(ts|js|tsx)$", "", rel)
    return rel if rel.startswith(".") else "./" + rel


# --------------------------------------------------------------------------- test data


def _parse_data(case: dict) -> dict:
    raw = case.get("test_data") or ""
    try:
        val = json.loads(raw)
        if isinstance(val, dict):
            return {str(k): str(v) for k, v in val.items()}
    except (ValueError, TypeError):
        pass
    out = {}
    for m in re.finditer(r"([A-Za-z][\w ]{1,30})\s*[:=]\s*([^,;]+)", raw):
        out[m.group(1).strip()] = m.group(2).strip()
    return out


def _has_data(f: dict, data: dict) -> bool:
    """True when the case's test data gives a value for this field (the value under test)."""
    return any(snake(k) in (f["snake"], snake(f.get("label", ""))) for k in data)


def _value_for(f: dict, data: dict, case: dict) -> tuple[str, bool]:
    """Return (value, is_env) for a field in this case."""
    if f.get("sensitive"):
        return env_name(f), True
    for k, v in data.items():
        if snake(k) in (f["snake"], snake(f.get("label", ""))):
            return v, False
    tt = case.get("test_type")
    text_like = f.get("kind") == "textarea" or f.get("data_type") in ("text", "search", "", None)
    if tt == "Security" and not text_like:
        # Injection strings only go into free-text fields. Typed inputs keep a valid value.
        return str(f.get("sample") or "Test value"), False
    if tt == "Security" and re.search(r"(?i)inject", case.get("title", "")):
        return "' OR '1'='1 --", False
    if tt == "Security" and re.search(r"(?i)script|xss", case.get("title", "")):
        return "<script>alert(1)</script>", False
    if tt == "Negative" and f.get("required"):
        return "", False
    if tt == "Boundary and edge" and re.search(r"Value: ([^ ]+)", case.get("test_data", "")) and f.get("data_type") in ("number", "range"):
        return re.search(r"Value: ([^ ]+)", case["test_data"]).group(1), False
    return str(f.get("sample") or "Test value"), False


def _expected_text(case: dict) -> str:
    """Expected output from an oracle row (a test data key that starts with 'Expected')."""
    for k, v in _parse_data(case).items():
        if re.match(r"(?i)\s*expected", k) and str(v).strip():
            return str(v).strip()
    return ""


def _expect_error(case: dict) -> bool | None:
    tt = case.get("test_type")
    if tt == "Negative":
        return True
    if tt == "Boundary and edge":
        exp = case.get("expected", "").lower()
        return "reject" in exp
    if tt in ("Positive", "Functional", "Pricing and rating", "Data integrity"):
        return False
    return None


# --------------------------------------------------------------------------- test planning
#
# Each case gets a plan before any code is written: which fields it touches, which
# button it presses and what it checks. The plan is language neutral, so every
# framework gets the same, focused test. A test only fills the form the case is
# about, puts the invalid value in the field under test, and never mixes the page
# header search with a form.

# Native browser validation counts as a rejection too (required, type=email, min, max, pattern).
REJECT_SELECTOR = ERROR_SELECTOR + ", input:invalid, select:invalid, textarea:invalid"
REJECT_SELECTOR_VISIBLE = ", ".join(f"{part.strip()}:visible" for part in REJECT_SELECTOR.split(","))
WIDGET_LABEL = re.compile(r"(?i)\b(search|sort|filter|category|categories|status|show|per page|language|currency|theme|view)\b")
SUBMIT_LABEL = re.compile(r"(?i)\b(submit|save|continue|next|sign in|log ?in|register|sign up|calculate|quote|apply|create|update|send|confirm|done|ok)\b")
SEARCH_BUTTON = re.compile(r"(?i)\b(search|go|find|apply|filter)\b")
FORM_WORDS = re.compile(r"(?i)\b(form|submit|mandatory|required|valid|invalid|reject|accept|enter|field|boundary|maxlength|minlength|characters|format|special|spaces|double|save|register|sign ?up|checkout|address)\b")
PAGE_WORDS = re.compile(r"(?i)\b(title|heading|loads?|navigation|link|image|alt text|refresh|back button|404|layout|responsive|currency|price|list|table|empty state|content)\b")


def _is_widget(f: dict) -> bool:
    return f.get("data_type") == "search" or bool(WIDGET_LABEL.search(f.get("label", "") + " " + f.get("name", "")))


def _case_text(case: dict) -> str:
    parts = [case.get("title", ""), case.get("expected", ""), case.get("description", "")]
    parts += [s.get("action", "") + " " + s.get("expected", "") for s in case.get("steps", []) or []]
    return " ".join(p for p in parts if p)


def _target_field(case: dict, fields: list[dict]) -> dict | None:
    """The field the case is about: the longest field label named in the case."""
    text = re.sub(r"\s*\([^)]*\)", "", _case_text(case).lower())  # "discount (NCD) years" is the field "discount years"
    best, best_len = None, 0
    for f in fields:
        if not _fillable(f):
            continue
        for name in {(f.get("label") or "").strip().lower().rstrip("*").strip(), " ".join(re.findall(r"[a-z]+", snake(f.get("name", "")).replace("_", " ")))}:
            if len(name) >= 3 and re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text) and len(name) > best_len:
                best, best_len = f, len(name)
    return best


def _invalid_value(f: dict, case: dict) -> str | None:
    """A value that breaks the rule in this case, for the field under test. None when the case does not say."""
    text = _case_text(case).lower()
    title = (case.get("title") or "").lower()
    m = re.search(r"Value: ([^ ,;]+)", case.get("test_data", "") or "")
    if m and case.get("test_type") == "Boundary and edge":
        return m.group(1)
    if re.search(r"mandatory|required|empty|blank", title):
        return ""
    if f.get("data_type") == "email" or "email" in title:
        return "not-an-email"
    if f.get("data_type") == "email" or "email" in text:
        return "not-an-email"
    if f.get("data_type") in ("number", "range"):
        return str(int(f["min"]) - 1) if str(f.get("min", "")).lstrip("-").isdigit() else "-1"
    if re.search(r"phone|number|numeric|digits|positive|quantity|amount|zip|postal|pin", text):
        return "abc"
    if f.get("maxlength") and str(f["maxlength"]).isdigit() and re.search(r"max|long|characters|length", text):
        return "x" * (int(f["maxlength"]) + 1)
    return None


def _quoted(text: str) -> list[str]:
    return [q.strip() for q in re.findall(r"[\"\u201c]([^\"\u201d]{2,80})[\"\u201d]", text) if q.strip()]


RISKY_SUBMIT = re.compile(r"(?i)\b(proceed|pay|payment|place order|order|checkout|purchase|buy|book|confirm|submit)\b")


def _native_check(f: dict, case: dict) -> bool:
    """True when the browser itself can reject the bad value (no submit needed)."""
    title = (case.get("title") or "").lower()
    if f.get("kind") == "select":
        return bool(f.get("required"))
    if re.search(r"mandatory|required|empty|blank", title):
        return bool(f.get("required"))
    return f.get("data_type") in ("email", "number", "range", "url") or bool(f.get("pattern") or f.get("min") or f.get("max"))


FIELD_RULE = re.compile(r"(?i)\b(accepts?|valid|mandatory|required|optional|between|at least|at most|must be|must match|needs at|minimum|maximum|whole numbers?)\b")
OUTCOME_RULE = re.compile(r"(?i)\b(premium|discount|surcharge|loading|price|pricing|total|calculat\w*|rates?|tax|fee|safely|special characters|double|email is sent|existing)\b")
MISSING_VALUE = re.compile(r"(?i)\b(mandatory|required|empty|blank|missing|left out)\b")


def _blank_option(f: dict) -> str | None:
    """The option of a list that means "nothing chosen", when the list has one."""
    first = str((f.get("options") or ["?"])[0]).strip()
    return first if re.match(r"(?i)^(|-+.*|(please )?(select|choose|pick)\b.*)$", first) else None


def _why_not_verified(case: dict, plan: dict) -> str:
    """Why this plan cannot tell a right result from a wrong one. Empty when it has a real check.

    A test that cannot see the expected result must never count as passed.
    """
    title, tt = case.get("title", ""), case.get("test_type")
    if plan["title"] or plan["texts"] or plan["present"] or plan["signed_out"]:
        return ""
    if tt == "Security":
        if plan["security"]:
            return ""
        if re.search(r"(?i)without signing in", title):
            return "this is the sign-in screen itself, or exploration did not record a sign-in form."
        if re.search(r"(?i)permission|role", title):
            return "this needs a second test account with a lower role."
        if re.search(r"(?i)session|expire", title):
            return "this needs the session timeout to pass and a look at the responses."
        return "the screen has no text field and button to send this input with."
    if plan["error"] is not None:
        return ""
    if tt == "Pricing and rating":
        return "the case has no expected amount to compare with. Add a column such as Expected premium to the rate table."
    if tt == "Integration and API":
        return "a browser test cannot check API responses. Upload a Postman collection to get API tests."
    if tt == "Data integrity":
        return "the test cannot find where the saved record is shown again."
    if re.match(r"(?i)decision table|state transitions", title):
        return "the case does not say which values to enter and which result to expect."
    return "the case does not name a result the test can look for on the screen. Add the exact text or value to the expected result."


def plan_case(case: dict, fields: list[dict], allow_irreversible: bool = False, login: dict | None = None, path: str = "") -> dict:
    """Decide fills, the button to press and the checks for one case.

    plan["error"]: True expects a rejection, False expects the input to be accepted, None has no form check.
    plan["skip"] is set when a person must do it. plan["unverified"] is set when no check can prove the result.
    """
    login = login or {}
    data = _parse_data(case)
    fillable = [f for f in fields if _fillable(f)]
    target = _target_field(case, fields)
    text, title, tt = _case_text(case), case.get("title", ""), case.get("test_type")
    err = _expect_error(case)
    form = [f for f in fillable if not _is_widget(f)]
    plan = {"fills": [], "submit": None, "error": err, "title": "", "texts": [], "target": target, "present": [], "signed_out": "", "security": ""}
    buttons = [f for f in fields if f.get("kind") == "button" and not f.get("irreversible")]
    unverified = ""
    boundary = re.search(r"Value: ([^ ,;]+)", case.get("test_data", "") or "") if tt == "Boundary and edge" else None

    def bad_value(f: dict) -> str | None:
        """The invalid value for the field under test, or None when the case does not say what is invalid."""
        if f.get("kind") == "select":
            return _blank_option(f) if MISSING_VALUE.search(title) else None
        if f.get("sensitive"):
            return "" if MISSING_VALUE.search(title) else None
        return _invalid_value(f, case)

    if re.search(r"(?i)without signing in|needs a signed-in user|must (be signed|sign|log) in", title):
        # Open the screen, drop the session and load it again. The sign-in form must come back.
        if login.get("password") and (not path or path.rstrip("/") != str(login.get("login_path") or "").rstrip("/")):
            plan["signed_out"] = login["password"]
        plan["error"] = None
    elif target is not None and _is_widget(target):
        v, env = _value_for(target, data, case)
        if err is True and not _has_data(target, data):
            v, env = bad_value(target), False
            if v is None:
                v, unverified = "", "the case does not say which value is wrong."
        plan["fills"] = [(target, v, env)]
        if target.get("kind") != "select":
            plan["submit"] = next((b for b in buttons if SEARCH_BUTTON.search(b.get("label", "") + " " + b.get("name", ""))), None)
    elif form and (target is not None or any(_has_data(f, data) for f in form) or (tt == "Security" and re.search(r"(?i)inject|script|xss", title))
                   or (FORM_WORDS.search(text) and not PAGE_WORDS.search(title))):
        for f in form:
            v, env = _value_for(f, data, case)
            if _has_data(f, data):
                pass
            elif f is target and err is True:
                v, env = bad_value(f), False
                if v is None:
                    v, unverified = str(f.get("sample") or ""), "the case does not say which value is wrong."
            elif f is target and boundary:
                v = boundary.group(1)
            elif f is target and re.search(r"(?i)\bis optional\b", title) and f.get("kind") != "select":
                v = ""  # the rule says the form is accepted without this value
            elif not env and target is not None and tt != "Security":
                v = str(f.get("sample") or "Test value")  # only the field under test changes
            plan["fills"].append((f, v, env))
        if err is True and target is None and not any(_has_data(f, data) for f in form):
            # No field named and no invalid value given. Only "a required value is missing" can be tested.
            req_field = next((i for i, (f, v, env) in enumerate(plan["fills"]) if f.get("required") and not env and f.get("kind") != "select"), None)
            if req_field is not None and (MISSING_VALUE.search(title) or re.search(r"(?i)\binvalid data\b", title)):
                plan["fills"] = [(f, "" if i == req_field else (v if env else str(f.get("sample") or "Test value")), env) for i, (f, v, env) in enumerate(plan["fills"])]
                plan["target"] = plan["fills"][req_field][0]
            else:
                unverified = "the case does not say which field or value is wrong. Name the field and the invalid value in the test data."
        form_buttons = [b for b in buttons if not SEARCH_BUTTON.search(b.get("label", "") + " " + b.get("name", "")) or not any(_is_widget(f) for f in fillable)]
        # Only a button that reads like a submit. Never a menu, avatar or header button picked by position.
        plan["submit"] = next((b for b in form_buttons if SUBMIT_LABEL.search(b.get("label", "") + " " + b.get("name", ""))), None)
        risky = next((b for b in fields if b.get("kind") == "button" and b.get("irreversible") and RISKY_SUBMIT.search(b.get("label", ""))), None)
        if plan["submit"] is None and risky is not None:
            if allow_irreversible:
                plan["submit"] = risky
            elif err is not True or not (target is not None and _native_check(target, case)):
                plan["skip"] = (f"The form is sent with '{risky.get('label', '').strip()}', which AutoQA Studio treats as irreversible. "
                                "Allow irreversible actions on this test environment to automate this check.")
    else:
        # A page level check (title, heading, content, links): open the page and look, change nothing.
        if err is True:
            unverified = "the case does not say which field or value is wrong, or exploration found no form on this screen."
        plan["error"] = None
        if re.search(r"(?i)opens and shows its controls", title):
            plan["present"] = [f for f in fields if f.get("kind") in ("input", "textarea", "select", "button") and f.get("data_type") not in ("hidden", "file")][:5]
    if re.search(r"(?i)\btitle\b", title):
        q = _quoted(title)
        plan["title"] = q[0] if q else ""
    elif re.search(r"(?i)\b(heading|shows|displays|label)\b", title):
        plan["texts"] = _quoted(title)[:1]
    exp = _expected_text(case)
    if exp:
        plan["texts"].append(exp)
        unknown = [k for k in data if not re.match(r"(?i)\s*(expected|example|case|test case|row|no\.?$|#|id$|ref\b|s\.? ?no|notes?$|comments?$)", k) and not any(_has_data(f, {k: data[k]}) for f in fillable)]
        if unknown:
            unverified = f"the screen has no field named {', '.join(unknown[:4])}, so the example cannot be entered."
        elif plan["submit"] is None and not plan.get("skip"):
            unverified = "exploration found no button that runs the calculation."

    if tt == "Security" and not plan["signed_out"]:
        kind = "xss" if re.search(r"(?i)script|xss", title) else "sql" if re.search(r"(?i)inject", title) else ""
        typed = any(not env and ("<script>" in v or "OR '1'='1" in v) for f, v, env in plan["fills"])
        plan["security"] = kind if typed and plan["submit"] is not None else ""
    if plan["error"] is True and not unverified and not plan.get("skip") and plan["submit"] is None:
        about = plan["target"]
        if not (about is not None and _native_check(about, case)) and not any(_has_data(f, data) for f in form):
            unverified = "exploration found no button that sends the form."
    if plan["error"] is False:
        label = ((plan["target"] or {}).get("label") or "").strip().rstrip("*").strip().lower()
        plain = re.sub(r"\s*\([^)]*\)", "", title.lower())
        # "Accepted" is only a result when the case is about the input of a field and the form is really sent.
        about_input = tt in ("Positive", "Boundary and edge") and plan["target"] is not None and FIELD_RULE.search(title) and not OUTCOME_RULE.search(re.sub(re.escape(label) if label else r"$^", "", plain))
        whole_form = tt == "Positive" and re.search(r"(?i)submits? with valid", title)
        value_named = tt in ("Positive", "Boundary and edge") and any(_has_data(f, data) for f in form)
        boundary_on_field = boundary is not None and plan["target"] is not None
        sent = plan["submit"] is not None and plan["fills"]
        if not (sent and (about_input or whole_form or value_named or boundary_on_field)) and not plan.get("skip"):
            plan["error"] = None
    if tt == "Boundary and edge" and plan["target"] is None and not any(_has_data(f, data) for f in form):
        unverified = "the case does not name the field this limit belongs to."
    if plan["submit"] is not None:
        plan["fills"] = [(f, v if env or _has_data(f, data) else _fresh_sample(f, v), env) for f, v, env in plan["fills"]]
    unverified = unverified or ("" if plan.get("skip") else _why_not_verified(case, plan))
    if unverified:
        plan["unverified"] = unverified
        plan["skip"] = NOT_VERIFIED + unverified
    return plan


# --------------------------------------------------------------------------- tests


#: Shown when a screen opens without a session. Triage asks a person, because some screens are public on purpose.
OPEN_MSG = "OPENED WITHOUT SIGN-IN: the screen did not ask to sign in after the session was removed"
NO_ALERT_JAVA = ("        assertTrue(org.openqa.selenium.support.ui.ExpectedConditions.alertIsPresent().apply(driver) == null, "
                 "\"Script from user input ran in the page\");")


@fresh_values
def test_file(feature: str, cases: list[dict], page: dict, profile: dict) -> GenFile:
    """One test file per feature. ``page`` is {name, url, elements}."""
    fields = _fields(page.get("elements", []))
    cls = page_class(page["name"], profile)
    tdir = feature_dir(profile, feature)
    tool, lang = profile.get("tool"), profile.get("language")
    auto = [c for c in cases if c.get("automation_candidate", True) and c.get("test_type") in AUTOMATABLE]
    manual = [c for c in cases if c not in auto]
    allow_irr = bool(profile.get("allow_irreversible"))
    login = profile.get("login") or {}
    path = re.sub(r"[?#].*$", "", re.sub(r"^https?://[^/]+", "", page.get("url") or "")) or "/"
    plans = {id(c): plan_case(c, fields, allow_irr, login, path) for c in auto}
    if page.get("journey_end"):
        # A confirmation screen exists only after the journey (an order id in the address). The end-to-end test checks it.
        for c in auto:
            plans[id(c)]["skip"] = ("This screen is reached only at the end of the full journey. "
                                    "The end-to-end journey test opens it and checks its heading.")
            plans[id(c)].pop("unverified", None)
    unverified = {c["key"]: plans[id(c)]["unverified"] for c in auto if plans[id(c)].get("unverified")}
    blocked = [c for c in auto if plans[id(c)].get("skip")]
    auto = [c for c in auto if c not in blocked]
    manual = [dict(c, _skip_reason=plans[id(c)]["skip"]) for c in blocked] + manual

    def waits(plan: dict) -> bool:
        """The check looks for something that must not appear, so the test first waits until the app has answered."""
        return bool(plan["submit"]) and (plan["error"] is False or bool(plan["security"]))

    def network_import(names: list[str]) -> str:
        if not any(waits(plans[id(c)]) for c in auto):
            return ""
        module = _rel_import(tdir, network_path(profile).rsplit(".", 1)[0])
        if lang == "typescript" or tool == "cypress":
            return f"\nimport {{ {', '.join(names)} }} from '{module}';"
        return f"\nconst {{ {', '.join(names)} }} = require('{module}');"

    def why(c: dict, default: str) -> str:
        return c.get("_skip_reason") or default
    feat = pascal(feature, "Feature")

    def steps_comment(c: dict, prefix: str) -> str:
        lines = [f"{prefix}{c['key']}: {comment_safe(c['title'])}", f"{prefix}Requirement: {c.get('requirement_key', '')}"]
        for i, s in enumerate(c.get("steps", []), start=1):
            lines.append(f"{prefix}Step {i}: {comment_safe(s.get('action', ''))} -> {comment_safe(s.get('expected', ''))}")
        lines.append(f"{prefix}Expected: {comment_safe(c.get('expected', ''))}")
        return "\n".join(lines)

    if tool == "playwright" and lang in ("typescript", "javascript"):
        ts = lang == "typescript"
        blocks = []
        for c in auto:
            plan = plans[id(c)]
            body = [f"    const p = new {cls}(page);"]
            if plan["security"] == "xss":
                body.append("    let scriptRan = false;\n    page.on('dialog', async (dialog) => {\n      scriptRan = true;\n      await dialog.dismiss();\n    });")
            body.append("    await p.open();")
            for f, v, env in plan["fills"]:
                arg = f"process.env.{v} ?? ''" if env else js_str(v)
                body.append(f"    await p.{'select' if f.get('kind') == 'select' else 'fill'}{pascal(f['ident'])}({arg});")
            if plan["submit"]:
                click = f"p.click{pascal(plan['submit']['ident'])}()"
                body.append(f"    await settle(page, () => {click});" if waits(plan) else f"    await {click};")
            err = plan["error"]
            if err is True:
                body.append(f"    await expect(page.locator({js_str(REJECT_SELECTOR_VISIBLE)}).first()).toBeVisible();")
            elif err is False:
                body.append(f"    await expect(page.locator({js_str(ACCEPT_SELECTOR_VISIBLE)}).filter({{ hasNotText: /{SUCCESS_TEXT}/i }})).toHaveCount(0);")
            for f in plan["present"]:
                body.append(f"    await expect(p.{f['ident']}).toBeVisible();")
            if plan["signed_out"]:
                body += ["    // Drop the session, then load the same address again.", "    await page.context().clearCookies();",
                         "    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });", "    await page.reload();",
                         f"    await expect(page.locator({js_str(plan['signed_out'])}).first(), {js_str(OPEN_MSG)}).toBeVisible();"]
            if plan["title"]:
                body.append(f"    await expect(page).toHaveTitle(new RegExp({js_str(re.escape(plan['title']))}));")
            for t in plan["texts"]:
                body.append(f"    await expect(page.locator('body')).toContainText({js_str(t)});")
            if plan["security"] == "xss":
                body.append("    expect(scriptRan, 'Script from user input ran in the page').toBe(false);")
            if plan["security"]:
                body.append(f"    await expect(page.locator('body')).not.toContainText(/{SQL_ERROR}/i);")
            blocks.append(f"  test({js_str(c['key'] + ' ' + c['title'])}, async ({{ page }}) => {{\n{steps_comment(c, '    // ')}\n" + "\n".join(body) + "\n  });")
        for c in manual:
            blocks.append(f"  test.fixme({js_str(c['key'] + ' ' + c['title'])}, async () => {{\n{steps_comment(c, '    // ')}\n    // {comment_safe(why(c, 'Needs human review: not an automation candidate.'))}\n  }});")
        imp_page = _rel_import(tdir, f"{page_dir(profile)}/{page_file(cls, profile)}")
        head = f"import {{ test, expect }} from '@playwright/test';\nimport {{ {cls} }} from '{imp_page}';" if ts else f"const {{ test, expect }} = require('@playwright/test');\nconst {{ {cls} }} = require('{imp_page}');"
        head += network_import(["settle"])
        code = f"{head}\n\ntest.describe({js_str(feature)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
        return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.spec.{ext(profile)}", code, "web", unverified=unverified)
    if tool == "playwright" and lang == "python":
        blocks = []
        mod = page_dir(profile).replace("/", ".")
        py_network = ""
        if any(waits(plans[id(c)]) for c in auto):
            py_network = f"from {support_module(profile)}.network import {'settle' if tool == 'playwright' else 'track_requests, wait_for_requests'}\n"
        for c in auto:
            plan = plans[id(c)]
            body = [f"    p = {cls}(page)"]
            if plan["security"] == "xss":
                body.append("    dialogs = []\n    page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))")
            body.append("    p.open()")
            for f, v, env in plan["fills"]:
                arg = f"os.environ.get({py_str(v)}, '')" if env else py_str(v)
                body.append(f"    p.{'select' if f.get('kind') == 'select' else 'fill'}_{f['snake']}({arg})")
            if plan["submit"]:
                click = f"p.click_{plan['submit']['snake']}"
                body.append(f"    settle(page, {click})" if waits(plan) else f"    {click}()")
            err = plan["error"]
            if err is True:
                body.append(f"    expect(page.locator({py_str(REJECT_SELECTOR_VISIBLE)}).first).to_be_visible()")
            elif err is False:
                body.append(f"    expect(page.locator({py_str(ACCEPT_SELECTOR_VISIBLE)}).filter(has_not_text=re.compile(r\"{SUCCESS_TEXT}\", re.I))).to_have_count(0)")
            for f in plan["present"]:
                body.append(f"    expect(p.{f['snake']}).to_be_visible()")
            if plan["signed_out"]:
                body += ["    # Drop the session, then load the same address again.", "    page.context.clear_cookies()",
                         "    page.evaluate('() => { localStorage.clear(); sessionStorage.clear(); }')", "    page.reload()",
                         f"    expect(page.locator({py_str(plan['signed_out'])}).first, {py_str(OPEN_MSG)}).to_be_visible()"]
            if plan["title"]:
                body.append(f"    expect(page).to_have_title(re.compile(re.escape({py_str(plan['title'])})))")
            for t in plan["texts"]:
                body.append(f"    expect(page.locator('body')).to_contain_text({py_str(t)})")
            if plan["security"] == "xss":
                body.append("    assert not dialogs, 'Script from user input ran in the page'")
            if plan["security"]:
                body.append(f"    expect(page.locator('body')).not_to_contain_text(re.compile({py_str(SQL_ERROR)}, re.I))")
            blocks.append(f"def test_{snake(c['key'])}_{snake(c['title'])[:60]}(page: Page) -> None:\n{steps_comment(c, '    # ')}\n" + "\n".join(body))
        for c in manual:
            blocks.append(f"@pytest.mark.skip(reason={py_str(why(c, 'Needs human review: not an automation candidate'))})\ndef test_{snake(c['key'])}_{snake(c['title'])[:60]}() -> None:\n{steps_comment(c, '    # ')}\n    pass")
        code = f"import os\nimport re\n\nimport pytest\nfrom playwright.sync_api import Page, expect\n\nfrom {mod}.{snake(cls)} import {cls}\n{py_network}\n\n" + "\n\n\n".join(blocks) + "\n"
        return GenFile(f"{tdir}/test_{snake(feature)}.py", code, "web", unverified=unverified)
    if lang == "java":
        pkg = java_pkg(profile)
        junit = profile.get("runner") == "junit5"
        blocks = []
        for c in auto:
            plan = plans[id(c)]
            if tool == "playwright":
                body = [f"        {cls} p = new {cls}(page);"]
                if plan["security"] == "xss":
                    body.append("        java.util.List<String> dialogs = new java.util.ArrayList<>();\n        page.onDialog(dialog -> {\n            dialogs.add(dialog.message());\n            dialog.dismiss();\n        });")
                body.append("        p.open();")
            else:
                body = [f"        {cls} p = new {cls}(driver);", "        p.open();"]
            for f, v, env in plan["fills"]:
                arg = f"Credentials.env({java_str(v)})" if env else java_str(v)
                body.append(f"        p.{'select' if f.get('kind') == 'select' else 'fill'}{pascal(f['ident'])}({arg});")
            if plan["submit"]:
                click = f"p.click{pascal(plan['submit']['ident'])}()"
                if waits(plan) and tool == "playwright":
                    body.append(f"        Network.settle(page, () -> {click});")
                elif waits(plan):
                    body += ["        Network.trackRequests(driver);", f"        {click};"]
                    if plan["security"] == "xss":
                        body.append(NO_ALERT_JAVA)
                    body.append("        Network.waitForRequests(driver);")
                    if plan["security"] == "xss":
                        body.append(NO_ALERT_JAVA)
                else:
                    body.append(f"        {click};")
            err = plan["error"]
            if plan["signed_out"]:
                body.append("        // Drop the session, then load the same address again.")
                sel = java_str(plan["signed_out"])
                if tool == "playwright":
                    body += ["        page.context().clearCookies();", "        page.evaluate(\"() => { localStorage.clear(); sessionStorage.clear(); }\");", "        page.reload();",
                             f"        try {{\n            page.locator({sel}).first().waitFor();\n        }} catch (com.microsoft.playwright.TimeoutError e) {{\n            throw new AssertionError({java_str(OPEN_MSG)});\n        }}"]
                else:
                    body += ["        driver.manage().deleteAllCookies();", "        ((org.openqa.selenium.JavascriptExecutor) driver).executeScript(\"localStorage.clear(); sessionStorage.clear();\");", "        driver.navigate().refresh();",
                             f"        assertTrue(p.isVisible(By.cssSelector({sel})), {java_str(OPEN_MSG)});"]
            for f in plan["present"]:
                if tool == "playwright":
                    body.append(f"        assertThat(p.{f['ident']}).isVisible();")
                else:
                    shown = f"p.{f['ident']}.isDisplayed()" if profile.get("page_factory") else f"p.isVisible({cls}.{f['ident']})"
                    body.append(f"        assertTrue({shown}, {java_str((f.get('label') or f['ident']) + ' should be shown')});")
            if tool == "playwright":
                if err is True:
                    body.append(f"        assertThat(page.locator({java_str(REJECT_SELECTOR_VISIBLE)}).first()).isVisible();")
                elif err is False:
                    body.append(f"        assertThat(page.locator({java_str(ACCEPT_SELECTOR_VISIBLE)}).filter(new com.microsoft.playwright.Locator.FilterOptions().setHasNotText(java.util.regex.Pattern.compile({java_str(SUCCESS_TEXT)}, java.util.regex.Pattern.CASE_INSENSITIVE)))).hasCount(0);")
            else:
                if err is True:
                    body.append(f"        assertTrue(p.isVisible(By.cssSelector({java_str(REJECT_SELECTOR)})), \"Validation error should be shown\");")
                elif err is False:
                    body.append(f"        assertTrue(driver.findElements(By.cssSelector({java_str(ACCEPT_SELECTOR)})).stream().noneMatch(e -> e.isDisplayed() && !java.util.regex.Pattern.compile({java_str(SUCCESS_TEXT)}, java.util.regex.Pattern.CASE_INSENSITIVE).matcher(e.getText()).find()), \"No validation error expected\");")
            if plan["title"] and tool == "playwright":
                body.append(f"        assertThat(page).hasTitle(java.util.regex.Pattern.compile(java.util.regex.Pattern.quote({java_str(plan['title'])})));")
            elif plan["title"]:
                body.append(f"        new org.openqa.selenium.support.ui.WebDriverWait(driver, java.time.Duration.ofSeconds(10)).until(d -> d.getTitle().contains({java_str(plan['title'])}));")
            for exp_text in plan["texts"]:
                if tool == "playwright":
                    body.append(f"        assertThat(page.locator(\"body\")).containsText({java_str(exp_text)});")
                else:
                    body.append(f"        new org.openqa.selenium.support.ui.WebDriverWait(driver, java.time.Duration.ofSeconds(10)).until(d -> d.findElement(By.tagName(\"body\")).getText().contains({java_str(exp_text)}));")
            if plan["security"] == "xss" and tool == "playwright":
                body.append("        if (!dialogs.isEmpty()) throw new AssertionError(\"Script from user input ran in the page\");")
            if plan["security"]:
                pat = f"java.util.regex.Pattern.compile({java_str(SQL_ERROR)}, java.util.regex.Pattern.CASE_INSENSITIVE)"
                if tool == "playwright":
                    body.append(f"        assertThat(page.locator(\"body\")).not().containsText({pat});")
                else:
                    body.append(f"        assertTrue(!{pat}.matcher(driver.findElement(By.tagName(\"body\")).getText()).find(), \"No database or server error expected\");")
            ann = f"    @Test\n    @DisplayName({java_str(c['key'] + ' ' + c['title'])})" if junit else f"    @Test(description = {java_str(c['key'] + ' ' + c['title'])})"
            if standard(profile):
                # The standard BaseTest opens a fresh browser for every test method. Take it as a local variable.
                body.insert(0, "        Page page = page();" if tool == "playwright" else "        WebDriver driver = driver();")
            blocks.append(f"{ann}\n    public void {camel(c['key'] + ' ' + c['title'])[:80]}() {{\n{steps_comment(c, '        // ')}\n" + "\n".join(body) + "\n    }")
        for c in manual:
            ann = f"    @Test\n    @Disabled({java_str(why(c, 'Needs human review'))})" if junit else f"    @Test(enabled = false, description = {java_str(why(c, 'Needs human review'))})"
            blocks.append(f"{ann}\n    public void {camel(c['key'] + ' ' + c['title'])[:80]}() {{\n{steps_comment(c, '        // ')}\n    }}")
        if tool == "playwright":
            imports = "import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;\n"
        else:
            imports = "import org.openqa.selenium.By;\n" + ("import static org.junit.jupiter.api.Assertions.assertTrue;\n" if junit else "import static org.testng.Assert.assertTrue;\n")
        imports += "import org.junit.jupiter.api.*;\n" if junit else "import org.testng.annotations.Test;\n"
        if any(waits(plans[id(c)]) for c in auto):
            imports += f"import {pkg}.support.Network;\n"
        if standard(profile):
            imports += "import com.microsoft.playwright.Page;\n" if tool == "playwright" else "import org.openqa.selenium.WebDriver;\n"
        code = f"package {java_test_pkg(tdir) if standard(profile) else pkg + '.tests'};\n\n{imports}import {pkg}.base.BaseTest;\nimport {pkg}.pages.{cls};\nimport {pkg}.support.Credentials;\n\npublic class {feat}Test extends BaseTest {{\n\n" + "\n\n".join(blocks) + "\n}\n"
        return GenFile(f"{tdir}/{feat}Test.java", code, "web", unverified=unverified)
    if tool == "cypress":
        blocks = []
        for c in auto:
            plan = plans[id(c)]
            body = [f"    const p = new {cls}().open();"]
            if plan["security"] == "xss":
                body.insert(0, "    cy.on('window:alert', () => { throw new Error('Script from user input ran in the page'); });")
            for f, v, env in plan["fills"]:
                arg = f"Cypress.env({js_str(v)})" if env else js_str(v)
                if v == "" and not env:
                    body.append(f"    p.{f['ident']}().clear();")
                    continue
                body.append(f"    p.{'select' if f.get('kind') == 'select' else 'fill'}{pascal(f['ident'])}({arg});")
            if plan["submit"]:
                click = f"p.click{pascal(plan['submit']['ident'])}()"
                body.append(f"    settle(() => {click});" if waits(plan) else f"    {click};")
            err = plan["error"]
            for f in plan["present"]:
                body.append(f"    p.{f['ident']}().should('be.visible');")
            if plan["signed_out"]:
                body += ["    // Drop the session, then load the same address again.", "    cy.clearCookies();", "    cy.clearLocalStorage();",
                         "    cy.window().then((win) => win.sessionStorage.clear());", "    cy.reload();",
                         f"    cy.get('body').should(($body) => {{\n      expect($body.find({js_str(plan['signed_out'])}).length, {js_str(OPEN_MSG)}).to.be.greaterThan(0);\n    }});"]
            if err is True:
                body.append(f"    cy.get({js_str(REJECT_SELECTOR)}).filter(':visible').should('have.length.greaterThan', 0);")
            elif err is False:
                body.append(f"    cy.get('body').should(($body) => {{\n      expect($body.find({js_str(ACCEPT_SELECTOR)}).filter(':visible').filter((_, e) => !/{SUCCESS_TEXT}/i.test(e.textContent || '')).length, 'validation errors shown').to.equal(0);\n    }});")
            if plan["title"]:
                body.append(f"    cy.title().should('include', {js_str(plan['title'])});")
            for t in plan["texts"]:
                body.append(f"    cy.contains({js_str(t)}).should('be.visible');")
            if plan["security"]:
                body.append(f"    cy.get('body').invoke('text').should('not.match', /{SQL_ERROR}/i);")
            blocks.append(f"  it({js_str(c['key'] + ' ' + c['title'])}, () => {{\n{steps_comment(c, '    // ')}\n" + "\n".join(body) + "\n  });")
        for c in manual:
            blocks.append(f"  it.skip({js_str(c['key'] + ' ' + c['title'])}, () => {{\n{steps_comment(c, '    // ')}\n    // {comment_safe(why(c, 'Needs human review.'))}\n  }});")
        imp_page = _rel_import(tdir, f"{page_dir(profile)}/{page_file(cls, profile)}")
        head = f"import {{ {cls} }} from '{imp_page}';" + network_import(["settle"])
        code = f"{head}\n\ndescribe({js_str(feature)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
        return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.cy.{ext(profile)}", code, "web", unverified=unverified)
    if lang == "python":  # selenium python
        blocks = []
        mod = page_dir(profile).replace("/", ".")
        py_network = ""
        if any(waits(plans[id(c)]) for c in auto):
            py_network = f"from {support_module(profile)}.network import {'settle' if tool == 'playwright' else 'track_requests, wait_for_requests'}\n"
        for c in auto:
            plan = plans[id(c)]
            body = [f"    p = {cls}(driver, base_url)", "    p.open()"]
            for f, v, env in plan["fills"]:
                arg = f"os.environ.get({py_str(v)}, '')" if env else py_str(v)
                body.append(f"    p.{'select' if f.get('kind') == 'select' else 'fill'}_{f['snake']}({arg})")
            if plan["submit"]:
                click = f"    p.click_{plan['submit']['snake']}()"
                no_alert = "    assert not EC.alert_is_present()(driver), 'Script from user input ran in the page'"
                if waits(plan):
                    body += ["    track_requests(driver)", click] + ([no_alert] if plan["security"] == "xss" else [])
                    body += ["    wait_for_requests(driver)"] + ([no_alert] if plan["security"] == "xss" else [])
                else:
                    body.append(click)
            for f in plan["present"]:
                body.append(f"    assert p.is_visible(p.{f['snake'].upper()}), {py_str((f.get('label') or f['ident']) + ' should be shown')}")
            if plan["signed_out"]:
                body += ["    # Drop the session, then load the same address again.", "    driver.delete_all_cookies()",
                         "    driver.execute_script('localStorage.clear(); sessionStorage.clear();')", "    driver.refresh()",
                         f"    assert p.is_visible((By.CSS_SELECTOR, {py_str(plan['signed_out'])})), {py_str(OPEN_MSG)}"]
            if plan["security"]:
                body.append(f"    assert not re.search({py_str(SQL_ERROR)}, driver.find_element(By.TAG_NAME, 'body').text, re.I), 'No database or server error expected'")
            err = plan["error"]
            if err is True:
                body.append(f"    assert p.is_visible((By.CSS_SELECTOR, {py_str(REJECT_SELECTOR)})), 'Validation error should be shown'")
            elif err is False:
                body.append(f"    assert not [e for e in driver.find_elements(By.CSS_SELECTOR, {py_str(ACCEPT_SELECTOR)}) if e.is_displayed() and not re.search(r\"{SUCCESS_TEXT}\", e.text, re.I)], 'No validation error expected'")
            if plan["title"]:
                body.append(f"    WebDriverWait(driver, 10).until(lambda d: {py_str(plan['title'])} in d.title)")
            for t in plan["texts"]:
                body.append(f"    WebDriverWait(driver, 10).until(lambda d: {py_str(t)} in d.find_element(By.TAG_NAME, 'body').text)")
            blocks.append(f"def test_{snake(c['key'])}_{snake(c['title'])[:60]}(driver, base_url) -> None:\n{steps_comment(c, '    # ')}\n" + "\n".join(body))
        for c in manual:
            blocks.append(f"@pytest.mark.skip(reason={py_str(why(c, 'Needs human review'))})\ndef test_{snake(c['key'])}_{snake(c['title'])[:60]}() -> None:\n{steps_comment(c, '    # ')}\n    pass")
        code = f"import os\nimport re\n\nimport pytest\nfrom selenium.webdriver.common.by import By\nfrom selenium.webdriver.support import expected_conditions as EC\nfrom selenium.webdriver.support.ui import WebDriverWait\n\nfrom {mod}.{snake(cls)} import {cls}\n{py_network}\n\n" + "\n\n\n".join(blocks) + "\n"
        return GenFile(f"{tdir}/test_{snake(feature)}.py", code, "web", unverified=unverified)
    # selenium js/ts with mocha or jest
    ts = lang == "typescript"
    jest = profile.get("runner") == "jest"
    blocks = []
    for c in auto:
        plan = plans[id(c)]
        body = [f"    const p = new {cls}(driver);", "    await p.open();"]
        if standard(profile):
            body.insert(0, "    const driver = browser.driver;")
        for f, v, env in plan["fills"]:
            arg = f"process.env.{v} ?? ''" if env else js_str(v)
            body.append(f"    await p.fill{pascal(f['ident'])}({arg});")
        if plan["submit"]:
            click = f"    await p.click{pascal(plan['submit']['ident'])}();"
            no_alert = "    assert.ok(!(await driver.switchTo().alert().then(() => true, () => false)), 'Script from user input ran in the page');"
            if waits(plan):
                body += ["    await trackRequests(driver);", click] + ([no_alert] if plan["security"] == "xss" else [])
                body += ["    await waitForRequests(driver);"] + ([no_alert] if plan["security"] == "xss" else [])
            else:
                body.append(click)
        for f in plan["present"]:
            body.append(f"    assert.ok(await p.isVisible({cls}.{f['ident']}), {js_str((f.get('label') or f['ident']) + ' should be shown')});")
        if plan["signed_out"]:
            body += ["    // Drop the session, then load the same address again.", "    await driver.manage().deleteAllCookies();",
                     "    await driver.executeScript('localStorage.clear(); sessionStorage.clear();');", "    await driver.navigate().refresh();",
                     f"    assert.ok(await p.isVisible(By.css({js_str(plan['signed_out'])})), {js_str(OPEN_MSG)});"]
        if plan["security"]:
            body.append(f"    assert.doesNotMatch(await driver.findElement(By.css('body')).getText(), /{SQL_ERROR}/i, 'No database or server error expected');")
        err = plan["error"]
        if err is True:
            body.append(f"    assert.ok(await p.isVisible(By.css({js_str(REJECT_SELECTOR)})), 'Validation error should be shown');")
        elif err is False:
            body.append(f"    assert.strictEqual((await Promise.all((await driver.findElements(By.css({js_str(ACCEPT_SELECTOR)}))).map(async (e) => (await e.isDisplayed()) && !/{SUCCESS_TEXT}/i.test(await e.getText())))).filter(Boolean).length, 0, 'No validation error expected');")
        if plan["title"]:
            body.append(f"    await driver.wait(async () => (await driver.getTitle()).includes({js_str(plan['title'])}), 10000, {js_str('Expected the title to include ' + plan['title'])});")
        for t in plan["texts"]:
            body.append(f"    await driver.wait(async () => (await driver.findElement(By.css('body')).getText()).includes({js_str(t)}), 10000, {js_str('Expected to see ' + t)});")
        blocks.append(f"  it({js_str(c['key'] + ' ' + c['title'])}, async () => {{\n{steps_comment(c, '    // ')}\n" + "\n".join(body) + "\n  });")
    for c in manual:
        blocks.append(f"  it.skip({js_str(c['key'] + ' ' + c['title'])}, async () => {{\n{steps_comment(c, '    // ')}\n    // {comment_safe(why(c, 'Needs human review.'))}\n  }});")
    imp_page = _rel_import(tdir, f"{page_dir(profile)}/{page_file(cls, profile)}")
    hooks = ("  let driver" + (": WebDriver" if ts else "") + ";\n  beforeAll(async () => { driver = await createDriver(); });\n  afterAll(async () => { await driver.quit(); });\n") if jest else ("  let driver" + (": WebDriver" if ts else "") + ";\n  before(async () => { driver = await createDriver(); });\n  after(async () => { await driver.quit(); });\n")
    if ts:
        head = f"import assert from 'node:assert';\nimport {{ By, WebDriver }} from 'selenium-webdriver';\nimport {{ createDriver }} from '{_rel_import(tdir, "src/support/driver")}';\nimport {{ {cls} }} from '{imp_page}';"
    else:
        head = f"const assert = require('node:assert');\nconst {{ By }} = require('selenium-webdriver');\nconst {{ createDriver }} = require('{_rel_import(tdir, "src/support/driver")}');\nconst {{ {cls} }} = require('{imp_page}');"
    head += network_import(["trackRequests", "waitForRequests"])
    if jest:
        hooks = hooks.replace("beforeAll(async", "beforeAll(async").replace("});\n  afterAll", "}, 60000);\n  afterAll")
    if standard(profile):
        # The standard hooks give every test a fresh browser and save a screenshot when it fails.
        hooks = "  const browser = useBrowser();\n"
        hooks_imp = _rel_import(tdir, "src/fixtures/test-hooks")
        head = head.replace("import { By, WebDriver } from", "import { By } from").replace(
            f"import {{ createDriver }} from '{_rel_import(tdir, 'src/support/driver')}';", f"import {{ useBrowser }} from '{hooks_imp}';").replace(
            f"const {{ createDriver }} = require('{_rel_import(tdir, 'src/support/driver')}');", f"const {{ useBrowser }} = require('{hooks_imp}');")
    code = f"{head}\n\ndescribe({js_str(feature)}, function () {{\n" + ("  this.timeout(120000);\n" if not jest else "") + hooks + "\n" + "\n\n".join(blocks) + "\n});\n"
    if jest:
        code = code.replace("describe(" + js_str(feature) + ", function () {", "describe(" + js_str(feature) + ", () => {")
    return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.{'test' if jest else 'spec'}.{ext(profile)}", code, "web", unverified=unverified)


# --------------------------------------------------------------------------- full journey


@fresh_values
def journey_test_file(feature: str, cases: list[dict], journey: dict, profile: dict) -> GenFile:
    """One end-to-end test that replays the journey recorded by exploration (Full journey mode).

    It signs in, sets up the state, fills every form, presses each button in order and
    checks that the confirmation screen is reached. Card values come from environment
    variables (SP_CARD_*), never from code.
    """
    tool, lang = profile.get("tool"), profile.get("language")
    tdir = feature_dir(profile, feature)
    steps = journey.get("steps") or []
    first = next((s["path"] for s in steps if s.get("action") == "goto"), "/")
    final_path = re.sub(r"\?.*$", "", journey.get("final_path") or "")
    heading = journey.get("final_heading") or ""
    case = cases[0] if cases else {"key": "TC-E2E", "title": journey.get("name", "Full journey"), "steps": [], "expected": ""}
    feat = pascal(feature, "Journey")

    def comment(prefix: str) -> str:
        lines = [f"{prefix}{case['key']}: {comment_safe(case['title'])}", f"{prefix}Recorded by exploration with Full journey on. Values are test data. Card details come from SP_CARD_* variables."]
        for i, s in enumerate(steps, start=1):
            what = s.get("label") or s.get("path") or s.get("css", "")
            lines.append(f"{prefix}Step {i}: {s['action']} {comment_safe(str(what))[:90]}")
        return "\n".join(lines)

    def val(s: dict, env_expr) -> str:
        return env_expr(s["env"]) if s.get("env") else None

    name_py = f"test_{snake(case['key'])}_{snake(case['title'])[:60]}"
    if tool == "playwright" and lang == "python":
        body = []
        for s in steps:
            a = s["action"]
            if a == "goto":
                body.append(f"    page.goto({py_str(s['path'])})")
                if s["path"] == first and not any(b.startswith("    login_if_needed") for b in body):
                    body.append("    if login_if_needed(page):")
                    body.append(f"        page.goto({py_str(s['path'])})")
                body.append("    page.wait_for_load_state('networkidle')")
            elif a == "click":
                body.append(f"    page.locator({py_str(s['css'])}).first.click()")
                body.append("    page.wait_for_load_state('networkidle')")
            elif a == "check":
                body.append(f"    page.locator({py_str(s['css'])}).first.check()")
            elif a == "select":
                body.append(f"    page.locator({py_str(s['css'])}).first.select_option(label={py_str(s['value'])})")
            elif a == "fill":
                v = f"os.environ.get({py_str(s['env'])}, '')" if s.get("env") else py_str(s.get("value", ""))
                body.append(f"    page.locator({py_str(s['css'])}).first.fill({v})")
        if final_path:
            body.append(f"    expect(page).to_have_url(re.compile(re.escape({py_str(final_path)})), timeout=20000)")
        if heading:
            body.append(f"    expect(page.locator('body')).to_contain_text({py_str(heading)})")
        code = ("import os\nimport re\n\nfrom playwright.sync_api import Page, expect\n\nfrom " + support_module(profile) + ".auth import login_if_needed\n\n\n"
                f"def {name_py}(page: Page) -> None:\n{comment('    # ')}\n" + "\n".join(body) + "\n")
        return GenFile(f"{tdir}/test_{snake(feature)}.py", code, "web", cases)
    if tool == "playwright" and lang in ("typescript", "javascript"):
        ts = lang == "typescript"
        body = []
        for s in steps:
            a = s["action"]
            if a == "goto":
                body.append(f"    await page.goto({js_str(s['path'])});")
                if s["path"] == first and not any("loginIfNeeded" in b for b in body):
                    body.append(f"    if (await loginIfNeeded(page)) await page.goto({js_str(s['path'])});")
                body.append("    await page.waitForLoadState('networkidle');")
            elif a == "click":
                body.append(f"    await page.locator({js_str(s['css'])}).first().click();")
                body.append("    await page.waitForLoadState('networkidle');")
            elif a == "check":
                body.append(f"    await page.locator({js_str(s['css'])}).first().check();")
            elif a == "select":
                body.append(f"    await page.locator({js_str(s['css'])}).first().selectOption({{ label: {js_str(s['value'])} }});")
            elif a == "fill":
                v = f"process.env.{s['env']} ?? ''" if s.get("env") else js_str(s.get("value", ""))
                body.append(f"    await page.locator({js_str(s['css'])}).first().fill({v});")
        if final_path:
            body.append(f"    await expect(page).toHaveURL(new RegExp({js_str(re.escape(final_path))}), {{ timeout: 20000 }});")
        if heading:
            body.append(f"    await expect(page.locator('body')).toContainText({js_str(heading)});")
        auth = _rel_import(tdir, "src/support/auth")
        head = (f"import {{ test, expect }} from '@playwright/test';\nimport {{ loginIfNeeded }} from '{auth}';" if ts
                else f"const {{ test, expect }} = require('@playwright/test');\nconst {{ loginIfNeeded }} = require('{auth}');")
        code = f"{head}\n\ntest.describe({js_str(feature)}, () => {{\n  test({js_str(case['key'] + ' ' + case['title'])}, async ({{ page }}) => {{\n{comment('    // ')}\n" + "\n".join(body) + "\n  });\n});\n"
        return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.spec.{ext(profile)}", code, "web", cases)
    if tool == "cypress":
        body = []
        for s in steps:
            a = s["action"]
            if a == "goto":
                body.append(f"    cy.visit({js_str(s['path'])});")
                if s["path"] == first and not any("loginIfNeeded" in b for b in body):
                    body += ["    cy.loginIfNeeded();", f"    cy.visit({js_str(s['path'])});"]
            elif a == "click":
                body.append(f"    cy.get({js_str(s['css'])}).first().click();")
            elif a == "check":
                body.append(f"    cy.get({js_str(s['css'])}).first().check();")
            elif a == "select":
                body.append(f"    cy.get({js_str(s['css'])}).first().select({js_str(s['value'])});")
            elif a == "fill":
                v = f"Cypress.env({js_str(s['env'])})" if s.get("env") else js_str(s.get("value", ""))
                body.append(f"    cy.get({js_str(s['css'])}).first().clear().type({v}, {{ log: false }});")
        if final_path:
            body.append(f"    cy.location('pathname', {{ timeout: 20000 }}).should('include', {js_str(final_path)});")
        if heading:
            body.append(f"    cy.contains({js_str(heading)}).should('be.visible');")
        code = f"describe({js_str(feature)}, () => {{\n  it({js_str(case['key'] + ' ' + case['title'])}, () => {{\n{comment('    // ')}\n" + "\n".join(body) + "\n  });\n});\n"
        return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.cy.{ext(profile)}", code, "web", cases)
    if tool == "selenium" and standard(profile):
        return _selenium_standard_journey(feature, case, steps, first, final_path, heading, comment, profile, tdir, cases)
    if lang == "java":
        pkg = java_pkg(profile)
        junit = profile.get("runner") == "junit5"
        pw = tool == "playwright"
        body = ["        String base = System.getenv().getOrDefault(\"BASE_URL\", \"\");"]
        if standard(profile):
            body.insert(0, "        Page page = page();" if pw else "        WebDriver driver = driver();")
        if not pw:
            body.append("        WebDriverWait wait = new WebDriverWait(driver, Duration.ofSeconds(20));")
        for s in steps:
            a = s["action"]
            css = java_str(s.get("css", ""))
            if a == "goto":
                body.append(f"        page.navigate(base + {java_str(s['path'])});" if pw else f"        driver.get(base + {java_str(s['path'])});")
                if s["path"] == first and not any("Login.ifNeeded" in b for b in body):
                    body.append(f"        if (Login.ifNeeded({'page' if pw else 'driver'})) {'page.navigate' if pw else 'driver.get'}(base + {java_str(s['path'])});")
                if pw:
                    body.append("        page.waitForLoadState(com.microsoft.playwright.options.LoadState.NETWORKIDLE);")
            elif a == "click":
                body.append(f"        page.locator({css}).first().click();" if pw else f"        wait.until(ExpectedConditions.elementToBeClickable(By.cssSelector({css}))).click();")
            elif a == "check":
                body.append(f"        page.locator({css}).first().check();" if pw else f"        {{ WebElement box = wait.until(ExpectedConditions.elementToBeClickable(By.cssSelector({css}))); if (!box.isSelected()) box.click(); }}")
            elif a == "select":
                body.append(f"        page.locator({css}).first().selectOption(new com.microsoft.playwright.options.SelectOption().setLabel({java_str(s['value'])}));" if pw
                            else f"        new Select(wait.until(ExpectedConditions.visibilityOfElementLocated(By.cssSelector({css})))).selectByVisibleText({java_str(s['value'])});")
            elif a == "fill":
                v = f"Credentials.env({java_str(s['env'])})" if s.get("env") else java_str(s.get("value", ""))
                body.append(f"        page.locator({css}).first().fill({v});" if pw
                            else f"        {{ WebElement field = wait.until(ExpectedConditions.visibilityOfElementLocated(By.cssSelector({css}))); field.clear(); field.sendKeys({v}); }}")
        if final_path:
            body.append(f"        assertThat(page).hasURL(java.util.regex.Pattern.compile(java.util.regex.Pattern.quote({java_str(final_path)})), new com.microsoft.playwright.assertions.PageAssertions.HasURLOptions().setTimeout(20000));" if pw
                        else f"        wait.until(ExpectedConditions.urlContains({java_str(final_path)}));")
        if heading:
            body.append(f"        assertThat(page.locator(\"body\")).containsText({java_str(heading)});" if pw
                        else f"        wait.until(d -> d.findElement(By.tagName(\"body\")).getText().contains({java_str(heading)}));")
        ann = f"    @Test\n    @DisplayName({java_str(case['key'] + ' ' + case['title'])})" if junit else f"    @Test(description = {java_str(case['key'] + ' ' + case['title'])})"
        if pw:
            imports = "import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;\n"
        else:
            imports = "import java.time.Duration;\nimport org.openqa.selenium.By;\nimport org.openqa.selenium.WebElement;\nimport org.openqa.selenium.support.ui.ExpectedConditions;\nimport org.openqa.selenium.support.ui.Select;\nimport org.openqa.selenium.support.ui.WebDriverWait;\n"
        imports += "import org.junit.jupiter.api.*;\n" if junit else "import org.testng.annotations.Test;\n"
        if standard(profile):
            imports += "import com.microsoft.playwright.Page;\n" if pw else "import org.openqa.selenium.WebDriver;\n"
        code = (f"package {java_test_pkg(tdir) if standard(profile) else pkg + '.tests'};\n\n{imports}import {pkg}.base.BaseTest;\nimport {pkg}.support.Credentials;\nimport {pkg}.support.Login;\n\n"
                f"public class {feat}Test extends BaseTest {{\n\n{ann}\n    public void {camel(case['key'] + ' ' + case['title'])[:80]}() {{\n{comment('        // ')}\n" + "\n".join(body) + "\n    }\n}\n")
        return GenFile(f"{tdir}/{feat}Test.java", code, "web", cases)
    if lang == "python":  # selenium python
        body = ["    wait = WebDriverWait(driver, 20)"]
        for s in steps:
            a = s["action"]
            css = py_str(s.get("css", ""))
            if a == "goto":
                body.append(f"    driver.get(base_url + {py_str(s['path'])})")
                if s["path"] == first and not any("login_if_needed" in b for b in body):
                    body += ["    if login_if_needed(driver):", f"        driver.get(base_url + {py_str(s['path'])})"]
            elif a == "click":
                body.append(f"    wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, {css}))).click()")
            elif a == "check":
                body.append(f"    box = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, {css})))\n    if not box.is_selected():\n        box.click()")
            elif a == "select":
                body.append(f"    Select(wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, {css})))).select_by_visible_text({py_str(s['value'])})")
            elif a == "fill":
                v = f"os.environ.get({py_str(s['env'])}, '')" if s.get("env") else py_str(s.get("value", ""))
                body.append(f"    field = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, {css})))\n    field.clear()\n    field.send_keys({v})")
        if final_path:
            body.append(f"    wait.until(EC.url_contains({py_str(final_path)}))")
        if heading:
            body.append(f"    wait.until(lambda d: {py_str(heading)} in d.find_element(By.TAG_NAME, 'body').text)")
        code = ("import os\n\nfrom selenium.webdriver.common.by import By\nfrom selenium.webdriver.support import expected_conditions as EC\nfrom selenium.webdriver.support.ui import Select, WebDriverWait\n\nfrom " + support_module(profile) + ".auth import login_if_needed\n\n\n"
                f"def {name_py}(driver, base_url) -> None:\n{comment('    # ')}\n" + "\n".join(body) + "\n")
        return GenFile(f"{tdir}/test_{snake(feature)}.py", code, "web", cases)
    # selenium js/ts
    ts = lang == "typescript"
    jest = profile.get("runner") == "jest"
    body = (["    const driver = browser.driver;"] if standard(profile) else []) + ["    const base = process.env.BASE_URL" + (" ?? ''" if ts else " || ''") + ";",
            "    const el = async (css" + (": string" if ts else "") + ") => driver.wait(until.elementLocated(By.css(css)), 20000);"]
    for s in steps:
        a = s["action"]
        css = js_str(s.get("css", ""))
        if a == "goto":
            body.append(f"    await driver.get(base + {js_str(s['path'])});")
            if s["path"] == first and not any("loginIfNeeded" in b for b in body):
                body.append(f"    if (await loginIfNeeded(driver)) await driver.get(base + {js_str(s['path'])});")
        elif a in ("click", "check"):
            body.append(f"    await (await el({css})).click();")
        elif a == "select":
            body.append(f"    await (await el({css})).sendKeys({js_str(s['value'])});")
        elif a == "fill":
            v = f"process.env.{s['env']} ?? ''" if s.get("env") else js_str(s.get("value", ""))
            body.append(f"    {{ const f = await el({css}); await f.clear(); await f.sendKeys({v}); }}")
    if final_path:
        body.append(f"    await driver.wait(until.urlContains({js_str(final_path)}), 20000);")
    if heading:
        body.append(f"    await driver.wait(async () => (await driver.findElement(By.css('body')).getText()).includes({js_str(heading)}), 20000);")
    hooks = ("  let driver" + (": WebDriver" if ts else "") + ";\n  " + ("beforeAll" if jest else "before") + "(async () => { driver = await createDriver(); }" + (", 60000" if jest else "") + ");\n  " + ("afterAll" if jest else "after") + "(async () => { await driver.quit(); });\n")
    if ts:
        head = f"import {{ By, until, WebDriver }} from 'selenium-webdriver';\nimport {{ createDriver }} from '{_rel_import(tdir, 'src/support/driver')}';\nimport {{ loginIfNeeded }} from '{_rel_import(tdir, 'src/support/auth')}';"
    else:
        head = f"const {{ By, until }} = require('selenium-webdriver');\nconst {{ createDriver }} = require('{_rel_import(tdir, 'src/support/driver')}');\nconst {{ loginIfNeeded }} = require('{_rel_import(tdir, 'src/support/auth')}');"
    if standard(profile):
        hooks = "  const browser = useBrowser();\n"
        hooks_imp = _rel_import(tdir, "src/fixtures/test-hooks")
        head = head.replace("import { By, until, WebDriver } from", "import { By, until } from").replace(
            f"import {{ createDriver }} from '{_rel_import(tdir, 'src/support/driver')}';", f"import {{ useBrowser }} from '{hooks_imp}';").replace(
            f"const {{ createDriver }} = require('{_rel_import(tdir, 'src/support/driver')}');", f"const {{ useBrowser }} = require('{hooks_imp}');")
    code = (f"{head}\n\ndescribe({js_str(feature)}, " + ("() => {\n" if jest else "function () {\n  this.timeout(180000);\n") + hooks +
            f"\n  it({js_str(case['key'] + ' ' + case['title'])}, async () => {{\n{comment('    // ')}\n" + "\n".join(body) + "\n  });\n});\n")
    return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.{'test' if jest else 'spec'}.{ext(profile)}", code, "web", cases)


def _selenium_standard_journey(feature: str, case: dict, steps: list[dict], first: str, final_path: str, heading: str,
                               comment, profile: dict, tdir: str, cases: list[dict]) -> GenFile:
    """Full journey for Selenium in the standard framework.

    Navigation goes through the framework's open() (so BASE_URL may hold a path), clicks go through
    the action layer (wait, scroll into view, retry), and each click waits for background requests.
    """
    lang = profile.get("language")
    title = case["key"] + " " + case["title"]
    if lang == "java":
        pkg = java_pkg(profile)
        body = ["        WebDriver driver = driver();", "        ElementActions ui = new ElementActions(driver);", "        BrowserActions browser = new BrowserActions(driver);"]
        for s in steps:
            a, css = s["action"], java_str(s.get("css", ""))
            if a == "goto":
                body.append(f"        browser.open({java_str(s['path'])});")
                if s["path"] == first and not any("Login.ifNeeded" in b for b in body):
                    body.append(f"        if (Login.ifNeeded(driver)) browser.open({java_str(s['path'])});")
                body.append("        Network.waitForRequests(driver);")
            elif a in ("click", "check"):
                body += ["        Network.trackRequests(driver);", f"        ui.{'setChecked' if a == 'check' else 'click'}(By.cssSelector({css}){', true' if a == 'check' else ''});", "        Network.waitForRequests(driver);"]
            elif a == "select":
                body.append(f"        ui.selectByText(By.cssSelector({css}), {java_str(s['value'])});")
            elif a == "fill":
                v = f"Credentials.env({java_str(s['env'])})" if s.get("env") else java_str(s.get("value", ""))
                body.append(f"        ui.type(By.cssSelector({css}), {v});")
        if final_path:
            body.append(f"        browser.waitForUrlContains({java_str(final_path)});")
        if heading:
            body.append(f"        ui.waitForText(By.tagName(\"body\"), {java_str(heading)});")
        imports = ("import org.openqa.selenium.By;\nimport org.openqa.selenium.WebDriver;\nimport org.testng.annotations.Test;\n"
                   f"import {pkg}.actions.BrowserActions;\nimport {pkg}.actions.ElementActions;\nimport {pkg}.base.BaseTest;\n"
                   f"import {pkg}.support.Credentials;\nimport {pkg}.support.Login;\nimport {pkg}.support.Network;\n")
        feat = pascal(feature, "Journey")
        code = (f"package {java_test_pkg(tdir)};\n\n{imports}\npublic class {feat}Test extends BaseTest {{\n\n"
                f"    @Test(description = {java_str(title)})\n    public void {camel(title)[:80]}() {{\n{comment('        // ')}\n" + "\n".join(body) + "\n    }\n}\n")
        return GenFile(f"{tdir}/{feat}Test.java", code, "web", cases)
    if lang == "python":
        body = []
        for s in steps:
            a, css = s["action"], py_str(s.get("css", ""))
            if a == "goto":
                body.append(f"    ui.open({py_str(s['path'])})")
                if s["path"] == first and not any("login_if_needed" in b for b in body):
                    body += ["    if login_if_needed(driver):", f"        ui.open({py_str(s['path'])})"]
                body.append("    wait_for_requests(driver)")
            elif a in ("click", "check"):
                body += ["    track_requests(driver)", f"    ui.{'set_checked' if a == 'check' else 'click'}((By.CSS_SELECTOR, {css}){', True' if a == 'check' else ''})", "    wait_for_requests(driver)"]
            elif a == "select":
                body.append(f"    ui.select_by_text((By.CSS_SELECTOR, {css}), {py_str(s['value'])})")
            elif a == "fill":
                v = f"setting({py_str(s['env'])})" if s.get("env") else py_str(s.get("value", ""))
                body.append(f"    ui.type((By.CSS_SELECTOR, {css}), {v})")
        if final_path:
            body.append(f"    ui.wait_for_url({py_str(final_path)})")
        if heading:
            body.append(f"    ui.wait_for_text_containing((By.TAG_NAME, 'body'), {py_str(heading)})")
        code = ("from selenium.webdriver.common.by import By\n\nfrom framework.config import setting\n"
                "from framework.support.auth import login_if_needed\nfrom framework.support.network import track_requests, wait_for_requests\n\n\n"
                f"def test_{snake(case['key'])}_{snake(case['title'])[:60]}(driver, ui) -> None:\n{comment('    # ')}\n" + "\n".join(body) + "\n")
        return GenFile(f"{tdir}/test_{snake(feature)}.py", code, "web", cases)
    ts = lang == "typescript"
    body = ["    const driver = browser.driver;", "    const ui = browser.ui;"]
    for s in steps:
        a, css = s["action"], js_str(s.get("css", ""))
        if a == "goto":
            body.append(f"    await ui.open({js_str(s['path'])});")
            if s["path"] == first and not any("loginIfNeeded" in b for b in body):
                body.append(f"    if (await loginIfNeeded(driver)) await ui.open({js_str(s['path'])});")
            body.append("    await waitForRequests(driver);")
        elif a in ("click", "check"):
            body += ["    await trackRequests(driver);", f"    await ui.{'setChecked' if a == 'check' else 'click'}(By.css({css}){', true' if a == 'check' else ''});", "    await waitForRequests(driver);"]
        elif a == "select":
            body.append(f"    await ui.selectByText(By.css({css}), {js_str(s['value'])});")
        elif a == "fill":
            v = f"setting({js_str(s['env'])})" if s.get("env") else js_str(s.get("value", ""))
            body.append(f"    await ui.type(By.css({css}), {v});")
    if final_path:
        body.append(f"    await ui.waitForUrl({js_str(final_path)});")
    if heading:
        body.append(f"    await ui.waitForText(By.css('body'), new RegExp({js_str(re.escape(heading))}));")
    rel = lambda target: _rel_import(tdir, target)  # noqa: E731
    if ts:
        head = (f"import {{ By }} from 'selenium-webdriver';\nimport {{ useBrowser }} from '{rel('src/fixtures/test-hooks')}';\n"
                f"import {{ setting }} from '{rel('src/config/config')}';\nimport {{ loginIfNeeded }} from '{rel('src/support/auth')}';\n"
                f"import {{ trackRequests, waitForRequests }} from '{rel('src/support/network')}';")
    else:
        head = (f"const {{ By }} = require('selenium-webdriver');\nconst {{ useBrowser }} = require('{rel('src/fixtures/test-hooks')}');\n"
                f"const {{ setting }} = require('{rel('src/config/config')}');\nconst {{ loginIfNeeded }} = require('{rel('src/support/auth')}');\n"
                f"const {{ trackRequests, waitForRequests }} = require('{rel('src/support/network')}');")
    code = (f"{head}\n\ndescribe({js_str(feature)}, function () {{\n  this.timeout(180000);\n  const browser = useBrowser();\n"
            f"\n  it({js_str(title)}, async () => {{\n{comment('    // ')}\n" + "\n".join(body) + "\n  });\n});\n")
    return GenFile(f"{tdir}/{snake(feature).replace('_', '-')}.spec.{ext(profile)}", code, "web", cases)
