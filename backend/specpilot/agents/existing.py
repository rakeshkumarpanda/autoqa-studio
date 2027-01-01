"""Fits generated tests into an automation repository that already exists.

- Page objects that are already there are reused. What a test needs and the class does not have is added
  to that class in one marked block with a comment, and listed for review.
- New page objects and tests go into the repository's own folders and follow its names.
- Helpers of AutoQA Studio (sign-in, waiting, step recording) go into one folder of their own.
- The repository's base test, driver and fixtures are used when they can be recognised.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from ..framework_builder.network_support import network_files
from ..generators.codegen import GenFile, _fields, _fillable, _rel_import, _setup_steps, java_pkg, page_class, page_dir
from ..generators.naming import java_str, js_str, pascal, py_str, snake
from ..generators.scaffold import scaffold
from ..ingestion.code_index import walk

START = "Added by AutoQA Studio"
END = "End of AutoQA Studio additions"
_BLOCK = re.compile(rf"\n?[ \t]*(?://|#) {START}.*?(?://|#) {END}[^\n]*\n", re.S)


def strip_block(code: str) -> str:
    """The file as it was before AutoQA Studio added to it."""
    return _BLOCK.sub("", code)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


# --------------------------------------------------------------------------- reading page classes


def _key(strategy: str, value: str, name: str = "") -> str:
    """One way to write a locator, whichever API it comes from."""
    value = value.strip()
    if strategy == "css":
        m = re.fullmatch(r"(?:\w+)?#([\w-]+)", value)
        if m:
            return f"id:{m.group(1)}"
        m = re.fullmatch(r"(?:\w+)?\[(name|id|data-testid)=[\"']?([^\"'\]]+)[\"']?\]", value)
        if m:
            return f"{ {'name': 'name', 'id': 'id', 'data-testid': 'testid'}[m.group(1)] }:{m.group(2)}"
        m = re.match(r"xpath=(.+)", value)
        if m or value.startswith("//"):
            return "xpath:" + (m.group(1) if m else value)
    if strategy == "xpath":
        m = re.fullmatch(r"//[\w*]+\[@(id|name|data-testid)=[\"']([^\"']+)[\"']\]", value)
        if m:
            return f"{ {'name': 'name', 'id': 'id', 'data-testid': 'testid'}[m.group(1)] }:{m.group(2)}"
    return f"{strategy}:{value}{'|' + name if name else ''}"


def element_key(el: dict) -> str:
    loc = el.get("locator") or {}
    strategy, value = loc.get("strategy", "css"), str(loc.get("value", ""))
    if strategy == "role":
        return _key("role", str(loc.get("role", "button")).lower(), str(loc.get("name", value)))
    return _key("css" if strategy == "testattr" else strategy, value)


_STR = r"(?:'((?:\\.|[^'\\])*)'|\"((?:\\.|[^\"\\])*)\"|`([^`$]*)`)"


def expr_key(expr: str) -> str:
    """The locator an expression in the code looks for. Empty when it is not a plain one."""
    def first(text: str) -> str:
        m = re.search(_STR, text)
        return re.sub(r"\\(.)", r"\1", next((g for g in m.groups() if g is not None), "")) if m else ""

    m = re.search(r"\bget_?[bB]y_?(TestId|test_id|Role|role|Label|label)\((.*)", expr)
    if m:
        kind, rest = m.group(1).lower().replace("_", ""), m.group(2)
        if kind == "testid":
            return _key("testid", first(rest))
        if kind == "label":
            return _key("label", first(rest))
        role = re.match(r"\s*AriaRole\.(\w+)", rest)
        name = re.search(rf"(?:name\s*[:=]|setName\()\s*{_STR}", rest)
        return _key("role", (role.group(1) if role else first(rest)).lower(), next((g for g in name.groups() if g), "") if name else "")
    m = re.search(r"By\.(\w+)[(,]\s*(.*)", expr)
    if m:
        how = m.group(1).lower().replace("_", "")
        return _key({"cssselector": "css", "css": "css", "id": "id", "name": "name", "xpath": "xpath"}.get(how, how), first(m.group(2)))
    m = re.search(r"(?:\blocator|\bcy\.get|\bcy\.xpath)\((.*)", expr)
    if m:
        return _key("xpath" if "cy.xpath" in expr else "css", first(m.group(1)))
    return ""


@dataclass
class Method:
    name: str
    args: int
    body: str
    public: bool = True


@dataclass
class PageClass:
    name: str
    path: str
    code: str
    parent: str = ""
    members: dict[str, str] = field(default_factory=dict)  # name -> locator key
    kinds: dict[str, str] = field(default_factory=dict)  # name -> how it is written: field | method | getter | text
    hidden: set[str] = field(default_factory=set)  # members tests cannot reach
    methods: dict[str, Method] = field(default_factory=dict)
    ctor: int | None = None  # number of values the constructor needs. None when the class has none of its own
    handle: str = ""  # the field that holds the page or the driver
    end: int = 0  # where new members go
    export: str = "named"


def _close(code: str, at: int) -> int:
    """Index of the bracket that closes the one at ``at``."""
    pairs, depth, i = {"{": "}", "(": ")"}, 0, at
    op, cl = code[at], pairs[code[at]]
    quote = ""
    while i < len(code):
        c = code[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif code.startswith("//", i) and (i == 0 or code[i - 1] != ":"):
            i = code.find("\n", i)
            if i < 0:
                return len(code) - 1
        elif code.startswith("/*", i):
            i = code.find("*/", i) + 1
            if i <= 0:
                return len(code) - 1
        elif c in "'\"`":
            quote = c
        elif c == op:
            depth += 1
        elif c == cl:
            depth -= 1
            if not depth:
                return i
        i += 1
    return len(code) - 1


def _count_args(text: str, python: bool) -> int:
    text = re.sub(r"<[^<>]*>|\[[^\]]*\]|\{[^}]*\}", "", text)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if python:
        parts = [p for p in parts[1:] if not p.startswith("*")]
    return len([p for p in parts if "=" not in p and "?" not in p.split(":")[0]])


def read_class(code: str, path: str, lang: str, tool: str) -> PageClass | None:
    """The locators and the methods of the page class in a file."""
    python, java = lang == "python", lang == "java"
    m = re.search(r"^(?P<lead>(?:export |default |public |abstract |final )*)class (?P<name>\w+)\s*(?:extends\s+(?P<p1>[\w.]+)|\(\s*(?P<p2>[\w.]*)[^)]*\))?[^{:\n]*", code, re.M)
    if not m:
        return None
    pc = PageClass(m.group("name"), path, code, (m.group("p1") or m.group("p2") or "").split(".")[-1])
    if python:
        rest = code[m.end():]
        stop = re.search(r"\n(?=[^\s#)\]}])", rest)
        pc.end = m.end() + (stop.start() + 1 if stop else len(rest))
        body = code[m.end():pc.end]
        for d in re.finditer(r"(?:(?P<deco>@\w[\w.]*)\s*\n\s+)?def (?P<name>\w+)\((?P<args>[^)]*)\)[^:\n]*:(?P<body>.*?)(?=\n[ \t]+(?:@|def |async def )|\Z)", body, re.S):
            n = d.group("name")
            if n == "__init__":
                pc.ctor = _count_args(d.group("args"), True)
                h = re.search(r"self\.(\w+)(?:\s*:\s*\w+)?\s*=\s*(?:page|driver|browser)\b\s*$", d.group("body"), re.M)
                pc.handle = h.group(1) if h else ""
            elif (d.group("deco") or "") == "@property":
                key = expr_key(d.group("body"))
                if key:
                    pc.members[n], pc.kinds[n] = key, "field"
            elif d.group("deco") not in ("@staticmethod", "@classmethod"):
                pc.methods[n] = Method(n, _count_args(d.group("args"), True), d.group("body"), not n.startswith("_"))
        for x in re.finditer(r"^\s+(?:self\.)?(\w+)(?:\s*:\s*\w+)?\s*=\s*(.+)$", body, re.M):
            key = expr_key(x.group(2))
            if key:
                pc.members[x.group(1)], pc.kinds[x.group(1)] = key, "field"
                if x.group(1).startswith("_"):
                    pc.hidden.add(x.group(1))
        return pc
    start = code.index("{", m.end() - 1) if "{" in code[m.end() - 1:] else -1
    if start < 0:
        return None
    pc.end = _close(code, start)
    body = code[start + 1 : pc.end]
    lead = m.group("lead")
    exports = code[pc.end:]
    pc.export = ("default" if "default" in lead or re.search(rf"export default {pc.name}\b", exports) or re.search(rf"module\.exports\s*=\s*{pc.name}\b", exports)
                 else "named" if java or "export" in lead or re.search(rf"(?:export|module\.exports\s*=)\s*\{{[^}}]*\b{pc.name}\b|exports\.{pc.name}\b", exports) else "instance")
    sig = (r"(?P<mod>(?:public|private|protected|static|final|abstract|synchronized)\s+)+(?:<[^>]+>\s*)?(?P<type>[\w<>\[\], .]+\s+)?(?P<name>\w+)\s*\((?P<args>[^)]*)\)[^{;]*\{" if java
           else r"^[ \t]*(?P<mod>(?:public |private |protected |static |async |readonly |get |set )*)(?P<name>#?\w+)\s*(?:=\s*(?:async\s*)?)?\((?P<args>[^)]*)\)\s*(?::[^{=\n]+)?(?:=>\s*)?\{")
    for d in re.finditer(sig, body, re.M):
        n = d.group("name")
        if n in ("if", "for", "while", "switch", "catch", "function", "return", "super"):
            continue
        close = _close(body, d.end() - 1)
        inner = body[d.end():close]
        mods = body[d.start():d.start("name")]
        if n == ("constructor" if not java else pc.name):
            pc.ctor = _count_args(d.group("args"), False)
            h = (re.search(r"(?:readonly|private|protected|public)\s+(?:readonly\s+)?(\w+)\s*:\s*(?:Page|WebDriver|ThenableWebDriver)\b", d.group("args"))
                 or re.search(r"this\.(\w+)\s*=\s*(?:page|driver|browser|webDriver)\s*;?\s*$", inner, re.M))
            pc.handle = h.group(1) if h else ""
            continue
        if "static" in mods:
            continue
        if re.search(r"\bget ", mods) and not java or tool == "cypress" and not d.group("args").strip():
            only = re.fullmatch(r"\s*return\s+([^;]+);?\s*", inner)
            key = expr_key(only.group(1)) if only else ""
            if key and not re.search(r"\.(click|type|select|check|should)\(", only.group(1)):
                pc.members[n], pc.kinds[n] = key, "getter" if "get " in mods else "method"
                continue
        pc.methods[n] = Method(n, _count_args(d.group("args"), False), inner, "private" not in mods and "protected" not in mods and not n.startswith("#") and (not java or "public" in mods))
    for x in re.finditer(r"@FindBy\(\s*(\w+)\s*=\s*\"((?:\\.|[^\"\\])*)\"\s*\)\s*(?P<mod>(?:public|private|protected)?)\s*WebElement\s+(?P<name>\w+)", body):
        n = x.group("name")
        pc.members[n], pc.kinds[n] = _key(x.group(1), x.group(2).replace("\\", "")), "element"
        if x.group("mod") != "public":
            pc.hidden.add(n)
    for x in re.finditer(r"^[ \t]*(?P<mod>(?:public |private |protected |static |readonly |final )*)(?:By |Locator |this\.)?(?P<name>#?\w+)[!?]?\s*(?::\s*[\w|<> ]+)?\s*[=:]\s*(?P<val>[^;\n]+)[;,]?\s*$", body, re.M):
        n, key = x.group("name"), expr_key(x.group("val"))
        if not key and tool == "cypress" and (t := re.fullmatch(_STR, x.group("val").strip())):
            text = next((g for g in t.groups() if g), "")
            key = _key("css", text) if re.match(r"[#.\[]", text) else ""
            if key:
                pc.kinds[n] = "text"
        if key and n not in pc.members:
            pc.members[n] = key
            pc.kinds.setdefault(n, "method" if "=>" in x.group("val") else "field")
            hidden = "private" in x.group("mod") or "protected" in x.group("mod") or n.startswith("#") or java and "public" not in x.group("mod") or bool(re.search(rf"\b(private|protected)\b[^;\n]*\b{re.escape(n)}\b\s*[;:]", body))
            if java and hidden and "public" in "".join(re.findall(rf"([\w ]+)\bLocator\s+{re.escape(n)}\b", body)):
                hidden = False
            if hidden:
                pc.hidden.add(n)
    return pc


_FILL = re.compile(r"(\.(fill|type|sendKeys|send_keys|setValue|pressSequentially)|\b(type|enterText|setText|clearAndType|enter_text|input_text))\(")
_SELECT = re.compile(r"\.(selectOption|select_option|select|selectBy\w+|select_by_\w+)\(")
_CLICK = re.compile(r"(\.click|\bclick\w*|\.tap)\(")


def _verb(m: Method) -> str:
    """What a small method does to its one element. Empty when it does more than one thing."""
    acts = {"fill": len(_FILL.findall(m.body)), "select": len(_SELECT.findall(m.body)), "click": len(_CLICK.findall(m.body))}
    acts["click"] -= 1 if acts["fill"] and acts["click"] else 0  # a click into the field before typing
    done = [k for k, n in acts.items() if n]
    if len(done) == 1 and acts[done[0]] == 1:
        return done[0]
    if not done:
        for verb, pat in (("fill", r"^(enter|fill|type|set|input)"), ("select", r"^(select|choose|pick)"), ("click", r"^(click|press|tap)")):
            if re.match(pat, m.name, re.I):
                return verb
    return ""


def find_method(pc: PageClass, member: str, verb: str) -> str:
    """The method of the class that does this to this element, and nothing else."""
    for m in pc.methods.values():
        used = {x for x in pc.members if re.search(rf"(?<![\w]){re.escape(x)}(?![\w])", m.body)}
        if m.public and m.args == (0 if verb == "click" else 1) and used == {member} and _verb(m) == verb:
            return m.name
    return ""


# --------------------------------------------------------------------------- the repository


@dataclass
class Change:
    path: str
    original: str
    code: str
    cases: list[str]
    note: str


class Repo:
    def __init__(self, root: Path, profile: dict, own: dict[str, str] | None = None, follow: dict | None = None):
        """``own`` maps the files AutoQA Studio wrote before to their text at that time."""
        self.root, self.own = root, own or {}
        self.follow = follow or {}
        self.lang, self.tool = profile.get("language"), profile.get("tool")
        suffix = {"typescript": (".ts", ".tsx"), "javascript": (".js", ".jsx", ".mjs", ".cjs"), "python": (".py",), "java": (".java",)}.get(self.lang, ())
        self.code: dict[str, str] = {}
        for p, rel in walk(root):
            rel = rel.replace("\\", "/")
            if rel.endswith(suffix) and not (rel in self.own and not self._reviewed(rel)) and "autoqa" not in rel.lower().split("/")[:-1] and "/autoqa" not in rel.lower():
                text = _read(p)
                # A block nobody edited is written again. One that a person edited is part of their code now.
                self.code[rel] = strip_block(text) if self.own.get(rel) == text else text
        self.profile = {**profile, "scaffold": True, "base_classes": [], "page_factory": False}
        self.pages = [pc for rel in self.code if self._page_like(rel) and (pc := read_class(self.code[rel], rel, self.lang, self.tool))]
        folders = dict(profile.get("folders") or {})
        self.profile["folders"] = folders
        classes = {m for t in self.code.values() for m in re.findall(r"\bclass (\w+)", t)}
        self.profile["taken_classes"] = sorted(classes)
        self.helpers = self._helper_dir()
        self.changes: list[Change] = []
        self.reused: list[dict] = []
        self.notes: list[str] = []

    def _reviewed(self, rel: str) -> bool:
        return START in self.own.get(rel, "")

    def _page_like(self, rel: str) -> bool:
        return bool(re.search(r"(?i)page|screen|component|/po/|pageobject", rel)) and not re.search(r"(?i)(^|/)(base|abstract)[._-]?page|\.(spec|test|cy)\.|(^|/)test_|Test\.java$", rel)

    def _helper_dir(self) -> str:
        if self.lang == "java":
            main = "src/main/java/" in page_dir(self.profile)
            return f"src/{'main' if main else 'test'}/java/{java_pkg(self.profile).replace('.', '/')}/autoqa"
        if self.tool == "cypress":
            return "cypress/support/autoqa"
        if self.lang == "python":
            return posixpath.join(self.python_root(), "autoqa_support")
        return "src/autoqa" if (self.root / "src").is_dir() else "autoqa"

    def python_root(self) -> str:
        """The folder Python imports start from, read from how the code imports its own page objects."""
        text = "\n".join(self.code.values())
        for rel in self.code:
            parts = rel.removesuffix(".py").split("/")
            if len(parts) < 2 or parts[-1] in ("__init__", "conftest"):
                continue
            for i in range(len(parts) - 1):
                if re.search(rf"^\s*(?:from|import) {re.escape('.'.join(parts[i:]))}\b", text, re.M):
                    return "/".join(parts[:i])
        return ""

    # ------------------------------------------------------------------ reuse of page objects

    def match(self, name: str, elements: list[dict]) -> PageClass | None:
        """The page class that stands for this screen: most of its locators, or the same name."""
        keys = {element_key(e) for e in elements}
        want = page_class(name, {**self.profile, "taken_classes": []}).lower()
        best, score = None, 0
        for pc in self.pages:
            n = len(keys & set(pc.members.values()))
            if n > score:
                best, score = pc, n
        if best and (score >= 2 or score * 2 >= max(1, len(keys)) or best.name.lower() == want and score):
            return best if self._usable(best) else None
        same = next((pc for pc in self.pages if pc.name.lower() == want), None)
        return same if same and self._usable(same) else None

    def _usable(self, pc: PageClass) -> bool:
        """Generated tests can create it, and new methods can reach the page or the driver."""
        if self.tool == "cypress":
            return not pc.ctor and pc.export != "instance"
        if pc.export == "instance":
            return False
        seen, cur = set(), pc
        while cur and cur.name not in seen:
            seen.add(cur.name)
            if cur is pc and cur.ctor is not None and cur.ctor != 1 and not (self.lang == "python" and self.tool == "selenium" and cur.ctor == 2):
                return False
            if cur.handle:
                if cur is not pc and self.lang == "java" and re.search(rf"private\s+(?:final\s+)?\w+\s+{cur.handle}\b", cur.code):
                    return False
                if cur is not pc and re.search(rf"private (?:readonly )?{cur.handle}\b", cur.code):
                    return False
                pc.handle = cur.handle
                return True
            parent = cur.parent
            cur = next((c for rel, text in self.code.items() if parent and re.search(rf"\bclass {re.escape(parent)}\b", text) and (c := read_class(text, rel, self.lang, self.tool)) and c.name == parent), None)
        return False

    def _names(self, f: dict) -> tuple[str, str, str]:
        """(element name, action method, verb) the code generator uses for a field."""
        py, sel = self.lang == "python", self.tool == "selenium"
        element = (f["snake"].upper() if sel else f["snake"]) if py else f["ident"]
        if _fillable(f):
            pick = f.get("kind") == "select"
            word = ("fill" if sel and self.lang in ("typescript", "javascript") else "select") if pick else "fill"
            return element, f"{word}_{f['snake']}" if py else word + pascal(f["ident"]), "select" if pick else "fill"
        if f.get("kind") in ("button", "link") or f.get("data_type") in ("checkbox", "radio"):
            return element, f"click_{f['snake']}" if py else "click" + pascal(f["ident"]), "click"
        return element, "", ""

    def use_page(self, pc: PageClass, gen: GenFile, url: str, elements: list[dict], setup, tests: list[GenFile]) -> dict[str, dict]:
        """Point the tests of a screen to the existing class, and add what is missing. Returns the steps to record per test file."""
        cls = re.search(r"class (\w+)", gen.code).group(1)
        fields = _fields(elements)
        code = "\n".join(t.code for t in tests)
        calls = set(re.findall(r"\bp\.(\w+)", code)) | set(re.findall(rf"\b{cls}\.(\w+)", code))
        rename: dict[str, str] = {}
        record: dict[str, tuple[str, str]] = {}
        add_members: list[dict] = []
        add_methods: list[tuple[dict, str, str, str]] = []
        for f in fields:
            element, action, verb = self._names(f)
            key = element_key(f)
            have = next((n for n, k in pc.members.items() if k == key), "")
            if action and action in calls:
                found = find_method(pc, have, verb) if have else ""
                if found:
                    rename[action] = found
                    record[found] = (f"{pc.name}.{have}", verb)
                elif action in pc.methods:
                    action_new = action + ("_new" if self.lang == "python" else "New")
                    rename[action] = action_new
                    add_methods.append((f, action_new, verb, have))
                    record[action_new] = (f"{pc.name}.{have or element}", verb)
                else:
                    add_methods.append((f, action, verb, have))
                    record[action] = (f"{pc.name}.{have or element}", verb)
            if element in calls:
                if have and have not in pc.hidden and pc.kinds.get(have) == ("method" if self.tool == "cypress" else "field"):
                    rename[element] = have
                elif f not in add_members:
                    add_members.append(f)
        for f, _, _, have in add_methods:
            if not have and f not in add_members:
                add_members.append(f)
        out: dict[str, dict] = {}
        path = re.sub(r"^https?://[^/]+", "", url) or "/"
        for t in tests:
            t.code = self._point(t.code, cls, pc, rename, path, _setup_steps(setup))
            out[t.path] = record
        cases = sorted({k for t in tests for k in (t.cases or re.findall(r"(?:#|//) (TC-[\w-]+): ", t.code))})
        if add_members or add_methods:
            new = self._with_block(pc, add_members, add_methods, cases)
            names = [self._names(f)[0] for f in add_members] + [n for _, n, _, _ in add_methods]
            self.changes.append(Change(pc.path, pc.code, new, cases, f"Added {', '.join(names)}"))
        self.reused.append({"page": pc.name, "path": pc.path, "methods": sorted(set(rename.values()) & set(pc.methods)), "added": [n for _, n, _, _ in add_methods]})
        return out

    def _point(self, code: str, cls: str, pc: PageClass, rename: dict[str, str], path: str, setup: list) -> str:
        """Change a generated test so it uses the existing class, and opens the screen through the helper."""
        ind = lambda m: m.group(1)  # noqa: E731
        if self.lang == "java":
            arr = "new String[][] {" + ", ".join("{" + java_str(a) + ", " + java_str(b) + "}" for a, b in setup) + "}"
            code = re.sub(r"^(\s+)p\.open\(\);", lambda m: f"{ind(m)}AppBasePage app = new AppBasePage({'page' if self.tool == 'playwright' else 'driver'});\n{ind(m)}app.goTo({java_str(path)}{', ' + arr if setup else ''});", code, flags=re.M)
        elif self.lang == "python":
            arr = "[" + ", ".join(f"({py_str(a)}, {py_str(b)})" for a, b in setup) + "]"
            arg = "page" if self.tool == "playwright" else "driver, base_url"
            code = re.sub(r"^(\s+)p\.open\(\)", lambda m: f"{ind(m)}app = AppBasePage({arg})\n{ind(m)}app.goto({py_str(path)}{', ' + arr if setup else ''})", code, flags=re.M)
            if self.tool == "selenium" and pc.ctor == 1:
                code = code.replace(f"{cls}(driver, base_url)", f"{cls}(driver)")
        elif self.tool == "cypress":
            steps = "[" + ", ".join(f"[{js_str(a)}, {js_str(b)}]" for a, b in setup) + "]"
            code = code.replace(f"const p = new {cls}().open();", f"const p = new {cls}();\n    openPage({js_str(path)}{', ' + steps if setup else ''});")
        else:
            steps = "[" + ", ".join(f"[{js_str(a)}, {js_str(b)}]" for a, b in setup) + "]"
            handle = "page" if self.tool == "playwright" else "driver"
            code = re.sub(r"^(\s+)await p\.open\(\);", lambda m: f"{ind(m)}const app = new AppBasePage({handle});\n{ind(m)}await app.goto({js_str(path)}{', ' + steps if setup else ''});", code, flags=re.M)
        code = re.sub(r"\bp\.(isVisible|is_visible|find|wait)\b", r"app.\1", code)
        code = re.sub(r"\bp\.(\w+)", lambda m: f"p.{rename.get(m.group(1), m.group(1))}", code)
        code = re.sub(rf"\b{cls}\.(\w+)", lambda m: f"{cls}.{rename.get(m.group(1), m.group(1))}", code)
        return re.sub(rf"\b{cls}\b", pc.name, code) if cls != pc.name else code

    def _with_block(self, pc: PageClass, members: list[dict], methods: list[tuple], cases: list[str]) -> str:
        """The class with the missing locators and methods, in one block with a comment that says what it is."""
        from ..generators.codegen import locator_expr

        py, java, cy, pw = self.lang == "python", self.lang == "java", self.tool == "cypress", self.tool == "playwright"
        ts = self.lang == "typescript"
        mark = "#" if py else "//"
        base = "    " if py or java else "  "
        h = pc.handle
        out = [f"{mark} {START} on {date.today():%d %b %Y} for {', '.join(cases[:12])}{' and more' if len(cases) > 12 else ''}. Please review.",
               f"{mark} The new tests need these, and this class did not have them. Nothing else in this file was changed."]
        for f in members:
            name = self._names(f)[0]
            label = re.sub(r"\s+", " ", str(f.get("label") or f.get("name") or name))[:80]
            expr = locator_expr(f, self.profile)
            if pw:
                own = re.sub(r"(?<![\w.])page\.", f"{'self' if py else 'this'}.{h}.", expr)
                if py:
                    out += ["@property", f"def {name}(self):", f'    """{label}"""', f"    return {own}", ""]
                elif java:
                    out += [f"/** {label} */", f"public com.microsoft.playwright.Locator {name}() {{", f"    return {own.replace('AriaRole.', 'com.microsoft.playwright.options.AriaRole.').replace('Page.GetByRoleOptions', 'com.microsoft.playwright.Page.GetByRoleOptions')};", "}", ""]
                else:
                    out += [f"/** {label} */", f"get {name}() {{", f"  return {own};", "}", ""]
            elif cy:
                out += [f"/** {label} */", f"{name}() {{", f"  return {expr};", "}", ""]
            elif java:
                out += [f"/** {label} */", f"public static final org.openqa.selenium.By {name} = org.openqa.selenium.{expr};"]
            elif py:
                for by, text in (("By.ID", '"id"'), ("By.NAME", '"name"'), ("By.XPATH", '"xpath"'), ("By.CSS_SELECTOR", '"css selector"')):
                    expr = expr.replace(f"({by},", f"({text},")
                out += [f"# {label}", f"{name} = {expr}"]
            else:
                out += [f"/** {label} */", f"static readonly {name} = {expr};" if ts else f"static {name} = {expr};"]
        for f, name, verb, have in methods:
            element = have or self._names(f)[0]
            kind = pc.kinds.get(have, "") if have else "method" if cy or pw and java else "field"
            arg = "" if verb == "click" else "value"
            if py:
                out += ["", f"def {name}(self{', value' if arg else ''}):"]
                if pw:
                    out.append(f"    self.{element}.{ {'fill': 'fill(value)', 'select': 'select_option(value)', 'click': 'click()'}[verb] }")
                else:
                    out += [f"    from {self.module('app_base_page')} import AppBasePage", "",
                            f"    AppBasePage(self.{h}).{ {'fill': 'type', 'select': 'choose', 'click': 'click'}[verb] }(self.{element}{', value' if arg else ''})"]
            elif java:
                out += ["", f"public void {name}({'String value' if arg else ''}) {{"]
                if pw:
                    out.append(f"    {element}{'()' if kind == 'method' else ''}.{ {'fill': 'fill(value)', 'select': 'selectOption(value)', 'click': 'click()'}[verb] };")
                else:
                    out.append(f"    new {self.java_package()}.AppBasePage({h}).{ {'fill': 'type', 'select': 'choose', 'click': 'click'}[verb] }({element}{', value' if arg else ''});")
                out.append("}")
            elif cy:
                target = f"cy.get(this.{element})" if kind == "text" else f"this.{element}" + ("" if kind == "getter" else "()")
                out += ["", f"{name}({('value: string' if ts else 'value') if arg else ''}) {{", f"  {target}.{ {'fill': 'clear().type(value, { log: false })', 'select': 'select(value)', 'click': 'click()'}[verb] };", "  return this;", "}"]
            else:
                out += ["", f"async {name}({('value: string' if ts else 'value') if arg else ''}) {{"]
                if pw:
                    out.append(f"  await this.{element}{'()' if kind == 'method' else ''}.{ {'fill': 'fill(value)', 'select': 'selectOption(value)', 'click': 'click()'}[verb] };")
                else:
                    where = f"{pc.name}.{element}" if not have or re.search(rf"static (?:readonly )?{re.escape(element)}\b", pc.code) else f"this.{element}"
                    out.append(f"  await appBasePage(this.{h}).{ {'fill': 'type', 'select': 'choose', 'click': 'click'}[verb] }({where}{', value' if arg else ''});")
                out.append("}")
        out = [x for i, x in enumerate(out) if x or (i and out[i - 1])] + [f"{mark} {END}"]
        from .standards_rules import format_code

        # The block follows the look of the file it goes into.
        follow = {k: v for k, v in self.follow.items() if k in ("indent", "quotes", "semicolons")}
        block = format_code("\n".join((base + x) if x else "" for x in out), self.lang, follow) + "\n"
        head, tail = pc.code[: pc.end].rstrip(" \t"), pc.code[pc.end :]
        new = f"{head.rstrip()}\n\n{block}{'' if not py else chr(10) * 2 if tail.strip() else ''}{tail.lstrip(chr(10)) if py else tail}"
        if self.tool == "selenium" and self.lang in ("typescript", "javascript") and methods:
            line = self._import_line(pc.path, f"{self.helpers}/app-base-page", "appBasePage", pc.code)
            new = f"// {START} for the methods at the end of this class.\n{line}\n// {END}\n" + new
        return new

    # ------------------------------------------------------------------ names and imports

    def java_package(self) -> str:
        return self.helpers.split("/java/", 1)[1].replace("/", ".")

    def module(self, name: str) -> str:
        root = self.python_root()
        return (self.helpers[len(root) + 1 :] if root else self.helpers).replace("/", ".") + f".{name}"

    def esm(self) -> bool:
        """JavaScript repositories write import or require. Follow what the tests there do."""
        if self.lang == "typescript" or self.tool == "cypress":
            return True
        text = "\n".join(self.code.values())
        return len(re.findall(r"^import .* from ", text, re.M)) > len(re.findall(r"\brequire\(", text))

    def _import_line(self, path: str, target: str, name: str, code: str = "", default: bool = False) -> str:
        module = _rel_import(posixpath.dirname(path), target)
        es = self.esm() if not code or self.lang == "typescript" else not re.search(r"\brequire\(|module\.exports", code)
        what = name if default else f"{{ {name} }}"
        return f"import {what} from '{module}{self._js_ext()}';" if es else f"const {what.replace(' as ', ': ')} = require('{module}');"

    def _js_ext(self) -> str:
        return ".js" if self.lang == "javascript" and self.esm() and self.tool != "cypress" and re.search(r'"type"\s*:\s*"module"', _read(self.root / "package.json")) else ""

    def helper_files(self) -> list[GenFile]:
        """Sign-in, one-time codes, waiting and a base page, taken from the built-in framework and put in one folder."""
        keep = re.compile(r"(^|/)support/[\w-]+\.(ts|js|py|java)$|(^|/)(BasePage|base_page)\.(ts|js|py|java)$")
        files = [f for f in scaffold(self.profile, "") + network_files(self.profile) if keep.search(f.path) and not f.path.endswith(("index.d.ts", "/e2e.ts", "/e2e.js"))]
        if self.lang == "python":
            files = [f for f in files if not f.path.endswith("__init__.py")] + [GenFile("support/__init__.py", "")]
        for f in files:
            f.kind = "support"
            if re.search(r"(BasePage|base_page)\.", f.path):
                f.code = self._open_base(f.code)
            elif f.path.endswith("otp.py"):
                # Only needed with a one-time code, so the repository does not get new packages for it.
                f.code = re.sub(r"\b(pyotp|requests)\.(?=\w+\()", r'_need("\1").', re.sub(r"(?m)^import (pyotp|requests)\n", "", f.code))
                f.code = f.code.replace("import os\n", "import importlib\nimport os\n", 1)
                f.code = re.sub(r"(?m)^(?=def |class |@)", lambda _: 'def _need(name: str):\n    """A package that only one-time codes use."""\n    try:\n        return importlib.import_module(name)\n    except ImportError as exc:\n        raise RuntimeError(f"Install {name} to sign in with a one-time code: pip install {name}") from exc\n\n\n', f.code, count=1)
        return files

    def _open_base(self, code: str) -> str:
        """The base page also works on its own, for page objects that do not extend it. Checks wait for the app to answer."""
        code = code.replace("""        return driver.findElements(by).stream().anyMatch(WebElement::isDisplayed);""",
                            """        try {
            return wait.until(d -> d.findElements(by).stream().anyMatch(WebElement::isDisplayed));
        } catch (org.openqa.selenium.TimeoutException e) {
            return false;
        }""")
        code = code.replace("""    const els = await this.driver.findElements(by);
    for (const e of els) if (await e.isDisplayed()) return true;
    return false;""", """    const shown = async () => {
      for (const e of await this.driver.findElements(by)) if (await e.isDisplayed().catch(() => false)) return true;
      return false;
    };
    return this.driver.wait(shown, 10000).then(() => true, () => false);""")
        code = code.replace("""        return any(e.is_displayed() for e in self.driver.find_elements(*locator))""", """        try:
            return bool(self.wait.until(lambda d: any(e.is_displayed() for e in d.find_elements(*locator))))
        except TimeoutException:
            return False""")
        if "except TimeoutException" in code:
            code = code.replace("from selenium.webdriver.remote.webdriver", "from selenium.common.exceptions import TimeoutException\nfrom selenium.webdriver.remote.webdriver", 1)
        if self.lang == "java":
            code = re.sub(r"(?m)^(    )protected (?=(?!final)[\w<>\[\]]+(?: \w+)?\()", r"\1public ", code)
            if self.tool == "selenium":
                code = code.rstrip().removesuffix("}") + ("\n    public void choose(By by, String text) {\n        choose(find(by), text);\n    }\n\n    public void choose(WebElement el, String text) {\n"
                                                         "        new org.openqa.selenium.support.ui.Select(el).selectByVisibleText(text);\n    }\n}\n")
        elif self.lang == "python" and self.tool == "selenium" and "def choose(" not in code:
            code = code.rstrip() + "\n\n    def choose(self, locator, text: str) -> None:\n        from selenium.webdriver.support.ui import Select\n\n        Select(self.find(locator)).select_by_visible_text(text)\n"
        elif self.tool == "selenium" and self.lang in ("typescript", "javascript") and not re.search(r"\bchoose\(", code):
            t = ": By, text: string" if self.lang == "typescript" else ", text"
            code = re.sub(r"\n\}(?=\s*(?:module\.exports.*)?\s*$)", lambda _: f"\n\n  async choose(locator{t}) {{\n    const list = await this.find(locator);\n    await list.findElement(By.xpath(`.//option[normalize-space()='${{text}}']`)).click();\n  }}\n}}", code, count=1)
        return code

    def place(self, files: list[GenFile], tests_reused: dict[str, PageClass], base_url: str) -> tuple[list[GenFile], dict[str, str]]:
        """Move generated files to where this repository keeps such files, and fix every import. Returns the files and the moves."""
        moves: dict[str, str] = {}
        for f in files:
            name = f.path.rsplit("/", 1)[-1]
            if re.match(r"(BasePage|base_page)\.", name):
                new = {"java": "AppBasePage.java", "python": "app_base_page.py"}.get(self.lang, f"app-base-page.{name.rsplit('.', 1)[-1]}")
                moves[f.path] = f"{self.helpers}/{new}"
            elif re.search(r"(^|/)support/[\w-]+\.\w+$", f.path) and f.kind not in ("page", "web", "api"):
                moves[f.path] = f"{self.helpers}/{name}"
            elif f.kind == "page" and self.lang in ("typescript", "javascript"):
                stem, suffix = name.rsplit(".", 1)
                kebab = snake(stem).replace("_", "-").removesuffix("-page")
                new = {"dot": f"{kebab}.page", "kebab": f"{kebab}-page", "snake": f"{snake(stem)}"}.get(self.follow.get("page_file", ""), stem)
                moves[f.path] = f"{f.path.rsplit('/', 1)[0]}/{new}.{suffix}"
            elif f.kind in ("web", "api") and self.lang in ("typescript", "javascript") and self.follow.get("test_suffix"):
                moves[f.path] = re.sub(r"\.(spec|test|cy)\.(\w+)$", rf".{self.follow['test_suffix']}.\2", f.path)
        taken = {c.lower() for c in self.code}
        for f in files:
            now = moves.get(f.path, f.path)
            if now.lower() in taken and now not in self.own or self._reviewed(now):
                folder, name = now.rsplit("/", 1)
                stem, suffix = name.split(".", 1)
                new = {"java": re.sub(r"(Test)?$", lambda m: f"Autoqa{m.group(1) or ''}", stem, count=1), "python": f"{stem}_autoqa"}.get(self.lang, f"{stem}-autoqa")
                if self.lang == "java":
                    f.code = re.sub(rf"\b{re.escape(stem)}\b", new, f.code)
                moves[f.path] = f"{folder}/{new}.{suffix}"
        out = [replace(f, path=moves.get(f.path, f.path), code=self._imports(f, moves, tests_reused.get(f.path))) for f in files]
        if self.lang == "java":
            out = [replace(f, code=self._java_package_line(f)) for f in out]
        out = [replace(f, code=self._addresses(f, base_url)) for f in out]
        return out, moves

    def _java_package_line(self, f: GenFile) -> str:
        if "/java/" not in f.path:
            return f.code
        pkg = posixpath.dirname(f.path).split("/java/", 1)[1].replace("/", ".")
        return re.sub(r"^package [\w.]+;", f"package {pkg};", f.code, count=1, flags=re.M)

    def _imports(self, f: GenFile, moves: dict[str, str], page: PageClass | None) -> str:
        code = f.code
        new_path = moves.get(f.path, f.path)
        if self.lang == "java":
            pkg, helper = java_pkg(self.profile), self.java_package()
            pages_pkg = page_dir(self.profile).split("/java/", 1)[-1].replace("/", ".")
            code = re.sub(r"\bBasePage\b", "AppBasePage", code)
            code = code.replace("public abstract class AppBasePage", "public class AppBasePage")
            code = re.sub(rf"\b{re.escape(pkg)}\.support\.", f"{helper}.", code)
            code = re.sub(rf"\b{re.escape(pkg)}\.pages\.", f"{pages_pkg}.", code)
            if re.search(r"\bextends AppBasePage\b|\bnew AppBasePage\b", code):
                code = re.sub(r"^(package [\w.]+;\n)", rf"\1\nimport {helper}.AppBasePage;", code, count=1, flags=re.M)
            if page:
                full = posixpath.dirname(page.path).split("/java/", 1)[-1].replace("/", ".") + "." + page.name
                code = re.sub(rf"^import {re.escape(pages_pkg)}\.{page.name};", f"import {full};", code, flags=re.M)
            return code
        if self.lang == "python":
            root = self.python_root()
            code = re.sub(r"\bBasePage\b", "AppBasePage", code)
            code = re.sub(r"\bpages\.base_page\b", self.module("app_base_page"), code)
            code = re.sub(r"(?m)^(from|import) support\b", lambda m: f"{m.group(1)} {self.module('')[:-1]}", code)
            folder = page_dir(self.profile).replace("/", ".")
            if root and folder.startswith(root.replace("/", ".") + "."):
                code = re.sub(rf"(?m)^from {re.escape(folder)}\.", f"from {folder[len(root) + 1:]}.", code)
            if page:
                mod = page.path.removesuffix(".py")
                mod = (mod[len(root) + 1 :] if root else mod).replace("/", ".")
                code = re.sub(rf"(?m)^from [\w.]+ import {page.name}$", f"from {mod} import {page.name}", code)
                code = self._py_import(code, f"from {self.module('app_base_page')} import AppBasePage") if "AppBasePage(" in code else code
            return code
        by_stem = {k.rsplit(".", 1)[0]: v.rsplit(".", 1)[0] for k, v in moves.items()}
        here, there = posixpath.dirname(f.path), posixpath.dirname(new_path)

        def fix(m: re.Match) -> str:
            old = posixpath.normpath(posixpath.join(here, m.group(2)))
            if old not in by_stem and (known := re.search(r"(?:^|/)(support/[\w-]+)$", old)):
                old = f"src/{known.group(1)}"  # the built-in base page expects its helpers in src/support
            return m.group(1) + _rel_import(there, by_stem.get(old, old)) + m.group(3)

        code = re.sub(r"(from '|require\('|^import ')(\.[^']+)(')", fix, code, flags=re.M)
        code = re.sub(r"\bBasePage\b", "AppBasePage", code)
        if page:
            code = re.sub(rf"^(?:import|const) \{{ {page.name} \}} .*$", lambda _: self._import_line(new_path, page.path.rsplit(".", 1)[0], page.name, default=page.export == "default"), code, count=1, flags=re.M)
            if "new AppBasePage(" in code:
                code = self._import_line(new_path, f"{self.helpers}/app-base-page", "AppBasePage") + "\n" + code
        if self.tool == "cypress" and f.kind == "web":
            names = [n for n in ("openPage",) if f"{n}(" in code]
            code = (self._import_line(new_path, f"{self.helpers}/open-page", ", ".join(names)) if names else f"import '{_rel_import(there, self.helpers + '/login')}';") + "\n" + code
        return code

    def _py_import(self, code: str, line: str) -> str:
        last = [m for m in re.finditer(r"^(?:from|import) .*\n", code, re.M)]
        at = last[-1].end() if last else 0
        return code if line in code else code[:at] + line + "\n" + code[at:]

    def _addresses(self, f: GenFile, base_url: str) -> str:
        """Pages open with the full address, because the settings of the repository may not hold one. BASE_URL wins."""
        code, base = f.code, base_url.rstrip("/")
        name = f.path.rsplit("/", 1)[-1]
        if self.tool == "cypress":
            return code
        if self.lang == "java":
            return code.replace('System.getenv().getOrDefault("BASE_URL", "")', f'System.getenv().getOrDefault("BASE_URL", {java_str(base)})')
        if self.tool == "playwright":
            if self.lang == "python":
                if name == "app_base_page.py":
                    code = re.sub(r"self\.page\.goto\((\w+)\)", r"self.page.goto(full_url(\1))", code)
                    return re.sub(r"(?m)^class AppBasePage", lambda _: f'BASE_URL = os.environ.get("BASE_URL") or {py_str(base)}\n\n\ndef full_url(path: str) -> str:\n    """The address of a page. BASE_URL wins over the address the tests were made with."""\n    return BASE_URL.rstrip("/") + path if path.startswith("/") else path\n\n\nclass AppBasePage', code, count=1).replace("from urllib.parse", "import os\nfrom urllib.parse", 1)
                if f.kind == "web" and re.search(r"page\.goto\('", code):
                    code = re.sub(r"page\.goto\(('(?:\\.|[^'\\])*')\)", r"page.goto(full_url(\1))", code)
                    code = self._py_import(code, f"from {self.module('app_base_page')} import full_url")
                return code
            if name.startswith("app-base-page."):
                typed = ": string" if self.lang == "typescript" else ""
                code = re.sub(r"this\.page\.goto\((\w+)\)", r"this.page.goto(fullUrl(\1))", code)
                helper = f"\n/** The address of a page. BASE_URL wins over the address the tests were made with. */\nfunction fullUrl(path{typed}){typed} {{\n  const base = process.env.BASE_URL || {js_str(base)};\n  return path.startsWith('/') ? base.replace(/\\/$/, '') + path : path;\n}}\n"
                code = re.sub(r"^(?=(?:export )?class AppBasePage)", lambda _: helper.lstrip("\n") + "\n", code, count=1, flags=re.M)
                code = code.replace("\nfunction fullUrl", "\nexport function fullUrl") if "export class" in code else re.sub(r"module\.exports = \{ ", "module.exports = { fullUrl, ", code)
                return code
            if f.kind == "web" and re.search(r"page\.goto\('", code):
                code = re.sub(r"page\.goto\(('(?:\\.|[^'\\])*')\)", r"page.goto(fullUrl(\1))", code)
                code = self._import_line(f.path, f"{self.helpers}/app-base-page", "fullUrl") + "\n" + code
            return code
        if self.lang in ("typescript", "javascript"):
            code = re.sub(r"process\.env\.BASE_URL\s*(?:\?\?|\|\|)\s*''", f"(process.env.BASE_URL || {js_str(base)})", code)
            if name.startswith("app-base-page."):
                typed = ": WebDriver" if self.lang == "typescript" else ""
                code = code.rstrip() + "\n"
                helper = f"\n/** For page objects of this repository that need one more action. */\n{'export ' if 'export class' in code else ''}function appBasePage(driver{typed}) {{\n  return new AppBasePage(driver);\n}}\n"
                code = code + helper if "export class" in code else code.replace("module.exports = { ", helper.lstrip("\n") + "\nmodule.exports = { appBasePage, ")
        return code

    # ------------------------------------------------------------------ base test, driver and fixtures

    def fit(self, files: list[GenFile], base_url: str) -> tuple[list[GenFile], str]:
        """Use the base test, the driver and the fixtures this repository already has. Returns the files and how Java reaches the browser."""
        if self.lang == "java":
            return self._fit_java(files)
        if self.lang == "python":
            return self._fit_python(files, base_url), ""
        if self.tool == "playwright":
            return self._fit_playwright(files), ""
        if self.tool == "selenium":
            return self._fit_driver(files), ""
        return self._fit_cypress(files), ""

    def _fit_java(self, files: list[GenFile]) -> tuple[list[GenFile], str]:
        kind = "Page" if self.tool == "playwright" else "WebDriver"
        users = Counter(m for rel, t in self.code.items() if re.search(r"@Test\b", t) for m in re.findall(r"class \w+ extends (\w+)", t))
        base = accessor = where = ""
        for rel, t in sorted(self.code.items(), key=lambda x: -users.get(Path(x[0]).stem, 0)):
            name = Path(rel).stem
            if not (users.get(name) or re.search(r"(?i)^(base|abstract).*test|test.*base", name)) or not re.search(r"@Before(Method|Each|Class|All|Suite|Test)\b", t) or re.search(rf"\bclass {name}\s*<", t):
                continue
            m = re.search(rf"(?:public|protected)\s+(?:static\s+)?{kind}\s+(\w+)\s*\(\s*\)", t)
            n = re.search(rf"^\s*(?:(?:public|protected)\s+)(?:static\s+)?{kind}\s+(\w+)\s*[;=]", t, re.M)
            if m or n:
                base, where = name, posixpath.dirname(rel).split("/java/", 1)[-1].replace("/", ".")
                accessor = f"{m.group(1)}()" if m else n.group(1)
                break
        if not base:
            self.notes.append("No base test class was recognised, so the new tests use their own one (AppBaseTest).")
            own = next(f for f in scaffold(self.profile, "") if f.path.endswith("/BaseTest.java"))
            where = self.java_package().removesuffix(".autoqa") + ".autoqa"
            test_path = f"src/test/java/{where.replace('.', '/')}/AppBaseTest.java"
            if self.helpers.startswith("src/main"):
                where += "test"
                test_path = f"src/test/java/{where.replace('.', '/')}/AppBaseTest.java"
            code = re.sub(r"^package [\w.]+;", f"package {where};", own.code, count=1, flags=re.M).replace("class BaseTest", "class AppBaseTest")
            files = [*files, GenFile(test_path, code)]
            base, accessor = "AppBaseTest", "page" if kind == "Page" else "driver"
        var = "page" if kind == "Page" else "driver"
        out = []
        for f in files:
            if f.kind in ("web", "api") and re.search(r"extends BaseTest\b", f.code):
                code = re.sub(r"^import [\w.]+\.base\.BaseTest;", f"import {where}.{base};", f.code, flags=re.M).replace("extends BaseTest", f"extends {base}")
                if accessor != var:
                    typed = f"com.microsoft.playwright.Page {var}" if kind == "Page" else f"org.openqa.selenium.WebDriver {var}"
                    code = re.sub(r"(public void \w+\(\)[^{]*\{\n(?:\s+//.*\n)+)(?=\s+[^}\s])", lambda m: f"{m.group(1)}        {typed} = {accessor};\n", code)
                f = replace(f, code=code)
            out.append(f)
        return out, accessor

    def _fit_python(self, files: list[GenFile], base_url: str) -> list[GenFile]:
        text = "\n".join(t for rel, t in self.code.items() if rel.endswith("conftest.py") or "fixture" in t)
        have = {m.group(1): m.group(2) for m in re.finditer(r"@pytest\.fixture[^\n]*\n(?:@[^\n]*\n)*def (\w+)\([^)]*\)[^\n]*:\n(.*?)(?=\n@|\n(?:def|class) |\Z)", text, re.S)}
        reqs = "\n".join(_read(self.root / n) for n in ("requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "requirements-dev.txt", "requirements/base.txt"))
        plugin = "pytest-playwright" in reqs
        blocks, names = [], []
        if self.tool == "playwright" and not plugin and "page" not in have:
            other = next((n for n, b in have.items() if "new_page()" in b), "")
            names.append("page")
            blocks.append(f'@pytest.fixture\ndef page({other}):\n    """The page fixture of this repository under the name the tests use."""\n    return {other}\n' if other else
                          '@pytest.fixture\ndef page():\n    """One browser page per test."""\n    from playwright.sync_api import sync_playwright\n\n    with sync_playwright() as p:\n'
                          '        browser = p.chromium.launch(headless=os.environ.get("HEADLESS", "1") != "0", executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH") or None)\n        yield browser.new_page()\n        browser.close()\n')
        if self.tool == "selenium":
            if "driver" not in have:
                other = next((n for n, b in have.items() if re.search(r"webdriver\.|(?i:driver)_?factory|create_driver|get_driver", b) and re.search(r"\b(yield|return)\b", b)), "")
                names.append("driver")
                if other:
                    blocks.append(f'@pytest.fixture\ndef driver({other}):\n    """The browser fixture of this repository under the name the tests use."""\n    return {other}\n')
                else:
                    blocks.append('@pytest.fixture\ndef driver():\n    """One browser per test."""\n    from selenium import webdriver\n\n    options = webdriver.ChromeOptions()\n    if os.environ.get("HEADLESS", "1") != "0":\n        options.add_argument("--headless=new")\n'
                                  '    if os.environ.get("BROWSER_EXECUTABLE_PATH"):\n        options.binary_location = os.environ["BROWSER_EXECUTABLE_PATH"]\n    options.add_argument("--no-sandbox")\n    options.add_argument("--window-size=1366,900")\n'
                                  '    options.add_experimental_option("prefs", {"credentials_enable_service": False, "profile.password_manager_enabled": False, "profile.password_manager_leak_detection": False})\n    browser = webdriver.Chrome(options=options)\n    yield browser\n    browser.quit()\n')
            if "base_url" not in have:
                names.append("base_url")
                blocks.append(f'@pytest.fixture(scope="session")\ndef base_url():\n    """The address of the app under test."""\n    return (os.environ.get("BASE_URL") or {py_str(base_url.rstrip("/"))}).rstrip("/")\n')
        if not blocks:
            return files
        helper = GenFile(f"{self.helpers}/fixtures.py", '"""Fixtures the generated tests need and this repository does not have under these names."""\n\nimport os\n\nimport pytest\n\n\n' + "\n\n".join(blocks))
        line = f"from {self.module('fixtures')} import {', '.join(names)}  # noqa: F401"
        return [replace(f, code=self._py_import(f.code, line)) if f.kind in ("web",) else f for f in files] + [helper]

    def _fit_playwright(self, files: list[GenFile]) -> list[GenFile]:
        """Tests import ``test`` from where most tests of this repository do."""
        sources: Counter = Counter()
        for rel, t in self.code.items():
            m = re.search(r"(?:import|const) \{[^}]*\btest\b[^}]*\} (?:from|= require\() ?['\"]([^'\"]+)['\"]", t)
            if m and re.search(r"\.(spec|test)\.", rel):
                target = m.group(1)
                sources[posixpath.normpath(posixpath.join(posixpath.dirname(rel), target)) if target.startswith(".") else target] += 1
        common = sources.most_common(1)[0][0] if sources else "@playwright/test"
        known = next((rel for rel in self.code if rel.rsplit(".", 1)[0] == common or rel.rsplit(".", 1)[0] == common + "/index"), "")
        if not known or not re.search(r"export (?:const|let) test\b|export \{[^}]*\btest\b|\btest\s*[,}]", self.code[known]):
            return self._js_style(files)
        expect = bool(re.search(r"\bexpect\b", self.code[known]))
        out = []
        for f in files:
            if f.kind in ("web", "api"):
                line = self._import_line(f.path, common, "test, expect" if expect else "test")
                code = re.sub(r"^(?:import|const) \{ test, expect \}.*'@playwright/test'\)?;", lambda _: line + ("" if expect else "\n" + ("import { expect } from '@playwright/test';" if self.esm() else "const { expect } = require('@playwright/test');")), f.code, count=1, flags=re.M)
                f = replace(f, code=code)
            out.append(f)
        return self._js_style(out)

    def _fit_driver(self, files: list[GenFile]) -> list[GenFile]:
        """Selenium: create the browser with the repository's own function when it has one."""
        for rel, t in self.code.items():
            m = re.search(r"export (default )?(?:async )?function ((?:create|get|build|init|start|launch)\w*(?:[dD]river|[bB]rowser)\w*)\(\s*(?:\w+\s*(?::[^=,)]+)?=[^,)]+)?\)", t)
            if m and "Builder" in t:
                helper = next((f for f in files if f.path.startswith(self.helpers) and re.search(r"/driver\.(ts|js)$", f.path)), None)
                if helper:
                    imp = self._import_line(helper.path, rel.rsplit(".", 1)[0], "openBrowser" if m.group(1) else f"{m.group(2)} as openBrowser", default=bool(m.group(1)))
                    helper.code = f"{imp}\n\n/** The browser comes from this repository's own function. */\nexport async function createDriver() {{\n  return openBrowser();\n}}\n"
                break
        return self._js_style(files)

    def _fit_cypress(self, files: list[GenFile]) -> list[GenFile]:
        typed = self.lang == "typescript"
        code = ("import './login';\n\n/** Opens a page. Signs in first when the app shows the login form, and replays the clicks a screen needs. */\n"
                f"export function openPage(path{': string' if typed else ''}, setup{': string[][]' if typed else ''} = []){': void' if typed else ''} {{\n  cy.visit(path);\n  cy.loginIfNeeded();\n  cy.visit(path);\n"
                "  setup.forEach(([stepPath, css]) => {\n    cy.visit(stepPath);\n    cy.get('body').then(($body) => {\n      if ($body.find(css).length) cy.get(css).first().click();\n    });\n  });\n  if (setup.length) cy.visit(path);\n}\n")
        out = []
        for f in files:
            if typed and f.path == f"{self.helpers}/login.ts" and "declare global" not in f.code:
                f = replace(f, code=f.code.rstrip() + "\n\ndeclare global {\n  // eslint-disable-next-line @typescript-eslint/no-namespace\n  namespace Cypress {\n    interface Chainable {\n      loginIfNeeded(): Chainable<void>;\n    }\n  }\n}\n\nexport {};\n")
            out.append(f)
        return out + [GenFile(f"{self.helpers}/open-page.{'ts' if typed else 'js'}", code)]

    def _js_style(self, files: list[GenFile]) -> list[GenFile]:
        """JavaScript repositories that use import get import, with the file ending when Node needs it."""
        if self.lang != "javascript" or not self.esm():
            return files
        end = self._js_ext()
        out = []
        for f in files:
            code = re.sub(r"^const (\{[^}]*\}|\w+) = require\('([^']+)'\);", lambda m: f"import {m.group(1).replace(': ', ' as ')} from '{m.group(2)}{end if m.group(2).startswith('.') and not m.group(2).endswith('.js') else ''}';", f.code, flags=re.M)
            code = re.sub(r"^module\.exports = (\{[^}]*\});", r"export \1;", code, flags=re.M)
            if end and re.search(r"\.(js|mjs)$", f.path):
                code = re.sub(r"^(import .* from ')(\.[^']+?)(?:\.js)?(';)", rf"\1\2{end}\3", code, flags=re.M)
            out.append(replace(f, code=code))
        return out

    def finish(self, files: list[GenFile]) -> list[GenFile]:
        """The last touch: module style and the written code rules."""
        from .standards_rules import format_code

        return [replace(f, code=format_code(f.code, self.lang, self.follow)) if re.search(r"\.(ts|js|py|java)$", f.path) else f for f in self._js_style(files)]


