"""Step recording for generated tests.

Every generated test can write down what it does: which element it used (the variable name in
the page object), the action, the value, each check, the browser console and a screenshot of
the last page. AutoQA Studio sets ``AUTOQA_STEPS_DIR`` for a run and reads the files for the
report. Without that variable the recorder does nothing, so the tests behave the same
everywhere else.

The code generator writes plain page objects and tests. ``record_steps`` adds the recording
calls to them in one place, for every tool and language.
"""

from __future__ import annotations

import re
from dataclasses import replace

from .codegen import (
    ACCEPT_SELECTOR, ACCEPT_SELECTOR_VISIBLE, OPEN_MSG, REJECT_SELECTOR, REJECT_SELECTOR_VISIBLE, SQL_ERROR, GenFile, _rel_import,
    java_pkg, network_path, standard,
)
from .naming import java_str, js_str, py_str

#: Values of these elements never reach the step files.
SECRET_NAME = r"pass(word|code|wd)?|pwd|secret|otp|one.?time|cvv|cvc|token|card.?(number|no|expiry|cvv)|\bpin\b"

_TS = """import * as fs from 'node:fs';
import * as path from 'node:path';
__TYPE_IMPORT__
/**
 * Writes down what each test does, for the run report of AutoQA Studio: the element, the action,
 * the value, each check, the browser console and a screenshot of the last page.
 * It only works when AUTOQA_STEPS_DIR is set, and it never fails a test.
 */
const SECRET = /__SECRET__/i;
let current = '';

function folder(): string {
  return process.env.AUTOQA_STEPS_DIR || '';
}

function write(entry: Record<string, unknown>): void {
  if (!folder() || !current) return;
  try {
    fs.appendFileSync(path.join(folder(), `${current}.jsonl`), JSON.stringify({ t: Date.now(), ...entry }) + '\\n');
  } catch {
    // Recording must never fail a test.
  }
}

/** Starts the record of one test case. */
export function startCase(key: string__START_ARG__): void {
  current = key;
  if (!folder()) return;
  try {
    fs.mkdirSync(folder(), { recursive: true });
    fs.writeFileSync(path.join(folder(), `${key}.jsonl`), '');
  } catch {
    return;
  }
__LISTEN__}

/** Records one action. The element is the variable name in the page object. */
export function step(element: string, action: string, value: string = ''): void {
  write({ kind: 'step', element, action, value: value && SECRET.test(element) ? '******' : String(value) });
}

/** Records a check before it runs. */
export function check(text: string): void {
  write({ kind: 'check', text });
}

/** Saves the screenshot and the address of the last page. */
export async function finishCase(__FINISH_ARG__): Promise<void> {
  if (!folder() || !current) return;
  try {
__FINISH__
  } catch {
    // The browser may be closed already.
  }
  current = '';
}
"""

_PW_LISTEN = """  page?.on('console', (message) => write({ kind: 'log', level: message.type(), text: message.text().slice(0, 1000) }));
  page?.on('pageerror', (error) => write({ kind: 'log', level: 'error', text: String(error.message).slice(0, 1000) }));
  page?.on('response', (response) => {
    if (response.status() >= 400) write({ kind: 'log', level: 'network', text: `${response.status()} ${response.request().method()} ${response.url()}`.slice(0, 1000) });
  });
"""
_PW_FINISH = """    write({ kind: 'page', url: page.url(), title: await page.title() });
    await page.screenshot({ path: path.join(folder(), `${current}.png`) });"""
_SE_FINISH = """    write({ kind: 'page', url: await driver.getCurrentUrl(), title: await driver.getTitle() });
    fs.writeFileSync(path.join(folder(), `${current}.png`), await driver.takeScreenshot(), 'base64');
    for (const entry of await driver.manage().logs().get('browser')) write({ kind: 'log', level: entry.level.name.toLowerCase(), text: entry.message.slice(0, 1000) });"""


def _ts_recorder(tool: str) -> str:
    pw = tool == "playwright"
    return (_TS.replace("__SECRET__", SECRET_NAME)
            .replace("__TYPE_IMPORT__", "import type { Page } from '@playwright/test';\n" if pw else "import type { WebDriver } from 'selenium-webdriver';\n")
            .replace("__START_ARG__", ", page?: Page" if pw else "").replace("__LISTEN__", _PW_LISTEN if pw else "")
            .replace("__FINISH_ARG__", "page: Page" if pw else "driver: WebDriver").replace("__FINISH__", _PW_FINISH if pw else _SE_FINISH))


