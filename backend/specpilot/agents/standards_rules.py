"""The written coding rules of an existing automation repository.

Reads the standards documents and the lint and format settings, and turns them into rules the
generated code follows. A written rule wins over what the existing code does. Every place where
the two differ is listed, so the person can see it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

from ..ingestion.code_index import walk

DOC_NAME = re.compile(r"(?i)(^|/)(contributing|coding[-_ ]?(standards?|guidelines?|conventions?|rules)|style[-_ ]?guide|standards?|conventions?|guidelines?)(\.[\w-]+)?\.(md|markdown|txt|rst|adoc)$|(^|/)(docs?|documentation|wiki)/[^/]*(standard|convention|guideline|style)[^/]*\.(md|markdown|txt|rst|adoc)$")
README_PART = re.compile(r"(?i)(coding|code|naming|style|locator|test).{0,20}(standard|convention|guideline|rule|style|strateg)|^(standards?|conventions?|guidelines?)$")
NUMBER = {"two": 2, "four": 4, "three": 3, "eight": 8}


def _text(path: Path, limit: int = 200_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _json(text: str) -> dict:
    """JSON that may hold comments and trailing commas."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)
    try:
        out = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
        return out if isinstance(out, dict) else {}
    except ValueError:
        return {}


def _readme_parts(text: str) -> str:
    """Only the sections of a README that are about rules."""
    out, keep, level = [], False, 0
    for line in text.splitlines():
        m = re.match(r"(#+)\s*(.+)", line)
        if m and (not keep or len(m.group(1)) <= level):
            keep, level = bool(README_PART.search(m.group(2).strip())), len(m.group(1))
        if keep:
            out.append(line)
    return "\n".join(out)


def _negative(line: str) -> bool:
    return bool(re.search(r"(?i)\b(no|not|never|avoid|don'?t|without|forbidden|prohibited|must not|instead of)\b", line))


def rules_from_text(text: str, source: str) -> list[dict]:
    """The rules this app can follow by itself. Everything else still goes to the AI as written."""
    found: list[dict] = []

    def add(key: str, value, line: str) -> None:
        found.append({"key": key, "value": value, "source": source, "text": line.strip(" -*\t#>")[:200]})

    code = False
    for raw in text.splitlines():
        if raw.strip().startswith("```"):
            code = not code
        line = raw.strip()
        if code or not line:
            continue
        low = line.lower()
        no = _negative(low)
        if re.search(r"indent|spaces? per|tab", low) and "table" not in low:
            m = re.search(r"\b(\d|two|three|four|eight)[- ]spaces?\b", low)
            if m:
                add("indent", NUMBER.get(m.group(1)) or int(m.group(1)), line)
            elif re.search(r"\b(use|with|by)\b.*\btabs?\b", low) and not no:
                add("indent", "tab", line)
        m = re.search(r"\b(single|double)[- ]quot", low)
        if m:
            value = m.group(1)
            if re.search(rf"(not|never|avoid|don'?t)\b[^.,]*\b{value}[- ]quot", low):
                value = "double" if value == "single" else "single"
            add("quotes", value, line)
        if "semicolon" in low:
            add("semicolons", not (no or "omit" in low), line)
        m = re.search(r"(?:line|column|character).{0,40}?\b(\d{2,3})\b|\b(\d{2,3})\b.{0,15}(?:character|column|char)", low)
        if m and 60 <= int(m.group(1) or m.group(2)) <= 300 and re.search(r"line|width|column", low):
            add("line_length", int(m.group(1) or m.group(2)), line)
        if "xpath" in low and no:
            add("no_xpath", True, line)
        if re.search(r"thread\.sleep|time\.sleep|waitfortimeout|hard[- ]?(coded )?(wait|sleep)|cy\.wait|\bsleeps?\b", low) and no:
            add("no_hard_waits", True, line)
        if re.search(r"(?i)locator|selector|element", low) and not no:
            for name, pat in (("data-testid", r"data-?test-?id|data-test|getbytestid|test id"), ("role", r"getbyrole|by role|\brole\b"), ("label", r"getbylabel|by label"), ("id", r"\bids?\b(?! attribute of test)"), ("css", r"\bcss\b")):
                if re.search(pat, low):
                    add("locator", name, line)
                    break
        if re.search(r"(?i)\b(files?|named?|naming|specs?|page objects?|class(es)?|tests?)\b", low):
            m = re.search(r"[`'\"*<]?(?:<?[\w-]+>?|\*)(\.page|-page|_page|Page)\.(ts|js|py|java)\b", line)
            if m:
                add("page_file", {".page": "dot", "-page": "kebab", "_page": "snake", "Page": "class"}[m.group(1)], line)
            m = re.search(r"\.(spec|test|cy)\.(ts|js)\b", line)
            if m:
                add("test_suffix", m.group(1), line)
            if not no and re.search(r"(?i)method|function", low):
                m = re.search(r"(?i)camel ?case|snake[_ ]?case", low)
                if m:
                    add("method_case", "camelCase" if "camel" in m.group(0).lower() else "snake_case", line)
    return found


