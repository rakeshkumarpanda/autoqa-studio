"""Custom framework: the user describes the structure they want, and the AI adapts the standard framework.

The standard framework is always the starting point, so the result keeps the parts that make it work
(config, browser factory, actions, utilities, report, CI). The AI returns a list of changes, never a
whole project, and every change is checked before it is used:

1. Paths must stay inside the project. Absolute paths and ".." are refused.
2. Python files must parse. JSON files must load. JavaScript and TypeScript files must not be empty.
3. Secrets never appear in files: a change with a password-like value is refused.

A change that fails a check is skipped with a note. If no AI model is connected, or the AI answer
cannot be used at all, the standard framework is returned with a clear note, so the user always gets
a working project.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from .builder import BuildOptions, build, stack_label

MAX_INSTRUCTIONS = 8000
MAX_FILE_CHARS = 60_000
MAX_CHANGES = 120
KEY_FILES = ("README.md", "STANDARDS.md", "package.json", "requirements.txt", "pyproject.toml", "pom.xml", "build.gradle")

SYSTEM = """You are a senior test automation architect. You adapt an existing, working UI test automation framework
to the structure a team asks for. Keep what makes it work: the config, the browser factory, the action layer,
the utilities, the reporting and the CI files. Follow widely used industry conventions for the tool and language.
Keep it simple and readable. Never add secrets, passwords or tokens to files: secrets come from .env or CI secrets.
Never add fixed sleeps. Answer with JSON only."""

PROMPT = """Stack: {stack}
Project name: {project}

The current framework has these files:
{tree}

Key files:
{key_files}

The team describes the structure they want:
<<<
{instructions}
>>>

Return JSON with this shape:
{{
  "summary": "two or three sentences on what you changed and why",
  "move": [{{"from": "old/path/or/folder", "to": "new/path/or/folder"}}],
  "write": [{{"path": "path/of/file", "content": "the full file content"}}],
  "delete": ["path/of/file/or/folder"]
}}
Rules: paths are relative to the project root and use forward slashes. "write" creates a file or replaces it
with the full new content. When you move a file that other files import, also write the updated importing files.
Only include what changes. If the request is unclear or unsafe, change nothing and explain in "summary"."""

_SECRET = re.compile(r"(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*['\"][^'\"\s]{6,}['\"]", re.I)


@dataclass
class CustomResult:
    files: dict[str, str]
    summary: str = ""
    notes: list[str] = field(default_factory=list)
    used_ai: bool = False


def _safe_path(path: Any) -> str | None:
    if not isinstance(path, str):
        return None
    clean = path.strip().replace("\\", "/")
    while clean.startswith("./"):
        clean = clean[2:]
    if not clean or clean.startswith("/") or re.match(r"^[A-Za-z]:", clean):
        return None
    parts = PurePosixPath(clean).parts
    if any(p in ("..", "") for p in parts) or ".git" in parts:
        return None
    return "/".join(parts)


def check_file(path: str, content: str) -> str | None:
    """Returns why a file is not usable, or None when it is fine."""
    if not isinstance(content, str):
        return "the content is not text"
    if len(content) > MAX_FILE_CHARS:
        return "the file is too large"
    if _SECRET.search(content):
        return "it contains what looks like a password or token"
    suffix = PurePosixPath(path).suffix.lower()
    try:
        if suffix == ".py":
            ast.parse(content, filename=path)
        elif suffix == ".json":
            json.loads(content)
    except (SyntaxError, ValueError) as exc:
        return f"it does not parse ({exc.__class__.__name__}: {str(exc)[:120]})"
    if suffix in (".ts", ".js", ".java", ".py") and not content.strip():
        return "the file is empty"
    return None


def _tree(files: dict[str, str]) -> str:
    return "\n".join(sorted(files))


def _key_files(files: dict[str, str]) -> str:
    out = []
    for path in sorted(files):
        name = PurePosixPath(path).name
        if name in KEY_FILES or "/pages/" in path and "base" in name.lower():
            out.append(f"--- {path}\n{files[path][:6000]}")
    return "\n\n".join(out)[:40_000]


def apply_changes(files: dict[str, str], plan: Any) -> tuple[dict[str, str], list[str]]:
    """Applies the AI's moves, writes and deletes to a copy of the files. Unsafe or broken changes are skipped."""
    out = dict(files)
    notes: list[str] = []
    if not isinstance(plan, dict):
        return out, ["The AI answer had no changes, so the standard framework was kept."]
    count = 0
    for item in plan.get("move") or []:
        count += 1
        if count > MAX_CHANGES or not isinstance(item, dict):
            continue
        src, dst = _safe_path(item.get("from")), _safe_path(item.get("to"))
        if not src or not dst:
            notes.append(f"Skipped a move with an unsafe path: {item.get('from')} to {item.get('to')}.")
            continue
        moved = False
        for path in list(out):
            if path == src or path.startswith(src.rstrip("/") + "/"):
                target = dst + path[len(src):]
                out[target] = out.pop(path)
                moved = True
        if not moved:
            notes.append(f"Skipped moving {src}: there is no such file or folder.")
    for item in plan.get("write") or []:
        count += 1
        if count > MAX_CHANGES or not isinstance(item, dict):
            continue
        path = _safe_path(item.get("path"))
        content = item.get("content")
        if not path:
            notes.append(f"Skipped a file with an unsafe path: {item.get('path')}.")
            continue
        problem = check_file(path, content)
        if problem:
            notes.append(f"Kept the standard version of {path}, because {problem}." if path in out
                         else f"Did not add {path}, because {problem}.")
            continue
        out[path] = content if content.endswith("\n") else content + "\n"
    for raw in plan.get("delete") or []:
        count += 1
        path = _safe_path(raw)
        if count > MAX_CHANGES or not path:
            continue
        for existing in list(out):
            if existing == path or existing.startswith(path.rstrip("/") + "/"):
                del out[existing]
    if count > MAX_CHANGES:
        notes.append(f"The AI suggested more than {MAX_CHANGES} changes. Only the first {MAX_CHANGES} were considered.")
    if not any(PurePosixPath(p).name in ("README.md",) for p in out):
        notes.append("The README was removed by the AI, so the standard README was put back.")
        out["README.md"] = files.get("README.md", "")
    return out, notes