def _js_recorder(tool: str) -> str:
    code = _ts_recorder(tool)
    code = re.sub(r"import type .*\n", "", code)
    code = re.sub(r"import \* as (\w+) from '([^']+)';", r"const \1 = require('\2');", code)
    code = code.replace("(entry: Record<string, unknown>): void", "(entry)").replace("(key: string, page?: Page): void", "(key, page)").replace("(key: string): void", "(key)")
    code = code.replace("(element: string, action: string, value: string = ''): void", "(element, action, value = '')").replace("(text: string): void", "(text)")
    code = code.replace("(page: Page): Promise<void>", "(page)").replace("(driver: WebDriver): Promise<void>", "(driver)").replace("folder(): string", "folder()")
    code = re.sub(r"export (async )?function", lambda m: f"{m.group(1) or ''}function", code)
    return code + "\nmodule.exports = { startCase, step, check, finishCase };\n"


_PY = '''"""Writes down what each test does, for the run report of AutoQA Studio.

It records the element, the action, the value, each check, the browser console and a screenshot
of the last page. It only works when AUTOQA_STEPS_DIR is set, and it never fails a test.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

SECRET = re.compile(r"__SECRET__", re.I)
_current = {"key": ""}


def _folder() -> str:
    return os.environ.get("AUTOQA_STEPS_DIR", "")


def _write(**entry) -> None:
    if not _folder() or not _current["key"]:
        return
    try:
        with open(Path(_folder()) / f"{_current['key']}.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps({"t": int(time.time() * 1000), **entry}) + "\\n")
    except OSError:
        pass  # Recording must never fail a test.


def start_case(key: str, page=None) -> None:
    """Start the record of one test case."""
    _current["key"] = key
    if not _folder():
        return
    try:
        Path(_folder()).mkdir(parents=True, exist_ok=True)
        (Path(_folder()) / f"{key}.jsonl").write_text("", encoding="utf-8")
    except OSError:
        return
__LISTEN__

def step(element: str, action: str, value: str = "") -> None:
    """Record one action. The element is the variable name in the page object."""
    _write(kind="step", element=element, action=action, value="******" if value and SECRET.search(element) else str(value))


def check(text: str) -> None:
    """Record a check before it runs."""
    _write(kind="check", text=text)


def finish_case(__ARG__) -> None:
    """Save the screenshot and the address of the last page."""
    if not _folder() or not _current["key"]:
        return
    try:
__FINISH__
    except Exception:  # noqa: BLE001 - the browser may be closed already
        pass
    _current["key"] = ""
'''

_PY_PW_LISTEN = '''    if page is not None:
        page.on("console", lambda message: _write(kind="log", level=message.type, text=message.text[:1000]))
        page.on("pageerror", lambda error: _write(kind="log", level="error", text=str(error)[:1000]))
        page.on("response", lambda r: _write(kind="log", level="network", text=f"{r.status} {r.request.method} {r.url}"[:1000]) if r.status >= 400 else None)

'''
_PY_PW_FINISH = '''        _write(kind="page", url=page.url, title=page.title())
        page.screenshot(path=str(Path(_folder()) / f"{_current['key']}.png"))'''
_PY_SE_FINISH = '''        _write(kind="page", url=driver.current_url, title=driver.title)
        driver.save_screenshot(str(Path(_folder()) / f"{_current['key']}.png"))
        for entry in driver.get_log("browser"):
            _write(kind="log", level=str(entry.get("level", "")).lower(), text=str(entry.get("message", ""))[:1000])'''