def fit(repo: Repo, generated: list[GenFile], screens: list[tuple[GenFile, str, str, list[dict], list | None]], base_url: str) -> tuple[list[GenFile], dict[str, dict[str, tuple[str, str]]], str]:
    """Fit generated pages and tests into the repository.

    ``screens`` holds (generated page object, name, address, elements, setup clicks). Returns the files to write, the
    page methods each test file has to record itself, and how Java reaches the browser.
    """
    reused: dict[str, dict] = {}
    of_page: dict[str, PageClass] = {}
    drop: set[str] = set()
    for gen, name, url, elements, setup in screens:
        pc = repo.match(name, elements)
        if not pc:
            continue
        cls = re.search(r"class (\w+)", gen.code).group(1)
        tests = [t for t in generated if t.kind == "web" and re.search(rf"\b{cls}\b", t.code)]
        drop.add(gen.path)
        if not tests:
            continue
        reused.update(repo.use_page(pc, gen, url, elements, setup, tests))
        of_page.update({t.path: pc for t in tests})
    files = [f for f in generated if f.path not in drop] + repo.helper_files()
    files, moves = repo.place(files, of_page, base_url)
    files, accessor = repo.fit(files, base_url)
    return files, {moves.get(k, k): v for k, v in reused.items()}, accessor
