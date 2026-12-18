"""Code generation for every framework combination in the wizard (plan 9.1).

Output follows the framework profile: language, tool, runner, folders,
naming, base classes and locator strategy. Credentials always come from
environment variables, never from code. Every framework gets the OTP
provider interface with manual, TOTP and mailbox implementations (7.13.6).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from string import Template

from .naming import camel, comment_safe, java_str, js_str, pascal, py_str, snake, unique

AUTOMATABLE = {"Positive", "Negative", "Boundary and edge", "Functional", "Pricing and rating", "Data integrity", "Security", "Integration and API"}
ERROR_SELECTOR = "[role=alert], .error, .invalid-feedback, .field-error, [aria-invalid=true]"
# Pages often keep an empty, hidden error box in the markup. Only visible errors count.
ERROR_SELECTOR_VISIBLE = ", ".join(f"{part.strip()}:visible" for part in ERROR_SELECTOR.split(","))


@dataclass
class GenFile:
    path: str
    code: str
    kind: str = "support"  # support | page | web | api
    cases: list = field(default_factory=list)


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


def page_dir(profile: dict) -> str:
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


def page_class(name: str, profile: dict) -> str:
    suffix = profile.get("naming", {}).get("page_suffix", "Page")
    base = pascal(name, "Home")
    return base if base.endswith(suffix) else base + suffix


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

/** Page object for ${url}. Generated by SpecPilot from exploration. */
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
        return GenFile(f"{page_dir(profile)}/{cls}.{ext(profile)}", code, "page")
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
    """Page object for ${url}. Generated by SpecPilot from exploration."""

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

/** Page object for ${url}. Generated by SpecPilot from exploration. */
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
/** Page object for ${url}. Generated by SpecPilot from exploration. */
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
        return GenFile(f"{page_dir(profile)}/{cls}.{ext(profile)}", code, "page")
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
            acc = lambda f: f"find({f['ident']})"  # noqa: E731
        actions = []
        for f in fields:
            if _fillable(f):
                if f.get("kind") == "select":
                    actions.append(f"    public void select{pascal(f['ident'])}(String value) {{\n        new org.openqa.selenium.support.ui.Select({acc(f)}).selectByVisibleText(value);\n    }}")
                else:
                    actions.append(f"    public void fill{pascal(f['ident'])}(String value) {{\n        type({acc(f)}, value);\n    }}")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"    public void click{pascal(f['ident'])}() {{\n        click({acc(f)});\n    }}")
        code = T("""
package ${pkg}.pages;

import org.openqa.selenium.WebDriver;
${imports}