_JAVA = """package __PKG__.support;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.util.function.Supplier;
import java.util.regex.Pattern;
__IMPORTS__
/**
 * Writes down what each test does, for the run report of AutoQA Studio: the element, the action,
 * the value, each check, the browser console and a screenshot of the last page.
 * It only works when AUTOQA_STEPS_DIR is set, and it never fails a test.
 */
public final class Steps {
    private static final Pattern SECRET = Pattern.compile(__SECRET__, Pattern.CASE_INSENSITIVE);
    private static final ThreadLocal<String> CURRENT = new ThreadLocal<>();

    private Steps() {}

    private static Path folder() {
        String dir = System.getenv("AUTOQA_STEPS_DIR");
        return dir == null || dir.isEmpty() ? null : Paths.get(dir);
    }

    private static String quote(String text) {
        StringBuilder out = new StringBuilder("\\"");
        for (char c : (text == null ? "" : text).toCharArray()) {
            if (c == '"' || c == '\\\\') {
                out.append('\\\\').append(c);
            } else if (c < 0x20) {
                out.append(String.format("\\\\u%04x", (int) c));
            } else {
                out.append(c);
            }
        }
        return out.append('"').toString();
    }

    private static void write(String... pairs) {
        String key = CURRENT.get();
        if (folder() == null || key == null) {
            return;
        }
        StringBuilder line = new StringBuilder("{\\"t\\":").append(System.currentTimeMillis());
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            line.append(',').append(quote(pairs[i])).append(':').append(quote(pairs[i + 1]));
        }
        try {
            Files.write(folder().resolve(key + ".jsonl"), (line + "}\\n").getBytes(StandardCharsets.UTF_8), StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (java.io.IOException e) {
            // Recording must never fail a test.
        }
    }

    private static String cut(String text) {
        return text != null && text.length() > 1000 ? text.substring(0, 1000) : text;
    }

    /** Starts the record of one test case. */
    public static void startCase(String key__START_ARG__) {
        CURRENT.set(key);
        if (folder() == null) {
            return;
        }
        try {
            Files.createDirectories(folder());
            Files.write(folder().resolve(key + ".jsonl"), new byte[0]);
        } catch (java.io.IOException e) {
            return;
        }
__LISTEN__    }

    /** Records one action. The element is the variable name in the page object. */
    public static void step(String element, String action, String value) {
        write("kind", "step", "element", element, "action", action, "value", !value.isEmpty() && SECRET.matcher(element).find() ? "******" : value);
    }

    public static void step(String element, String action) {
        step(element, action, "");
    }

    /** Records a check before it runs. */
    public static void check(String text) {
        write("kind", "check", "text", text);
    }

    /** Saves the screenshot and the address of the last page. */
    public static void finishCase(Supplier<__TYPE__> browser) {
        String key = CURRENT.get();
        if (folder() == null || key == null) {
            return;
        }
        try {
__FINISH__
        } catch (Exception e) {
            // The browser may be closed already.
        }
        CURRENT.remove();
    }
}
"""
_JAVA_PW_LISTEN = """        page.onConsoleMessage(message -> write("kind", "log", "level", message.type(), "text", cut(message.text())));
        page.onPageError(error -> write("kind", "log", "level", "error", "text", cut(error)));
        page.onResponse(response -> {
            if (response.status() >= 400) {
                write("kind", "log", "level", "network", "text", cut(response.status() + " " + response.request().method() + " " + response.url()));
            }
        });
"""
_JAVA_PW_FINISH = """            Page page = browser.get();
            write("kind", "page", "url", page.url(), "title", page.title());
            page.screenshot(new Page.ScreenshotOptions().setPath(folder().resolve(key + ".png")));"""
_JAVA_SE_FINISH = """            WebDriver driver = browser.get();
            write("kind", "page", "url", driver.getCurrentUrl(), "title", driver.getTitle());
            Files.write(folder().resolve(key + ".png"), ((TakesScreenshot) driver).getScreenshotAs(OutputType.BYTES));
            for (LogEntry entry : driver.manage().logs().get(LogType.BROWSER)) {
                write("kind", "log", "level", entry.getLevel().getName().toLowerCase(), "text", cut(entry.getMessage()));
            }"""

_CY_TS = """/**
 * Writes down what each test does, for the run report of AutoQA Studio: the element, the action,
 * the value, each check and a screenshot of the last page.
 * It only works when AUTOQA_STEPS_DIR is set (CYPRESS_AUTOQA_STEPS_DIR for the Cypress process).
 */
const SECRET = /__SECRET__/i;
let current = '';
let folder = '';

function write(entry: Record<string, unknown>): void {
  cy.then(() => {
    if (!folder || !current) return;
    cy.writeFile(`${folder}/${current}.jsonl`, JSON.stringify({ t: Date.now(), ...entry }) + '\\n', { flag: 'a+', log: false });
  });
}

/** Starts the record of one test case. */
export function startCase(key: string): void {
  __READ__
  cy.then(() => {
    current = key;
    if (folder) cy.writeFile(`${folder}/${key}.jsonl`, '', { log: false });
  });
}

/** Records one action. The element is the name in the page object. */
export function step(element: string, action: string, value: string = ''): void {
  write({ kind: 'step', element, action, value: value && SECRET.test(element) ? '******' : String(value) });
}

/** Records a check before it runs. */
export function check(text: string): void {
  write({ kind: 'check', text });
}

/** Saves the screenshot and the address of the last page. */
export function finishCase(): void {
  cy.then(() => {
    if (!folder || !current) return;
    cy.location('href', { log: false }).then((url) => write({ kind: 'page', url, title: '' }));
    cy.screenshot(`autoqa-${current}`, { capture: 'viewport', overwrite: true, log: false });
  });
}
"""