def rules_from_settings(root: Path, files: list[str], language: str) -> list[dict]:
    out: list[dict] = []

    def add(key: str, value, source: str, text: str) -> None:
        out.append({"key": key, "value": value, "source": source, "text": text})

    script = language in ("typescript", "javascript")
    suffix = {"typescript": "ts", "javascript": "js", "python": "py", "java": "java"}.get(language, "")
    for rel in files:
        name = rel.rsplit("/", 1)[-1]
        if rel.count("/") > 1:
            continue
        text = ""
        if name == ".editorconfig":
            section, values = "", {}
            for line in _text(root / rel).splitlines():
                line = line.strip()
                if line.startswith("["):
                    section = line[1:-1]
                elif "=" in line and (section == "*" or re.search(rf"(?<![\w]){suffix}(?![\w])", section)):
                    k, v = (x.strip().lower() for x in line.split("=", 1))
                    values[k] = v
            if values.get("indent_style") == "tab":
                add("indent", "tab", rel, "indent_style = tab")
            elif values.get("indent_size", "").isdigit():
                add("indent", int(values["indent_size"]), rel, f"indent_size = {values['indent_size']}")
            if values.get("max_line_length", "").isdigit():
                add("line_length", int(values["max_line_length"]), rel, f"max_line_length = {values['max_line_length']}")
        elif script and (name.startswith(".prettierrc") or name == "prettier.config.js" or name == "package.json"):
            text = _text(root / rel)
            conf = _json(text)
            conf = conf.get("prettier") if name == "package.json" else conf
            if not isinstance(conf, dict):
                continue
            if not conf and name != "package.json":
                conf = {k: v for k, v in re.findall(r"[\"']?(tabWidth|useTabs|singleQuote|semi|printWidth)[\"']?\s*:\s*(\w+)", text)}
                conf = {k: {"true": True, "false": False}.get(v, int(v) if v.isdigit() else v) for k, v in conf.items()}
            if not conf and name == "package.json":
                continue
            # Prettier's own defaults apply to everything the file does not name.
            add("indent", "tab" if conf.get("useTabs") else int(conf.get("tabWidth", 2)), rel, f"tabWidth: {conf.get('tabWidth', 2)}")
            add("quotes", "single" if conf.get("singleQuote") else "double", rel, f"singleQuote: {bool(conf.get('singleQuote'))}".lower())
            add("semicolons", conf.get("semi", True) is not False, rel, f"semi: {conf.get('semi', True)}".lower())
            add("line_length", int(conf.get("printWidth", 80)), rel, f"printWidth: {conf.get('printWidth', 80)}")
        elif script and re.match(r"\.eslintrc|eslint\.config", name):
            text = _text(root / rel)
            m = re.search(r"[\"']?(?:@\w+(?:/\w+)?/)?indent[\"']?\s*:\s*\[\s*[^,\]]+,\s*(\d+|[\"']tab[\"'])", text)
            if m:
                add("indent", int(m.group(1)) if m.group(1).isdigit() else "tab", rel, m.group(0))
            m = re.search(r"[\"']?(?:@\w+(?:/\w+)?/)?quotes[\"']?\s*:\s*\[\s*[^,\]]+,\s*[\"'](single|double)[\"']", text)
            if m:
                add("quotes", m.group(1), rel, m.group(0))
            m = re.search(r"[\"']?(?:@\w+(?:/\w+)?/)?semi[\"']?\s*:\s*\[\s*[^,\]]+,\s*[\"'](always|never)[\"']", text)
            if m:
                add("semicolons", m.group(1) == "always", rel, m.group(0))
            if re.search(r"no-wait-for-timeout|no-unnecessary-waiting", text):
                add("no_hard_waits", True, rel, "no fixed waits")
        elif language == "python" and name in ("pyproject.toml", "ruff.toml", ".ruff.toml", "setup.cfg", ".flake8", "tox.ini"):
            text = _text(root / rel)
            m = re.search(r"(?m)^\s*(?:line[-_]length|max-line-length)\s*=\s*(\d+)", text)
            if m:
                add("line_length", int(m.group(1)), rel, m.group(0).strip())
            m = re.search(r"(?m)^\s*(?:quote-style|inline-quotes)\s*=\s*[\"']?(single|double)", text)
            if m:
                add("quotes", m.group(1), rel, m.group(0).strip())
            elif "[tool.black]" in text and "skip-string-normalization = true" not in text:
                add("quotes", "double", rel, "black")
        elif language == "java" and re.search(r"(?i)checkstyle.*\.xml$", name):
            text = _text(root / rel)
            m = re.search(r"Indentation\".*?basicOffset\"\s+value=\"(\d+)\"", text, re.S)
            if m:
                add("indent", int(m.group(1)), rel, f"basicOffset {m.group(1)}")
            m = re.search(r"LineLength\".*?max\"\s+value=\"(\d+)\"", text, re.S)
            if m:
                add("line_length", int(m.group(1)), rel, f"LineLength {m.group(1)}")
    return out