/** Page object for ${url}. Generated by SpecPilot from exploration. */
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
                    actions.append(f"    def select_{f['snake']}(self, value: str) -> None:\n        Select(self.find(self.{f['snake'].upper()})).select_by_visible_text(value)")
                else:
                    actions.append(f"    def fill_{f['snake']}(self, value: str) -> None:\n        self.type(self.{f['snake'].upper()}, value)")
            elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
                actions.append(f"    def click_{f['snake']}(self) -> None:\n        self.click(self.{f['snake'].upper()})")
        code = T('''
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from pages.base_page import ${base}


class ${cls}(${base}):
    """Page object for ${url}. Generated by SpecPilot from exploration."""

    PATH = ${path}
${setup_decl}${decls}

    def open(self) -> None:
        ${open_call}

${actions}
''', base=base_name, cls=cls, url=comment_safe(url), path=py_str(path_url), setup_decl=(f"    # {setup_note}\n    SETUP = [{', '.join('(' + py_str(a) + ', ' + py_str(b) + ')' for a, b in steps)}]\n" if steps else ""), open_call=("self.goto(self.PATH, self.SETUP)" if steps else "self.goto(self.PATH)") if profile.get("scaffold") else "self.driver.get(self.base_url + self.PATH)", decls=decls, actions="\n\n".join(actions))
        return GenFile(f"{page_dir(profile)}/{snake(cls)}.py", code, "page")
    ts = lang == "typescript"
    decls = "\n".join(f"  static readonly {f['ident']} = {locator_expr(f, profile)};" if ts else f"  static {f['ident']} = {locator_expr(f, profile)};" for f in fields)
    actions = []
    for f in fields:
        if _fillable(f):
            actions.append(f"  async fill{pascal(f['ident'])}(value{': string' if ts else ''}) {{\n    await this.type({cls}.{f['ident']}, value);\n  }}")
        elif f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
            actions.append(f"  async click{pascal(f['ident'])}() {{\n    await this.click({cls}.{f['ident']});\n  }}")
    imp = "import { By, WebDriver } from 'selenium-webdriver';\nimport { BasePage } from './BasePage';" if ts else "const { By } = require('selenium-webdriver');\nconst { BasePage } = require('./BasePage');"
    exp = "export class" if ts else "class"
    tail = "" if ts else f"\n\nmodule.exports = {{ {cls} }};\n"
    code = T("""
${imp}

/** Page object for ${url}. Generated by SpecPilot from exploration. */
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
    return GenFile(f"{page_dir(profile)}/{cls}.{ext(profile)}", code, "page")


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
    text = _case_text(case).lower()
    best, best_len = None, 0
    for f in fields:
        if not _fillable(f):
            continue
        for name in {(f.get("label") or "").strip().lower().rstrip("*").strip(), " ".join(re.findall(r"[a-z]+", snake(f.get("name", "")).replace("_", " ")))}:
            if len(name) >= 3 and re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", text) and len(name) > best_len:
                best, best_len = f, len(name)
    return best


def _invalid_value(f: dict, case: dict) -> str:
    """A value that breaks the rule in this case, for the field under test."""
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
    if f.get("required"):
        return ""
    return "!!invalid!!"


def _quoted(text: str) -> list[str]:
    return [q.strip() for q in re.findall(r"[\"\u201c]([^\"\u201d]{2,80})[\"\u201d]", text) if q.strip()]


RISKY_SUBMIT = re.compile(r"(?i)\b(proceed|pay|payment|place order|order|checkout|purchase|buy|book|confirm|submit)\b")


def _native_check(f: dict, case: dict) -> bool:
    """True when the browser itself can reject the bad value (no submit needed)."""
    title = (case.get("title") or "").lower()
    if re.search(r"mandatory|required|empty|blank", title):
        return bool(f.get("required"))
    return f.get("data_type") in ("email", "number", "range", "url") or bool(f.get("pattern") or f.get("min") or f.get("max"))


def plan_case(case: dict, fields: list[dict], allow_irreversible: bool = False) -> dict:
    """Decide fills, the button to press and the checks for one case."""
    data = _parse_data(case)
    fillable = [f for f in fields if _fillable(f)]
    target = _target_field(case, fields)
    text = _case_text(case)
    err = _expect_error(case)
    form = [f for f in fillable if not _is_widget(f)]
    plan = {"fills": [], "submit": None, "error": err, "title": "", "texts": [], "target": target}
    buttons = [f for f in fields if f.get("kind") == "button" and not f.get("irreversible")]
    if target is not None and _is_widget(target):
        v, env = _value_for(target, data, case)
        if err is True:
            v, env = _invalid_value(target, case), False
        plan["fills"] = [(target, v, env)]
        if target.get("kind") != "select":
            plan["submit"] = next((b for b in buttons if SEARCH_BUTTON.search(b.get("label", "") + " " + b.get("name", ""))), None)
    elif form and (target is not None or (FORM_WORDS.search(text) and not PAGE_WORDS.search(case.get("title", "")))):
        for f in form:
            v, env = _value_for(f, data, case)
            if f is target and err is True and not env:
                v = _invalid_value(f, case)
            elif err is True and not env and target is not None and v == "" and f is not target:
                v = str(f.get("sample") or "Test value")  # only the field under test is wrong
            plan["fills"].append((f, v, env))
        form_buttons = [b for b in buttons if not SEARCH_BUTTON.search(b.get("label", "") + " " + b.get("name", "")) or not any(_is_widget(f) for f in fillable)]
        # Only a button that reads like a submit. Never a menu, avatar or header button picked by position.
        plan["submit"] = next((b for b in form_buttons if SUBMIT_LABEL.search(b.get("label", "") + " " + b.get("name", ""))), None)
        risky = next((b for b in fields if b.get("kind") == "button" and b.get("irreversible") and RISKY_SUBMIT.search(b.get("label", ""))), None)
        if plan["submit"] is None and risky is not None:
            if allow_irreversible:
                plan["submit"] = risky
            elif err is True and not (target is not None and _native_check(target, case)):
                plan["skip"] = (f"The form is sent with '{risky.get('label', '').strip()}', which SpecPilot treats as irreversible. "
                                "Allow irreversible actions on this test environment to automate this check.")
    else:
        # A page level check (title, heading, content, links): open the page and look, change nothing.
        if err is True:
            plan["error"] = None
    if re.search(r"(?i)\btitle\b", case.get("title", "")):
        q = _quoted(case.get("title", ""))
        plan["title"] = q[0] if q else ""
    elif re.search(r"(?i)\b(heading|shows|displays|label)\b", case.get("title", "")):
        plan["texts"] = _quoted(case.get("title", ""))[:1]
    exp = _expected_text(case)
    if exp:
        plan["texts"].append(exp)
    return plan


# --------------------------------------------------------------------------- tests


def test_file(feature: str, cases: list[dict], page: dict, profile: dict) -> GenFile:
    """One test file per feature. ``page`` is {name, url, elements}."""
    fields = _fields(page.get("elements", []))
    cls = page_class(page["name"], profile)
    tool, lang = profile.get("tool"), profile.get("language")
    auto = [c for c in cases if c.get("automation_candidate", True) and c.get("test_type") in AUTOMATABLE]
    manual = [c for c in cases if c not in auto]
    allow_irr = bool(profile.get("allow_irreversible"))
    plans = {id(c): plan_case(c, fields, allow_irr) for c in auto}
    blocked = [c for c in auto if plans[id(c)].get("skip")]
    auto = [c for c in auto if c not in blocked]
    manual = [dict(c, _skip_reason=plans[id(c)]["skip"]) for c in blocked] + manual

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
            body = [f"    const p = new {cls}(page);", "    await p.open();"]
            for f, v, env in plan["fills"]:
                arg = f"process.env.{v} ?? ''" if env else js_str(v)
                body.append(f"    await p.{'select' if f.get('kind') == 'select' else 'fill'}{pascal(f['ident'])}({arg});")
            if plan["submit"]:
                body.append(f"    await p.click{pascal(plan['submit']['ident'])}();")
            err = plan["error"]
            if err is True:
                body.append(f"    await expect(page.locator({js_str(REJECT_SELECTOR_VISIBLE)}).first()).toBeVisible();")
            elif err is False:
                body.append(f"    await expect(page.locator({js_str(ERROR_SELECTOR_VISIBLE)})).toHaveCount(0);")
            if plan["title"]:
                body.append(f"    await expect(page).toHaveTitle(new RegExp({js_str(re.escape(plan['title']))}));")
            for t in plan["texts"]:
                body.append(f"    await expect(page.locator('body')).toContainText({js_str(t)});")
            if c.get("test_type") == "Security":
                body.append("    page.on('dialog', () => { throw new Error('Script executed from user input'); });")
                body.append("    await expect(page.locator('body')).not.toContainText(/SQL|syntax error|stack trace/i);")
            blocks.append(f"  test({js_str(c['key'] + ' ' + c['title'])}, async ({{ page }}) => {{\n{steps_comment(c, '    // ')}\n" + "\n".join(body) + "\n  });")
        for c in manual:
            blocks.append(f"  test.fixme({js_str(c['key'] + ' ' + c['title'])}, async () => {{\n{steps_comment(c, '    // ')}\n    // {comment_safe(why(c, 'Needs human review: not an automation candidate.'))}\n  }});")
        imp_page = _rel_import(test_dir(profile), f"{page_dir(profile)}/{cls}")
        head = f"import {{ test, expect }} from '@playwright/test';\nimport {{ {cls} }} from '{imp_page}';" if ts else f"const {{ test, expect }} = require('@playwright/test');\nconst {{ {cls} }} = require('{imp_page}');"
        code = f"{head}\n\ntest.describe({js_str(feature)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
        return GenFile(f"{test_dir(profile)}/{snake(feature).replace('_', '-')}.spec.{ext(profile)}", code, "web")
    if tool == "playwright" and lang == "python":
        blocks = []
        mod = page_dir(profile).replace("/", ".")
        for c in auto:
            plan = plans[id(c)]
            body = [f"    p = {cls}(page)", "    p.open()"]
            for f, v, env in plan["fills"]:
                arg = f"os.environ.get({py_str(v)}, '')" if env else py_str(v)
                body.append(f"    p.{'select' if f.get('kind') == 'select' else 'fill'}_{f['snake']}({arg})")
            if plan["submit"]:
                body.append(f"    p.click_{plan['submit']['snake']}()")
            err = plan["error"]
            if err is True:
                body.append(f"    expect(page.locator({py_str(REJECT_SELECTOR_VISIBLE)}).first).to_be_visible()")
            elif err is False:
                body.append(f"    expect(page.locator({py_str(ERROR_SELECTOR_VISIBLE)})).to_have_count(0)")
            if plan["title"]:
                body.append(f"    expect(page).to_have_title(re.compile(re.escape({py_str(plan['title'])})))")
            for t in plan["texts"]:
                body.append(f"    expect(page.locator('body')).to_contain_text({py_str(t)})")
            if c.get("test_type") == "Security":
                body.append("    expect(page.locator('body')).not_to_contain_text(re.compile('SQL|syntax error|stack trace', re.I))")
            blocks.append(f"def test_{snake(c['key'])}_{snake(c['title'])[:60]}(page: Page) -> None:\n{steps_comment(c, '    # ')}\n" + "\n".join(body))
        for c in manual:
            blocks.append(f"@pytest.mark.skip(reason={py_str(why(c, 'Needs human review: not an automation candidate'))})\ndef test_{snake(c['key'])}_{snake(c['title'])[:60]}() -> None:\n{steps_comment(c, '    # ')}\n    pass")
        code = f"import os\nimport re\n\nimport pytest\nfrom playwright.sync_api import Page, expect\n\nfrom {mod}.{snake(cls)} import {cls}\n\n\n" + "\n\n\n".join(blocks) + "\n"
        return GenFile(f"{test_dir(profile)}/test_{snake(feature)}.py", code, "web")
    if lang == "java":
        pkg = java_pkg(profile)
        junit = profile.get("runner") == "junit5"
        blocks = []
        for c in auto:
            plan = plans[id(c)]
            if tool == "playwright":
                body = [f"        {cls} p = new {cls}(page);", "        p.open();"]
            else:
                body = [f"        {cls} p = new {cls}(driver);", "        p.open();"]
            for f, v, env in plan["fills"]:
                arg = f"Credentials.env({java_str(v)})" if env else java_str(v)
                body.append(f"        p.{'select' if f.get('kind') == 'select' else 'fill'}{pascal(f['ident'])}({arg});")
            if plan["submit"]:
                body.append(f"        p.click{pascal(plan['submit']['ident'])}();")
            err = plan["error"]
            if tool == "playwright":
                if err is True:
                    body.append(f"        assertThat(page.locator({java_str(REJECT_SELECTOR_VISIBLE)}).first()).isVisible();")
                elif err is False:
                    body.append(f"        assertThat(page.locator({java_str(ERROR_SELECTOR_VISIBLE)})).hasCount(0);")
            else:
                if err is True:
                    body.append(f"        assertTrue(p.isVisible(By.cssSelector({java_str(REJECT_SELECTOR)})), \"Validation error should be shown\");")
                elif err is False:
                    body.append(f"        assertTrue(driver.findElements(By.cssSelector({java_str(ERROR_SELECTOR)})).stream().noneMatch(e -> e.isDisplayed()), \"No validation error expected\");")
            if plan["title"] and tool == "playwright":
                body.append(f"        assertThat(page).hasTitle(java.util.regex.Pattern.compile(java.util.regex.Pattern.quote({java_str(plan['title'])})));")
            elif plan["title"]:
                body.append(f"        new org.openqa.selenium.support.ui.WebDriverWait(driver, java.time.Duration.ofSeconds(10)).until(d -> d.getTitle().contains({java_str(plan['title'])}));")
            for exp_text in plan["texts"]:
                if tool == "playwright":
                    body.append(f"        assertThat(page.locator(\"body\")).containsText({java_str(exp_text)});")
                else:
                    body.append(f"        new org.openqa.selenium.support.ui.WebDriverWait(driver, java.time.Duration.ofSeconds(10)).until(d -> d.findElement(By.tagName(\"body\")).getText().contains({java_str(exp_text)}));")
            ann = f"    @Test\n    @DisplayName({java_str(c['key'] + ' ' + c['title'])})" if junit else f"    @Test(description = {java_str(c['key'] + ' ' + c['title'])})"
            blocks.append(f"{ann}\n    public void {camel(c['key'] + ' ' + c['title'])[:80]}() {{\n{steps_comment(c, '        // ')}\n" + "\n".join(body) + "\n    }")
        for c in manual:
            ann = f"    @Test\n    @Disabled({java_str(why(c, 'Needs human review'))})" if junit else f"    @Test(enabled = false, description = {java_str(why(c, 'Needs human review'))})"
            blocks.append(f"{ann}\n    public void {camel(c['key'] + ' ' + c['title'])[:80]}() {{\n{steps_comment(c, '        // ')}\n    }}")
        if tool == "playwright":
            imports = "import static com.microsoft.playwright.assertions.PlaywrightAssertions.assertThat;\n"
        else:
            imports = "import org.openqa.selenium.By;\n" + ("import static org.junit.jupiter.api.Assertions.assertTrue;\n" if junit else "import static org.testng.Assert.assertTrue;\n")
        imports += "import org.junit.jupiter.api.*;\n" if junit else "import org.testng.annotations.Test;\n"
        code = f"package {pkg}.tests;\n\n{imports}import {pkg}.base.BaseTest;\nimport {pkg}.pages.{cls};\nimport {pkg}.support.Credentials;\n\npublic class {feat}Test extends BaseTest {{\n\n" + "\n\n".join(blocks) + "\n}\n"
        return GenFile(f"{test_dir(profile)}/{feat}Test.java", code, "web")
    if tool == "cypress":
        blocks = []
        for c in auto:
            plan = plans[id(c)]
            body = [f"    const p = new {cls}().open();"]
            for f, v, env in plan["fills"]:
                arg = f"Cypress.env({js_str(v)})" if env else js_str(v)
                if v == "" and not env:
                    body.append(f"    p.{f['ident']}().clear();")
                    continue
                body.append(f"    p.{'select' if f.get('kind') == 'select' else 'fill'}{pascal(f['ident'])}({arg});")
            if plan["submit"]:
                body.append(f"    p.click{pascal(plan['submit']['ident'])}();")
            err = plan["error"]
            if err is True:
                body.append(f"    cy.get({js_str(REJECT_SELECTOR)}).filter(':visible').should('have.length.greaterThan', 0);")
            elif err is False:
                body.append(f"    cy.get('body').find({js_str(ERROR_SELECTOR)}).filter(':visible').should('have.length', 0);")
            if plan["title"]:
                body.append(f"    cy.title().should('include', {js_str(plan['title'])});")
            for t in plan["texts"]:
                body.append(f"    cy.contains({js_str(t)}).should('be.visible');")
            if c.get("test_type") == "Security":
                body.append("    cy.on('window:alert', () => { throw new Error('Script executed from user input'); });")
            blocks.append(f"  it({js_str(c['key'] + ' ' + c['title'])}, () => {{\n{steps_comment(c, '    // ')}\n" + "\n".join(body) + "\n  });")
        for c in manual:
            blocks.append(f"  it.skip({js_str(c['key'] + ' ' + c['title'])}, () => {{\n{steps_comment(c, '    // ')}\n    // {comment_safe(why(c, 'Needs human review.'))}\n  }});")
        imp_page = _rel_import(test_dir(profile), f"{page_dir(profile)}/{cls}")
        head = f"import {{ {cls} }} from '{imp_page}';"
        code = f"{head}\n\ndescribe({js_str(feature)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
        return GenFile(f"{test_dir(profile)}/{snake(feature).replace('_', '-')}.cy.{ext(profile)}", code, "web")
    if lang == "python":  # selenium python
        blocks = []
        mod = page_dir(profile).replace("/", ".")
        for c in auto:
            plan = plans[id(c)]
            body = [f"    p = {cls}(driver, base_url)", "    p.open()"]
            for f, v, env in plan["fills"]:
                arg = f"os.environ.get({py_str(v)}, '')" if env else py_str(v)
                body.append(f"    p.{'select' if f.get('kind') == 'select' else 'fill'}_{f['snake']}({arg})")
            if plan["submit"]:
                body.append(f"    p.click_{plan['submit']['snake']}()")
            err = plan["error"]
            if err is True:
                body.append(f"    assert p.is_visible((By.CSS_SELECTOR, {py_str(REJECT_SELECTOR)})), 'Validation error should be shown'")
            elif err is False:
                body.append(f"    assert not [e for e in driver.find_elements(By.CSS_SELECTOR, {py_str(ERROR_SELECTOR)}) if e.is_displayed()], 'No validation error expected'")
            if plan["title"]:
                body.append(f"    WebDriverWait(driver, 10).until(lambda d: {py_str(plan['title'])} in d.title)")
            for t in plan["texts"]:
                body.append(f"    WebDriverWait(driver, 10).until(lambda d: {py_str(t)} in d.find_element(By.TAG_NAME, 'body').text)")
            blocks.append(f"def test_{snake(c['key'])}_{snake(c['title'])[:60]}(driver, base_url) -> None:\n{steps_comment(c, '    # ')}\n" + "\n".join(body))
        for c in manual:
            blocks.append(f"@pytest.mark.skip(reason={py_str(why(c, 'Needs human review'))})\ndef test_{snake(c['key'])}_{snake(c['title'])[:60]}() -> None:\n{steps_comment(c, '    # ')}\n    pass")
        code = f"import os\n\nimport pytest\nfrom selenium.webdriver.common.by import By\nfrom selenium.webdriver.support.ui import WebDriverWait\n\nfrom {mod}.{snake(cls)} import {cls}\n\n\n" + "\n\n\n".join(blocks) + "\n"
        return GenFile(f"{test_dir(profile)}/test_{snake(feature)}.py", code, "web")
    # selenium js/ts with mocha or jest
    ts = lang == "typescript"
    jest = profile.get("runner") == "jest"
    blocks = []
    for c in auto:
        plan = plans[id(c)]
        body = [f"    const p = new {cls}(driver);", "    await p.open();"]
        for f, v, env in plan["fills"]:
            arg = f"process.env.{v} ?? ''" if env else js_str(v)
            body.append(f"    await p.fill{pascal(f['ident'])}({arg});")
        if plan["submit"]:
            body.append(f"    await p.click{pascal(plan['submit']['ident'])}();")
        err = plan["error"]
        if err is True:
            body.append(f"    assert.ok(await p.isVisible(By.css({js_str(REJECT_SELECTOR)})), 'Validation error should be shown');")
        elif err is False:
            body.append(f"    assert.strictEqual((await Promise.all((await driver.findElements(By.css({js_str(ERROR_SELECTOR)}))).map((e) => e.isDisplayed()))).filter(Boolean).length, 0, 'No validation error expected');")
        if plan["title"]:
            body.append(f"    await driver.wait(async () => (await driver.getTitle()).includes({js_str(plan['title'])}), 10000, {js_str('Expected the title to include ' + plan['title'])});")
        for t in plan["texts"]:
            body.append(f"    await driver.wait(async () => (await driver.findElement(By.css('body')).getText()).includes({js_str(t)}), 10000, {js_str('Expected to see ' + t)});")
        blocks.append(f"  it({js_str(c['key'] + ' ' + c['title'])}, async () => {{\n{steps_comment(c, '    // ')}\n" + "\n".join(body) + "\n  });")
    for c in manual:
        blocks.append(f"  it.skip({js_str(c['key'] + ' ' + c['title'])}, async () => {{\n{steps_comment(c, '    // ')}\n    // {comment_safe(why(c, 'Needs human review.'))}\n  }});")
    imp_page = _rel_import(test_dir(profile), f"{page_dir(profile)}/{cls}")
    hooks = ("  let driver" + (": WebDriver" if ts else "") + ";\n  beforeAll(async () => { driver = await createDriver(); });\n  afterAll(async () => { await driver.quit(); });\n") if jest else ("  let driver" + (": WebDriver" if ts else "") + ";\n  before(async () => { driver = await createDriver(); });\n  after(async () => { await driver.quit(); });\n")
    if ts:
        head = f"import assert from 'node:assert';\nimport {{ By, WebDriver }} from 'selenium-webdriver';\nimport {{ createDriver }} from '../src/support/driver';\nimport {{ {cls} }} from '{imp_page}';"
    else:
        head = f"const assert = require('node:assert');\nconst {{ By }} = require('selenium-webdriver');\nconst {{ createDriver }} = require('../src/support/driver');\nconst {{ {cls} }} = require('{imp_page}');"
    if jest:
        hooks = hooks.replace("beforeAll(async", "beforeAll(async").replace("});\n  afterAll", "}, 60000);\n  afterAll")
    code = f"{head}\n\ndescribe({js_str(feature)}, function () {{\n" + ("  this.timeout(120000);\n" if not jest else "") + hooks + "\n" + "\n\n".join(blocks) + "\n});\n"
    if jest:
        code = code.replace("describe(" + js_str(feature) + ", function () {", "describe(" + js_str(feature) + ", () => {")
    return GenFile(f"{test_dir(profile)}/{snake(feature).replace('_', '-')}.{'test' if jest else 'spec'}.{ext(profile)}", code, "web")