def steps_path(profile: dict) -> str:
    if profile.get("helper_dir"):  # an existing repository: one folder for everything AutoQA Studio brings
        return f"{profile['helper_dir']}/{'Steps' if profile.get('language') == 'java' else 'steps'}.{ {'java': 'java', 'python': 'py', 'typescript': 'ts'}.get(profile.get('language'), 'js') }"
    return re.sub(r"(?i)network(\.\w+)$", lambda m: ("Steps" if profile.get("language") == "java" else "steps") + m.group(1), network_path(profile))


def _helper_pkg(profile: dict) -> str:
    return profile["helper_dir"].split("/java/", 1)[1].replace("/", ".") if profile.get("helper_dir") else java_pkg(profile) + ".support"


def recorder_file(profile: dict) -> GenFile:
    tool, lang = profile.get("tool"), profile.get("language")
    pw = tool == "playwright"
    if tool == "cypress":
        read = "cy.env(['AUTOQA_STEPS_DIR']).then((values) => {\n    folder = String(values.AUTOQA_STEPS_DIR || '');\n  });" if standard(profile) else "folder = String(Cypress.env('AUTOQA_STEPS_DIR') || '');"
        code = _CY_TS.replace("__SECRET__", SECRET_NAME).replace("__READ__", read)
        if lang != "typescript":
            code = re.sub(r"\((\w+): Record<string, unknown>\): void", r"(\1)", code)
            code = re.sub(r"(\w+): string( = '')?(?=[,)])", r"\1\2", code).replace("): void {", ") {")
    elif lang == "python":
        code = (_PY.replace("__SECRET__", SECRET_NAME).replace("__LISTEN__", _PY_PW_LISTEN if pw else "\n").replace("__ARG__", "page" if pw else "driver")
                .replace("__FINISH__", _PY_PW_FINISH if pw else _PY_SE_FINISH))
    elif lang == "java":
        imports = ("import com.microsoft.playwright.Page;\n" if pw else "import org.openqa.selenium.OutputType;\nimport org.openqa.selenium.TakesScreenshot;\nimport org.openqa.selenium.WebDriver;\n"
                   "import org.openqa.selenium.logging.LogEntry;\nimport org.openqa.selenium.logging.LogType;\n")
        code = (_JAVA.replace("__PKG__.support", _helper_pkg(profile)).replace("__IMPORTS__", imports).replace("__SECRET__", java_str(SECRET_NAME)).replace("__TYPE__", "Page" if pw else "WebDriver")
                .replace("__START_ARG__", ", Page page" if pw else "").replace("__LISTEN__", _JAVA_PW_LISTEN if pw else "").replace("__FINISH__", _JAVA_PW_FINISH if pw else _JAVA_SE_FINISH))
    else:
        code = _ts_recorder(tool) if lang == "typescript" else _js_recorder(tool)
    return GenFile(steps_path(profile), code)


# --------------------------------------------------------------------------- adding the calls

ACTION_WORDS = [(r"fill|type|sendKeys|send_keys", "fill"), (r"selectOption|select_option|selectBy\w+|select_by_\w+|choose|select", "select"),
                (r"setChecked|set_checked|check", "check"), (r"click", "click")]
_PAGE_ACTION = re.compile(
    r"^(?P<i>\s+)(?:await )?(?:"
    r"(?:this\.|self\.)?(?P<a>(?!this\b|self\b)\w+)(?:\(\))?(?:\.clear\(\))?\.(?P<v1>fill|selectOption|select_option|type|select|click)\((?P<x1>value)?.*\);?"  # Playwright and Cypress
    r"|(?:this\.|self\.)?(?P<v2>type|choose|click)\((?:find\()?(?:\w+\.)?(?P<b>\w+)\)?(?:, (?P<x2>value))?\);?"  # Selenium
    r"|(?:new )?(?:[\w.]+\.)?Select\((?:self\.)?find\((?:self\.)?(?P<c>\w+)\)\)\.(?P<v3>select\w+)\((?P<x3>value)\);?"
    r")$")