def observed(root: Path, files: list[str], language: str) -> dict:
    """What the existing code does, for the same points as the written rules."""
    suffixes = {"typescript": (".ts", ".tsx"), "javascript": (".js", ".jsx"), "python": (".py",), "java": (".java",)}.get(language, ())
    steps: Counter = Counter()
    quotes: Counter = Counter()
    ends: Counter = Counter()
    pages: Counter = Counter()
    tests: Counter = Counter()
    xpath = waits = 0
    for rel in [f for f in files if f.endswith(suffixes)][:300] if suffixes else []:
        text = _text(root / rel)
        last = 0
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith(("*", "//", "#", "/*")):
                continue
            lead = re.match(r"[ \t]*", line).group(0)
            width = len(lead)
            if "\t" in lead:
                steps["tab"] += 1
            elif width > last:
                steps[width - last] += 1
            last = width
            if line.rstrip().endswith(")") or line.rstrip().endswith(");"):
                ends[line.rstrip().endswith(";")] += 1
        quotes["single"] += len(re.findall(r"'[^'\n\"]*'", text))
        quotes["double"] += len(re.findall(r'"[^"\n\']*"', text))
        xpath += len(re.findall(r"(?i)by\.xpath|xpath=", text))
        waits += len(re.findall(r"Thread\.sleep|time\.sleep|waitForTimeout|wait_for_timeout|cy\.wait\(\d", text))
        name = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        kind = "dot" if name.endswith(".page") else "kebab" if name.endswith("-page") else "snake" if name.endswith("_page") else "class" if re.search(r"[a-z]Page$", name) else ""
        if kind:
            pages[kind] += 1
        m = re.search(r"\.(spec|test|cy)$", name)
        if m:
            tests[m.group(1)] += 1
    out: dict = {"no_xpath": not xpath, "no_hard_waits": not waits}
    if steps:
        out["indent"] = steps.most_common(1)[0][0]
    if sum(quotes.values()) and language != "java":
        out["quotes"] = quotes.most_common(1)[0][0]
    if language in ("typescript", "javascript") and ends:
        out["semicolons"] = ends[True] >= ends[False]
    if pages:
        out["page_file"] = pages.most_common(1)[0][0]
    if tests:
        out["test_suffix"] = tests.most_common(1)[0][0]
    return out


WORDS = {"indent": "Indentation", "quotes": "Quotes", "semicolons": "Semicolons", "line_length": "Line length", "no_xpath": "No XPath", "no_hard_waits": "No fixed waits", "locator": "First choice of locator",
         "page_file": "Page object file names", "test_suffix": "Test file names", "method_case": "Method names"}
_SHOW = {("page_file", "dot"): "login.page", ("page_file", "kebab"): "login-page", ("page_file", "snake"): "login_page", ("page_file", "class"): "LoginPage"}


def show(key: str, value) -> str:
    if (key, value) in _SHOW:
        return _SHOW[(key, value)]
    if key == "indent":
        return "tabs" if value == "tab" else f"{value} spaces"
    if key == "test_suffix":
        return f"name.{value}"
    return {True: "yes", False: "no"}.get(value, str(value)) if isinstance(value, bool) else str(value)


def read(root: Path, profile: dict, extra_docs: list[tuple[str, str]] | None = None) -> dict:
    """All written rules, the values to follow, and where the existing code differs from them."""
    language = profile.get("language") or ""
    files = [r for _, r in walk(root)]
    for hidden in (".editorconfig", ".prettierrc", ".prettierrc.json", ".prettierrc.js", ".prettierrc.yaml", ".prettierrc.yml", ".eslintrc", ".eslintrc.json", ".eslintrc.js", ".eslintrc.cjs", ".flake8", ".ruff.toml"):
        if (root / hidden).exists() and hidden not in files:
            files.append(hidden)
    docs: list[tuple[str, str]] = []
    for rel in files:
        if DOC_NAME.search(rel):
            docs.append((rel, _text(root / rel)))
        elif re.fullmatch(r"(?i)readme\.(md|txt|rst|adoc)", rel):
            part = _readme_parts(_text(root / rel))
            if part:
                docs.append((rel, part))
    docs += extra_docs or []
    found = rules_from_settings(root, files, language)
    for name, text in docs:
        found += rules_from_text(text, name)
    seen = observed(root, files, language)
    follow = dict(seen)
    differences, used = [], {}
    for r in found:  # a later source wins: documents come after tool settings, the uploaded document comes last
        follow[r["key"]] = r["value"]
        used[r["key"]] = r
    for key, r in used.items():
        if key in seen and seen[key] != r["value"] and not (key.startswith("no_") and seen[key]):
            have = "the code uses it" if key.startswith("no_") else show(key, seen[key])
            differences.append({"rule": WORDS.get(key, key), "written": show(key, r["value"]), "code": have, "source": r["source"], "text": r["text"]})
    return {
        "documents": [name for name, _ in docs],
        "written": [{"rule": WORDS.get(k, k), "value": show(k, r["value"]), "source": r["source"], "text": r["text"]} for k, r in used.items()],
        "follow": follow, "differences": differences,
        "text": "\n\n".join(f"From {name}:\n{text}" for name, text in docs)[:20_000],
    }


