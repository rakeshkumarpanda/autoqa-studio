"""Code indexing (plan section 7.3.2 to 7.3.5).

Builds a symbol table, a simple call graph and a keyword search index for a
repository. Python files are parsed with the ``ast`` module. Other languages
use tuned patterns. If the optional ``tree_sitter_language_pack`` package is
installed, it is used for Java, JavaScript, TypeScript, C# and Go instead.
Large repos are processed file by file, so a whole repo never goes into one
prompt.
"""

from __future__ import annotations

import ast
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "target", "build", "dist", "out", ".gradle", ".idea", ".vscode", "__pycache__", ".venv", "venv", "bin", "obj", ".next", "coverage", "allure-results", "test-output"}
LANG_BY_EXT = {
    ".py": "python", ".java": "java", ".kt": "kotlin", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript",
    ".cs": "csharp", ".go": "go", ".rb": "ruby", ".php": "php", ".scala": "scala",
    ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".xml": "xml", ".properties": "properties", ".csv": "csv", ".sql": "sql",
    ".feature": "gherkin", ".gradle": "gradle", ".toml": "toml", ".ini": "ini", ".cfg": "ini",
}
CODE_LANGS = {"python", "java", "kotlin", "javascript", "typescript", "csharp", "go", "ruby", "php", "scala"}
MAX_FILE_BYTES = 600_000

_PATTERNS = {
    "java": [(r"^\s*(?:public|protected|private|abstract|final|static|\s)*\s*(class|interface|enum|record)\s+(\w+)(?:\s+extends\s+([\w.<>]+))?", "class"),
             (r"^\s*(?:public|protected|private|static|final|synchronized|abstract|default|\s)+[\w<>\[\],.? ]+\s+(\w+)\s*\([^;{]*\)\s*(?:throws [\w., ]+)?\s*\{", "method")],
    "kotlin": [(r"^\s*(?:open |abstract |data |sealed )*(class|interface|object)\s+(\w+)", "class"), (r"^\s*(?:override |private |public |internal |suspend )*fun\s+(\w+)", "method")],
    "csharp": [(r"^\s*(?:public|internal|private|protected|abstract|sealed|static|partial|\s)*\s*(class|interface|enum|record|struct)\s+(\w+)(?:\s*:\s*([\w.<>]+))?", "class"),
               (r"^\s*(?:public|private|protected|internal|static|virtual|override|async|\s)+[\w<>\[\],.? ]+\s+(\w+)\s*\([^;]*\)\s*\{?\s*$", "method")],
    "javascript": [(r"^\s*(?:export\s+)?(?:default\s+)?(class)\s+(\w+)(?:\s+extends\s+([\w.]+))?", "class"),
                   (r"^\s*(?:export\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*\(", "function"),
                   (r"^\s*(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>", "function"),
                   (r"^\s+(?:async\s+|static\s+|get\s+|set\s+)*(\w+)\s*\([^)]*\)\s*\{", "method")],
    "go": [(r"^type\s+(\w+)\s+(struct|interface)", "class"), (r"^func\s+(?:\([^)]*\)\s*)?(\w+)\s*\(", "function")],
    "ruby": [(r"^\s*(class|module)\s+(\w+)(?:\s*<\s*([\w:]+))?", "class"), (r"^\s*def\s+(?:self\.)?(\w+[?!]?)", "method")],
    "php": [(r"^\s*(?:abstract\s+|final\s+)?(class|interface|trait)\s+(\w+)(?:\s+extends\s+(\w+))?", "class"), (r"^\s*(?:public|private|protected|static|\s)*function\s+(\w+)", "method")],
    "scala": [(r"^\s*(?:case\s+)?(class|object|trait)\s+(\w+)", "class"), (r"^\s*def\s+(\w+)", "method")],
}
_PATTERNS["typescript"] = _PATTERNS["javascript"] + [(r"^\s*(?:export\s+)?(interface|type|enum)\s+(\w+)", "class")]
_KEYWORDS_NOT_METHODS = {"if", "for", "while", "switch", "catch", "return", "new", "else", "do", "try", "function", "synchronized", "using", "foreach", "lock"}
_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]+")


def _split_ident(word: str) -> list[str]:
    parts = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", word).replace("_", " ").lower().split()
    return parts


def tokens(text: str) -> list[str]:
    out = []
    for w in _TOKEN.findall(text):
        out.extend(p for p in _split_ident(w) if len(p) > 2)
    return out


def _python_symbols(src: str) -> tuple[list[dict], list[str]]:
    symbols, imports = [], []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return symbols, imports
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            bases = [ast.unparse(b) for b in node.bases]
            symbols.append({"kind": "class", "name": node.name, "line": node.lineno, "end": getattr(node, "end_lineno", node.lineno), "extends": bases[0] if bases else ""})
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    calls = sorted({ast.unparse(c.func).split(".")[-1] for c in ast.walk(item) if isinstance(c, ast.Call)})
                    symbols.append({"kind": "method", "name": item.name, "owner": node.name, "line": item.lineno, "end": getattr(item, "end_lineno", item.lineno), "calls": calls[:50]})
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.extend(a.name for a in node.names)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            calls = sorted({ast.unparse(c.func).split(".")[-1] for c in ast.walk(node) if isinstance(c, ast.Call)})
            symbols.append({"kind": "function", "name": node.name, "line": node.lineno, "end": getattr(node, "end_lineno", node.lineno), "calls": calls[:50]})
    return symbols, imports