_LITERAL = re.compile(r"'((?:\\.|[^'\\])*)'|\"((?:\\.|[^\"\\])*)\"")


def _verb(text: str) -> str:
    return next((name for pat, name in ACTION_WORDS if re.fullmatch(pat, text)), text)


class _Lang:
    """How one language writes a call to the recorder."""

    def __init__(self, profile: dict):
        self.java = profile.get("language") == "java"
        self.py = profile.get("language") == "python"
        self.quote = java_str if self.java else py_str if self.py else js_str
        self.end = "" if self.py else ";"

    def call(self, name: str, *args: str) -> str:
        if self.java:
            name = "Steps." + name
        if self.py:
            name = {"startCase": "start_case", "finishCase": "finish_case"}.get(name, name)
        return f"{name}({', '.join(args)}){self.end}"


def _instrument_page(f: GenFile, profile: dict) -> str:
    """Record every action method of a generated page object with the name of the element it uses."""
    lang = _Lang(profile)
    cls = (re.search(r"^(?:export |public |abstract )*class (\w+)", f.code, re.M) or ["", "Page"])[1]
    out, in_open = [], False
    for line in f.code.split("\n"):
        if re.match(r"\s+(async open\(|open\(|public void open\(|def open\()", line):
            in_open = True
        elif in_open and line.strip():
            indent = re.match(r"\s*", line).group(0)
            path = f"{cls}.PATH" if lang.java or lang.py else f"{cls}.path"
            out.append(indent + lang.call("step", lang.quote(cls), lang.quote("open"), "self.PATH" if lang.py else path))
            in_open = False
        m = _PAGE_ACTION.match(line)
        if m:
            element = m.group("a") or m.group("b") or m.group("c")
            args = [lang.quote(f"{cls}.{element}"), lang.quote(_verb(m.group("v1") or m.group("v2") or m.group("v3")))]
            if m.group("x1") or m.group("x2") or m.group("x3"):
                args.append("value")
            out.append(m.group("i") + lang.call("step", *args))
        out.append(line)
    return "\n".join(out)


_SETUP_CLICK = re.compile(r"^(\s+)(?:await )?(?:this\.|self\.)?(?:page\.locator\((css|step\[1\])\)\.first(?:\(\))?\.click|ui\.click\((?:By\.\w+\(|\(\"css selector\", )?(css|step\[1\])|click\(By\.\w+\((css|step\[1\]))")
_LOGIN_ACTION = re.compile(r"^(\s+).*?(LOGIN\.\w+|LOGIN\[\"\w+\"\]|\bUSER\b|\bPASSWORD\b|\bSUBMIT\b|\bOTP_SUBMIT\b|\bOTP\b)\)+\.(fill|type|sendKeys|send_keys|click)\(")


def _instrument_support(f: GenFile, profile: dict) -> str:
    """Record the sign-in and the setup clicks the base page replays."""
    lang, out = _Lang(profile), []
    for line in f.code.split("\n"):
        m = _SETUP_CLICK.match(line)
        if m:
            out.append(m.group(1) + lang.call("step", m.group(2) or m.group(3) or m.group(4), lang.quote("click")))
        elif (m := _LOGIN_ACTION.match(line)):
            name = re.sub(r"\[\"(\w+)\"\]", r".\1", m.group(2))
            verb = _verb(m.group(3))
            args = [lang.quote(name), lang.quote(verb)] + ([lang.quote("test account")] if verb == "fill" else [])
            out.append(m.group(1) + lang.call("step", *args))
        out.append(line)
    return "\n".join(out)