def build_custom(options: BuildOptions | dict, instructions: str, ai, progress=None) -> CustomResult:
    """Adapts the standard framework to the user's description. Never raises for AI problems."""
    o = options if isinstance(options, BuildOptions) else BuildOptions(**options)
    o = o.normalised()
    standard = {f.path: f.code for f in build(o)}
    text = (instructions or "").strip()[:MAX_INSTRUCTIONS]
    if not text:
        return CustomResult(standard, "No description was given, so this is the standard framework.")
    if progress:
        progress(15, "Reading your description")

    def offline() -> dict:
        return {"summary": "", "offline": True}

    try:
        if ai.is_offline("framework_design"):
            return CustomResult(standard, "No AI model is connected, so this is the standard framework.",
                                ["Connect an AI model in AI settings to shape the framework from your description."])
        if progress:
            progress(35, "Asking the AI to adapt the standard framework")
        plan = ai.complete_json(
            "framework_design", SYSTEM,
            PROMPT.format(stack=stack_label(o), project=o.project_name, tree=_tree(standard),
                          key_files=_key_files(standard), instructions=text),
            offline, max_tokens=32000)
    except Exception as exc:  # noqa: BLE001 - a broken AI answer must still give the user a working project
        if exc.__class__.__name__ in ("JobCancelled", "ConfirmationRequired", "BudgetExceeded"):
            raise
        return CustomResult(standard, "The AI could not adapt the framework, so this is the standard framework.",
                            [f"AI problem: {str(exc)[:300]}"])
    if progress:
        progress(80, "Checking every changed file")
    files, notes = apply_changes(standard, plan)
    summary = str(plan.get("summary", "")).strip()[:2000] if isinstance(plan, dict) else ""
    return CustomResult(files, summary or "The framework was adapted to your description.", notes, used_ai=True)