# --------------------------------------------------------------------------- following the rules


def _requote(line: str, want: str) -> str:
    """Change the quotes of plain strings. A string that holds either quote or a backslash stays as it is."""
    have, new = ("'", '"') if want == "double" else ('"', "'")
    out, i = [], 0
    while i < len(line):
        c = line[i]
        if c == "`" or line.startswith(("//", "#"), i) and (i == 0 or line[i - 1].isspace()):
            if c != "`":
                return "".join(out) + line[i:]
            end = line.find("`", i + 1)
            end = len(line) - 1 if end < 0 else end
            out.append(line[i : end + 1])
            i = end + 1
        elif c in "'\"":
            j = i + 1
            while j < len(line) and line[j] != c:
                j += 2 if line[j] == "\\" else 1
            body = line[i + 1 : j]
            plain = c == have and j < len(line) and not re.search(r"['\"\\]", body) and line[i : i + 3] != c * 3 and not (i and line[i - 1].isalpha() and "{" in body)
            out.append(new + body + new if plain else line[i : j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _regex_line(line: str) -> bool:
    return bool(re.search(r"[=(,:]\s*/[^/*\s].*/[gimsuy]*", line))


def format_code(code: str, language: str, follow: dict, base: int | None = None) -> str:
    """Write generated code the way the rules ask: indentation, quotes and semicolons."""
    indent, quotes, semi = follow.get("indent"), follow.get("quotes"), follow.get("semicolons")
    script = language in ("typescript", "javascript")
    base = base or (2 if script else 4)
    out, in_doc = [], False
    for line in code.split("\n"):
        body = line.lstrip(" ")
        lead = len(line) - len(body)
        star = body.startswith("*")  # the lines of a block comment sit one space further
        if indent and lead and not (language == "python" and indent != 4 and indent != "tab"):
            level, rest = divmod(lead - (1 if star and lead % base == 1 else 0), base)
            unit = "\t" if indent == "tab" else " " * int(indent)
            line = unit * level + " " * (rest + (1 if star and lead % base == 1 else 0)) + body
        triple = language == "python" and line.count('"""') % 2 == 1
        if quotes in ("single", "double") and language in ("typescript", "javascript", "python") and not in_doc and not triple and not body.startswith(("*", "/*")) and not (script and _regex_line(body)):
            line = _requote(line, quotes)
        if triple:
            in_doc = not in_doc
        if script and semi is False and line.rstrip().endswith(";") and not body.startswith(("for", "*", "//")):
            line = line.rstrip()[:-1]
        out.append(line)
    if script and semi is False:
        out = [(re.sub(r"^(\s*)(?=[\[(`])", r"\1;", x) if i and out[i - 1].strip() and not out[i - 1].rstrip().endswith(("{", "(", "[", ",", "=>", "&&", "||", "?", ":")) else x) for i, x in enumerate(out)]
    return "\n".join(out)


def run_formatter(root: Path, paths: list[str], language: str, run=subprocess.run) -> str:
    """Let the repository's own formatter finish the files we wrote, when it is installed there."""
    if not paths:
        return ""
    local = root / "node_modules" / ".bin" / ("prettier.cmd" if shutil.which("cmd") else "prettier")
    has = any((root / n).exists() for n in (".prettierrc", ".prettierrc.json", ".prettierrc.js", ".prettierrc.yaml", ".prettierrc.yml", "prettier.config.js")) or '"prettier"' in _text(root / "package.json")
    if language in ("typescript", "javascript") and local.exists() and has:
        cmd = [str(local), "--write", "--log-level", "warn", *paths]
    elif language == "python" and "[tool.black]" in _text(root / "pyproject.toml") and shutil.which("black"):
        cmd = ["black", "-q", *paths]
    else:
        return ""
    try:
        r = run(cmd, cwd=root, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return ""
    return Path(cmd[0]).stem if r.returncode == 0 else ""