def _unquote(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def _check_text(line: str) -> str:
    """What a generated check looks at, in words."""
    def has(*selectors: str) -> bool:
        return any(q(s) in line for s in selectors for q in (js_str, py_str, java_str))

    literals = [_unquote(a or b) for a, b in _LITERAL.findall(line)]
    if has(REJECT_SELECTOR, REJECT_SELECTOR_VISIBLE):
        return "A validation error is shown"
    if has(ACCEPT_SELECTOR, ACCEPT_SELECTOR_VISIBLE):
        return "No validation error is shown"
    if OPEN_MSG in " ".join(literals):
        return "The sign-in form is shown after the session ends"
    if SQL_ERROR in line:
        return "No database or server error is shown"
    if re.search(r"scriptRan|dialogs|alert_is_present|\.alert\(\)|Script from user input", line):
        return "A script typed by the user does not run"
    if re.search(r"(?i)title", line) and literals:
        return f"The page title contains {_plain_regex(literals[0])}"
    if re.search(r"(?i)hasURL|haveURL|have_url|waitForUrl|wait_for_url|urlContains|url_contains|pathname", line) and literals:
        return f"The address contains {_plain_regex(next((x for x in literals if '/' in x), literals[0]))}"
    if (m := re.search(r"\bp\.(\w+)(?:\(\))?\)?\.?(?:is_?[vV]isible|to_?[bB]e|should)|[iI]s_?[vV]isible\((?:\w+\.)?(\w+)\)|expect\(p\.(\w+)\)|assertThat\(p\.(\w+)\)|p\.(\w+)\.isDisplayed", line)):
        return f"{next(g for g in m.groups() if g)} is shown"
    texts = [x for x in literals if x and x not in ("body", "be.visible", "include", "html", "pathname")]
    if texts:
        return f"The page shows: {_plain_regex(texts[0])}"
    return "Check: " + re.sub(r"\s+", " ", line.strip())[:200]


def _plain_regex(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


_CHECK_LINE = re.compile(r"^(await expect\(|expect\(|assert[ .]|assertTrue\(|assertThat\(|new org\.openqa\.selenium\.support\.ui\.WebDriverWait|WebDriverWait\(|await driver\.wait\(|if \(!dialogs|wait\.until\((lambda|d ->|EC\.url|ExpectedConditions\.url)"
                         r"|cy\..*(\.should\(|expect\()|p\.\w+\(\)\.should\(|(await )?ui\.waitFor(Text|Url)|ui\.wait_for_(text|url)|browser\.waitForUrl|cy\.contains\()")
_ACTION_LINE = re.compile(r"(?:\.|\b(?=openPage))(fill|type|sendKeys|send_keys|click|check|setChecked|set_checked|selectOption|select_option|selectByText|select_by_text|selectByVisibleText|select_by_visible_text|select|goto|goTo|navigate|open|visit|openPage|(?<=driver\.)get)\(")
_KEY_COMMENT = re.compile(r"^(\s+)(//|#) (TC-[\w-]+): ")
_SKIPPED = re.compile(r"test\.fixme\(|it\.skip\(|enabled = false|@Disabled|mark\.skip")
_BROWSER_VAR = re.compile(r"^\s+(Page page =|WebDriver driver =|const driver =)")


def _instrument_test(f: GenFile, profile: dict, reused: dict[str, tuple[str, str]] | None = None) -> str:
    """Start and end a record for every test, and record its checks and the actions it does itself."""
    lang = _Lang(profile)
    tool = profile.get("tool")
    lines = f.code.split("\n")
    out: list[str] = []
    started = depth_css = ""
    pending = ""
    hoisted = 0
    for i, line in enumerate(lines):
        text = line.strip()
        m = _KEY_COMMENT.match(line)
        if m:
            above = "\n".join(lines[max(0, i - 2): i])
            above = above[above.rfind("\n\n") + 2:] if "\n\n" in above else above
            skipped = bool(_SKIPPED.search(above))
            pending, started = ("", "") if skipped else (m.group(3), "")
            out.append(line)
            continue
        comment = text.startswith(("//", "#"))
        if pending and not comment:
            indent = re.match(r"\s*", line).group(0)
            call = indent + lang.call("startCase", lang.quote(pending), *(["page"] if tool == "playwright" else []))
            if _BROWSER_VAR.match(line):
                out += [line, call]
                started, pending = pending, ""
                continue
            out.append(call)
            started, pending = pending, ""
        if started and not comment and text and not text.startswith(("}", ")")):
            indent = re.match(r"\s*", line).group(0)
            previous = (out[-1].strip() if out else "")
            fresh = lang.py or not previous or previous.endswith((";", "{", "}")) or previous.startswith("//")
            inner = tool == "cypress" and len(indent) > 4  # inside a should() callback
            act = _ACTION_LINE.search(line)
            call = None
            own = re.match(r"(?:await )?(?:(?:Network\.)?settle\((?:page, )?(?:\(\) [-=]> )?)?p\.(\w+)(?:\((.*)\))?\)?;?$", text)
            clear = re.match(r"p\.(\w+)\(\)\.clear\(\);$", text)
            if clear:  # Cypress cannot type an empty value, so the test clears the field itself
                cls = re.search(r"const p = new (\w+)\(", f.code)
                call = lang.call("step", lang.quote(f"{cls.group(1) if cls else 'page'}.{clear.group(1)}"), lang.quote("clear"))
            elif own and reused and own.group(1) in reused:
                element, verb = reused[own.group(1)]
                value = (own.group(2) or "").removesuffix(")") if "settle(" in text else own.group(2) or ""
                if verb in ("fill", "select") and "(" in re.sub(_LITERAL, "", value):
                    # A value that is new on every call is made once, so the record shows the value that was typed.
                    hoisted += 1
                    name = f"value_{hoisted}" if lang.py else f"value{hoisted}"
                    out.append(indent + (f"{name} = {value}" if lang.py else f"String {name} = {value};" if lang.java else f"const {name} = {value};"))
                    line, value = line.replace(value, name, 1), name
                call = lang.call("step", lang.quote(element), lang.quote(verb), *([value] if verb in ("fill", "select") and value else []))
            elif _CHECK_LINE.match(text) and not inner:
                whole = line
                if text.endswith(("{", "(")):  # the check goes on over the next lines
                    for more in lines[i + 1:]:
                        whole += " " + more.strip()
                        if more.startswith(indent + "}") or more.startswith(indent + ")"):
                            break
                call = lang.call("check", lang.quote(_check_text(whole)))
            elif act and not text.startswith(("p.", "await p.", "settle(", "await settle(", "if (await loginIfNeeded", "if (Login", "page.on", "final ", "const el")) and not inner and "localStorage" not in text:
                literals = [_unquote(a or b) for a, b in _LITERAL.findall(line)]
                verb = act.group(1)
                if verb in ("goto", "goTo", "navigate", "open", "visit", "openPage", "get"):
                    target = next((x for x in literals if x.startswith("/")), "")
                    call = lang.call("step", lang.quote("page"), lang.quote("open"), lang.quote(target)) if target else None
                else:
                    css = literals[0] if literals and (len(literals) > 1 or _verb(verb) in ("click", "check") or re.search(r"env|setting", line)) else depth_css
                    css = css if not literals or css != literals[0] or re.search(r"locator\(|css|CSS|get\(|el\(", line) else depth_css
                    env = re.search(r"(?:env\.?\(?|environ\.get\(|setting\()['\"]?(\w+)", line)
                    value = f"(from {env.group(1)})" if env and _verb(verb) == "fill" else (literals[-1] if literals and literals[-1] != css else "")
                    call = lang.call("step", lang.quote(css or "element"), lang.quote(_verb(verb)), *([lang.quote(value)] if value else []))
            elif lang.py and re.match(r"\w+ = wait\.until\(", text):
                found = _LITERAL.findall(line)
                depth_css = _unquote(found[0][0] or found[0][1]) if found else ""
            if call and fresh:
                out.append(indent + call)
        out.append(line)
    code = "\n".join(out)
    if "startCase(" not in code and "start_case(" not in code:
        return f.code  # every test in this file is skipped
    return _add_finish(code, profile)


def _add_finish(code: str, profile: dict) -> str:
    tool, lang = profile.get("tool"), profile.get("language")
    if lang == "python":
        name = "page" if tool == "playwright" else "driver"
        fixture = (f'@pytest.fixture(autouse=True)\ndef _last_page({name}):\n    """Saves a screenshot of the last page of every test for the run report."""\n'
                   f"    yield\n    finish_case({name})\n\n\n")
        if not re.search(r"^import pytest$", code, re.M):
            code = re.sub(r"^(?=from )", "import pytest\n", code, count=1, flags=re.M)
        return re.sub(r"^(?=(?:@pytest\.mark\.skip\(.*\)\n)?def test_)", lambda _: fixture, code, count=1, flags=re.M)
    if lang == "java":
        expr = profile.get("browser_expr") or (("page()" if tool == "playwright" else "driver()") if standard(profile) else ("page" if tool == "playwright" else "driver"))
        ann = "@AfterEach" if profile.get("runner") == "junit5" else "@AfterMethod(alwaysRun = true)"
        hook = f"\n    /** Saves a screenshot of the last page of every test for the run report. */\n    {ann}\n    public void recordLastPage() {{\n        Steps.finishCase(() -> {expr});\n    }}\n}}\n"
        return code.rstrip().removesuffix("}") + hook
    if tool == "playwright":
        hook = "  // Saves a screenshot of the last page of every test for the run report.\n  test.afterEach(async ({ page }) => finishCase(page));\n\n"
        return re.sub(r"^(test\.describe\(.*\n)", lambda m: m.group(1) + hook, code, count=1, flags=re.M)
    if tool == "cypress":
        return re.sub(r"^(describe\(.*\n)", lambda m: m.group(1) + "  afterEach(() => finishCase());\n\n", code, count=1, flags=re.M)
    driver = "browser.driver" if standard(profile) else "driver"
    hook = f"  // Saves a screenshot of the last page before the browser closes.\n  afterEach(() => finishCase({driver}));\n"
    return re.sub(r"^(describe\(.*\n(?:  this\.timeout.*\n)?)", lambda m: m.group(1) + hook, code, count=1, flags=re.M)


def _with_import(f: GenFile, code: str, profile: dict) -> GenFile:
    """Import the recorder functions this file calls."""
    if code == f.code:
        return f
    lang, folder = profile.get("language"), f.path.rsplit("/", 1)[0] if "/" in f.path else ""
    if lang == "java":
        pkg = _helper_pkg(profile)
        line = f"import {pkg}.Steps;"
        if not re.search(rf"^package {re.escape(pkg)};", code, re.M):
            code = re.sub(r"^(package [\w.]+;\n)", lambda m: f"{m.group(1)}\n{line}", code, count=1, flags=re.M)
        if "@AfterMethod" in code and "annotations.AfterMethod" not in code:
            code = code.replace("import org.testng.annotations.Test;", "import org.testng.annotations.AfterMethod;\nimport org.testng.annotations.Test;", 1)
        return replace(f, code=code)
    names = [n for n in (("start_case", "step", "check", "finish_case") if lang == "python" else ("startCase", "step", "check", "finishCase")) if re.search(rf"(?<![\w.]){n}\(", code)]
    if lang == "python":
        module = profile.get("steps_module") or steps_path(profile).removesuffix(".py").replace("/", ".")
        line = f"from {module} import {', '.join(names)}"
        imports = list(re.finditer(r"^(?:from|import) .*\n", code, re.M))
        at = imports[-1].end() if imports else 0
        if imports and imports[-1].group(0).rstrip().endswith("("):
            at = code.index(")", at) + 2
        return replace(f, code=code[:at] + line + "\n" + code[at:])
    module = _rel_import(folder, steps_path(profile).rsplit(".", 1)[0])
    es = bool(re.search(r"^import .* from ", code, re.M)) or (profile.get("tool") == "cypress") or not re.search(r"\brequire\(|module\.exports", code)
    line = f"import {{ {', '.join(names)} }} from '{module}';\n" if es else f"const {{ {', '.join(names)} }} = require('{module}');\n"
    return replace(f, code=line + code)


def record_steps(files: list[GenFile], profile: dict, reused: dict[str, dict[str, tuple[str, str]]] | None = None) -> list[GenFile]:
    """Add step recording to generated pages and tests, plus the recorder itself.

    ``reused`` holds, per test file, the methods of the person's own page objects that the test calls.
    Those methods have no recording calls, so the test records the step itself.
    """
    if profile.get("tool") not in ("playwright", "selenium", "cypress") or not any(f.kind == "web" for f in files):
        return files
    out = []
    for f in files:
        name = f.path.rsplit("/", 1)[-1].lower()
        if f.kind == "page":
            f = _with_import(f, _instrument_page(f, profile), profile)
        elif f.kind == "web":
            f = _with_import(f, _instrument_test(f, profile, (reused or {}).get(f.path)), profile)
        elif re.fullmatch(r"(auth|login|login-helper|app-base-page|app_base_page|appbasepage|basepage)\.(ts|js|py|java)", name) and profile.get("tool") != "cypress" and "/pages/login" not in f.path.lower():
            f = _with_import(f, _instrument_support(f, profile), profile)
        out.append(f)
    path = steps_path(profile)
    return [f for f in out if f.path != path] + [recorder_file(profile)]
