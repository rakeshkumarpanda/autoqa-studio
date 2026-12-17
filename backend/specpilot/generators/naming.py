"""Identifier helpers for generated code."""

from __future__ import annotations

import re

RESERVED = {
    "class", "default", "new", "public", "private", "static", "import", "package", "return", "void", "int", "for", "if", "else", "switch",
    "case", "function", "var", "let", "const", "def", "lambda", "pass", "from", "with", "try", "catch", "finally", "this", "self", "type",
    "interface", "enum", "delete", "in", "is", "not", "and", "or", "global", "yield", "async", "await", "export", "super", "null", "true", "false",
}


def words(text: str) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text or "")
    return [w for w in re.split(r"[^A-Za-z0-9]+", text) if w][:8]


def pascal(text: str, fallback: str = "Item") -> str:
    out = "".join(w[:1].upper() + w[1:].lower() for w in words(text)) or fallback
    return ("X" + out) if out[0].isdigit() else out


def camel(text: str, fallback: str = "item") -> str:
    p = pascal(text, fallback.title())
    out = p[:1].lower() + p[1:]
    return out + "Field" if out in RESERVED else out


def snake(text: str, fallback: str = "item") -> str:
    out = "_".join(w.lower() for w in words(text)) or fallback
    out = ("x_" + out) if out[0].isdigit() else out
    return out + "_field" if out in RESERVED else out


def method_name(text: str, case: str) -> str:
    return snake(text) if case == "snake_case" else camel(text)


def unique(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}{seen[n]}")
        else:
            seen[n] = 1
            out.append(n)
    return out


def js_str(s: str) -> str:
    return "'" + (s or "").replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ") + "'"


def java_str(s: str) -> str:
    return '"' + (s or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def py_str(s: str) -> str:
    return repr(s or "")


def comment_safe(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("*/", "* /")).strip()[:200]