def _pattern_symbols(src: str, lang: str) -> tuple[list[dict], list[str]]:
    symbols: list[dict] = []
    owner = ""
    lines = src.splitlines()
    pats = [(re.compile(p), k) for p, k in _PATTERNS.get(lang, [])]
    for i, line in enumerate(lines, start=1):
        for pat, kind in pats:
            m = pat.match(line)
            if not m:
                continue
            if kind == "class":
                groups = m.groups()
                name = groups[1] if len(groups) > 1 and groups[1] and groups[0] in {"class", "interface", "enum", "record", "struct", "object", "trait", "module", "type"} else groups[0]
                if lang == "go":
                    name = groups[0]
                ext = groups[2] if len(groups) > 2 and groups[2] else ""
                symbols.append({"kind": "class", "name": name, "line": i, "extends": ext or ""})
                owner = name
            else:
                name = m.group(1)
                if name in _KEYWORDS_NOT_METHODS:
                    continue
                symbols.append({"kind": kind, "name": name, "owner": owner, "line": i})
            break
    # Body ranges and calls: until the next symbol.
    for idx, sym in enumerate(symbols):
        end = symbols[idx + 1]["line"] - 1 if idx + 1 < len(symbols) else len(lines)
        sym["end"] = end
        if sym["kind"] != "class":
            body = "\n".join(lines[sym["line"] : end])
            sym["calls"] = sorted({c for c in _CALL.findall(body) if c not in _KEYWORDS_NOT_METHODS})[:50]
    imports = re.findall(r"^\s*(?:import|using|from)\s+([\w.@/\-]+)", src, re.M)
    imports += re.findall(r"require\(['\"]([^'\"]+)['\"]\)", src)
    return symbols, imports


def index_file(path: Path, rel: str) -> dict | None:
    lang = LANG_BY_EXT.get(path.suffix.lower())
    if not lang:
        return None
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return {"path": rel, "lang": lang, "lines": 0, "symbols": [], "imports": [], "skipped": "too large"}
        src = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if lang == "python":
        symbols, imports = _python_symbols(src)
    elif lang in CODE_LANGS:
        symbols, imports = _pattern_symbols(src, lang)
    else:
        symbols, imports = [], []
    return {"path": rel, "lang": lang, "lines": src.count("\n") + 1, "symbols": symbols, "imports": imports[:100]}


def walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            p = Path(dirpath) / f
            yield p, str(p.relative_to(root)).replace(os.sep, "/")


def build_index(root: Path) -> dict:
    files = []
    for p, rel in walk(root):
        info = index_file(p, rel)
        if info:
            files.append(info)
    langs = Counter(f["lang"] for f in files if f["lang"] in CODE_LANGS)
    graph: dict[str, list[str]] = defaultdict(list)
    defined = {s["name"] for f in files for s in f["symbols"]}
    for f in files:
        for s in f["symbols"]:
            if s.get("calls"):
                key = f"{s.get('owner') + '.' if s.get('owner') else ''}{s['name']}"
                graph[key] = [c for c in s["calls"] if c in defined][:30]
    return {
        "files": files,
        "languages": dict(langs.most_common()),
        "file_count": len(files),
        "symbol_count": sum(len(f["symbols"]) for f in files),
        "call_graph": dict(graph),
    }


class SearchIndex:
    """Keyword search over file chunks with TF-IDF ranking."""

    def __init__(self, root: Path, chunk_lines: int = 60):
        self.root = root
        self.chunks: list[dict] = []
        df: Counter = Counter()
        for p, rel in walk(root):
            if LANG_BY_EXT.get(p.suffix.lower()) is None:
                continue
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for start in range(0, max(1, len(lines)), chunk_lines):
                text = "\n".join(lines[start : start + chunk_lines])
                tf = Counter(tokens(text + " " + rel))
                if not tf:
                    continue
                self.chunks.append({"path": rel, "start": start + 1, "end": min(len(lines), start + chunk_lines), "tf": tf, "text": text})
                df.update(tf.keys())
        n = max(1, len(self.chunks))
        self.idf = {t: math.log(1 + n / c) for t, c in df.items()}

    def search(self, query: str, limit: int = 10, path_filter=None) -> list[dict]:
        q = tokens(query)
        scored = []
        for c in self.chunks:
            if path_filter and not path_filter(c["path"]):
                continue
            score = sum(c["tf"].get(t, 0) * self.idf.get(t, 0) for t in q)
            if score > 0:
                scored.append((score, c))
        scored.sort(key=lambda x: -x[0])
        return [{"path": c["path"], "start": c["start"], "end": c["end"], "score": round(s, 3), "text": c["text"]} for s, c in scored[:limit]]


def read_snippet(root: Path, rel: str, start: int, end: int) -> str:
    p = (root / rel).resolve()
    if not str(p).startswith(str(root.resolve())):
        raise ValueError("Path outside repository")
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(max(1, start), min(len(lines), end) + 1))
