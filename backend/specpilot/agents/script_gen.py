"""Script generation agent (plan 7.9).

Builds web tests from approved test cases and generated page objects, and API
tests from the Postman collection, in the framework's style. Reuses the
framework's base classes and utilities. Every file passes quality gates
(syntax or compile check, and a dry run when the toolchain is present)
before it can go to a pull request.
"""

from __future__ import annotations

import hashlib
import json
import py_compile
import re
import shutil
import subprocess
import tempfile
from dataclasses import replace
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.layer import AILayer
from ..config import settings
from ..generators.api import api_tests
from ..generators.codegen import _fields, journey_test_file, GenFile, page_object, test_file
from ..generators.scaffold import scaffold
from ..generators.steps import record_steps
from ..framework_builder.network_support import network_files
from ..framework_builder.project import adapt, prepare_profile, project_framework, python_packages, standard_supported
from ..ingestion.code_index import tokens
from ..ingestion.postman import load_collection, load_environment
from ..models import Environment, Document, FrameworkProfile, PageObject, Project, Repository, Script, SuspectedDefect, TestCase
from . import existing, standards_rules
from .framework_analysis import summary
from .triage import assertions, assertions_preserved
from ..jobs import run_process

SYSTEM = """You are a senior test automation engineer. Improve the generated test file so each test performs the steps and checks the expected result of its test case.
Rules:
- Keep the same language, framework, imports style, class and method names, and file structure.
- Use only the page objects, base classes and utilities listed. Do not duplicate utilities.
- Credentials and OTPs come from environment variables or the OTP provider. Never hard-code secrets.
- Keep every existing assertion. Add assertions that check the expected result.
- When coding_rules are given, follow them. They win over the style of the existing code.
- Do not mark tests as skipped unless they were skipped already.
- A test skipped with a reason that starts with "Not verified" may be completed only when you can check its expected result on the screen. Then remove the skip and add an assertion on that exact text or value. Otherwise leave it skipped. "No error is shown" is not a check.
Return only JSON: {"code": "<full file content>"}."""


def own_folder(project: Project) -> Path | None:
    """The automation repository of this project (a clone, or a folder the person chose). None when none was set."""
    path = ((project.settings or {}).get("automation") or {}).get("workspace")
    return Path(path) if path else None


def workspace(project: Project) -> Path:
    chosen = own_folder(project)
    if chosen:
        return chosen
    p = settings.data_dir / "workspaces" / f"project-{project.id}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def active_profile(db: Session, project: Project) -> FrameworkProfile | None:
    return db.scalar(select(FrameworkProfile).where(FrameworkProfile.project_id == project.id).order_by(FrameworkProfile.id.desc()))


def _match_page(feature: str, pages: list[PageObject]) -> PageObject | None:
    if not pages:
        return None
    ft = set(tokens(feature))
    best = max(pages, key=lambda p: len(ft & set(tokens(p.name + " " + p.url))))
    return best


def _page_for_case(case: TestCase, req_refs: dict[str, str], pages: list[PageObject]) -> PageObject | None:
    """Find the explored page a test case belongs to, so its script reuses real locators."""
    if not pages:
        return None
    ref = req_refs.get(case.requirement_key or "", "")
    if ref.startswith("exploration: "):
        url = ref[len("exploration: "):].strip()
        hit = next((p for p in pages if p.url == url), None)
        if hit:
            return hit
    if len(pages) == 1:
        return pages[0]
    words = set(tokens(" ".join(filter(None, [case.feature, case.module, case.title]))))
    scored = sorted(pages, key=lambda p: len(words & set(tokens(p.name + " " + p.url))), reverse=True)
    return scored[0] if words & set(tokens(scored[0].name + " " + scored[0].url)) else None


def ensure_exploration(db: Session, project: Project, ai: AILayer, profile: dict, progress=lambda p, m="": None) -> tuple[list[PageObject], str]:
    """Reuse the saved exploration. Explore once only when no page has been recorded yet."""
    pages = list(db.scalars(select(PageObject).where(PageObject.project_id == project.id)))
    if pages:
        return pages, f"Reused {len(pages)} page(s) from the earlier exploration. The app was not explored again."
    from ..models import Environment
    from . import exploration

    envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
    url = project.app_url or (envs[0].base_url if envs else "")
    ok, why, _ = exploration.is_allowed(url, envs) if url else (False, "No app URL", None)
    if not ok:
        return [], f"No explored pages, so locators are placeholders. To get real locators, add the app URL as a test environment. ({why})"
    progress(5, "No saved exploration yet, exploring the app once")
    exploration.Explorer(db, project, ai, 8, True, False, lambda pct, m="": progress(5 + int(pct * 0.1) if pct >= 0 else pct, m)).run(url, profile)
    pages = list(db.scalars(select(PageObject).where(PageObject.project_id == project.id)))
    return pages, f"Explored the app once and saved {len(pages)} page(s). Later script runs reuse them."


def _reset_workspace_for_standard(root: Path) -> None:
    """A workspace made with the older layout is cleared once, so old and standard files do not mix.

    Installed packages (node_modules, .venv) are kept. A marker file records the layout.
    """
    marker = root / ".autoqa-layout"
    if marker.exists() and marker.read_text().strip() == "standard":
        return
    keep = {"node_modules", ".venv", ".specpilot-base", "target", "build"}
    if not (root / ".specpilot-base").exists():
        for child in root.iterdir():
            if child.name in keep:
                continue
            shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink(missing_ok=True)
    marker.write_text("standard\n")


def syntax_check(path: Path, profile: dict) -> dict:
    """Quick quality gate per file. Returns {ok, tool, message}."""
    lang = profile.get("language")
    suffix = path.suffix
    try:
        if suffix == ".py":
            py_compile.compile(str(path), doraise=True)
            return {"ok": True, "tool": "py_compile", "message": ""}
        if suffix == ".js" and shutil.which("node"):
            r = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True, timeout=60)
            return {"ok": r.returncode == 0, "tool": "node --check", "message": r.stderr[-1500:]}
        if suffix in (".ts", ".java", ".json", ".xml"):
            text = path.read_text(encoding="utf-8")
            if suffix == ".json":
                json.loads(text)
                return {"ok": True, "tool": "json", "message": ""}
            balance = text.count("{") - text.count("}")
            paren = text.count("(") - text.count(")")
            ok = balance == 0 and paren == 0
            return {"ok": ok, "tool": "brace balance", "message": "" if ok else f"Unbalanced braces ({balance}) or parentheses ({paren})"}
    except (py_compile.PyCompileError, ValueError, subprocess.SubprocessError, OSError) as exc:
        return {"ok": False, "tool": suffix, "message": str(exc)[-1500:]}
    _ = lang
    return {"ok": True, "tool": "none", "message": "No checker for this file type"}


GENERIC_CHECK = re.compile(r"role=alert|field-error|user-invalid|SQL\\?\||No validation error|to_have_count\(0\)|toHaveCount\(0\)|(to_be_visible|toBeVisible|isVisible|be\.visible).{0,4}$|body.{0,30}(visible|Visible)", re.I)


def still_unverified(code: str, unverified: dict) -> dict:
    """The cases that still have no check of their expected result after an AI edit."""
    marks = [(m.start(), m.group(1)) for m in re.finditer(r"(?:#|//)\s*(TC-[\w-]+):", code)]
    out = dict(unverified)
    for i, (pos, key) in enumerate(marks):
        if key in out:
            block = code[pos : marks[i + 1][0] if i + 1 < len(marks) else len(code)]
            if any(not GENERIC_CHECK.search(a) for a in assertions(block)):
                out.pop(key)
    return out


def _sha(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def write_text(target: Path, code: str) -> None:
    """Write a file with the line endings it already has."""
    crlf = target.exists() and b"\r\n" in target.read_bytes()[:100_000]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code.replace("\r\n", "\n"), encoding="utf-8", newline="\r\n" if crlf else "\n")


def save_files(db: Session, project: Project, root: Path, files: list[GenFile], profile: dict, guard: bool = False) -> dict:
    """Write generated files next to what is there, without losing anybody's edits.

    A file changed by hand (or by a locator fix) since it was generated stays as it is. When the new version
    differs from the last generated one, it is stored with the script so a person can compare and choose.
    Files that are no longer generated are removed, unless they were edited.
    With ``guard`` the folder belongs to the person: a file that was there before is never overwritten or removed.
    """
    previous: dict[str, Script] = {}
    for s in db.scalars(select(Script).where(Script.project_id == project.id).order_by(Script.id)):
        if s.path in previous:
            db.delete(previous[s.path])  # copies left by older versions
        previous[s.path] = s
    base = root.resolve()
    stats = {"checks": [], "kept": [], "waiting": [], "removed": [], "present": []}
    seen: set[str] = set()
    for f in files:
        target = (root / f.path).resolve()
        if not target.is_relative_to(base) or f.path in seen:
            continue
        seen.add(f.path)
        old = previous.get(f.path)
        disk, new_sha = _read(target), _sha(f.code)
        if guard and not old and target.exists():
            stats["present"].append(f.path)
            continue
        quality = dict(old.quality or {}) if old else {}
        last_sha = quality.get("generated_sha") or (_sha(old.code) if old else "")
        if quality.get("formatted_from") == new_sha and disk is not None and _sha(disk) == last_sha:
            stats["checks"].append(quality.get("syntax") or syntax_check(target, profile))
            old.kind, old.test_case_keys = f.kind, f.cases
            continue  # the same code, only formatted by the repository's own tool
        quality.pop("formatted_from", None)
        edited = disk is not None and _sha(disk) not in (last_sha, new_sha)
        quality.pop("no_longer_generated", None)
        if edited:
            code = disk
            stats["kept"].append(f.path)
            if new_sha != last_sha:
                quality["pending_code"] = f.code
            if quality.get("pending_code") is not None:
                stats["waiting"].append(f.path)
        else:
            code = f.code
            quality.pop("pending_code", None)
            write_text(target, f.code)
        check = syntax_check(target, profile)
        stats["checks"].append(check)
        quality.update({"syntax": check, "generated_sha": new_sha, "edited": edited, "not_verified": still_unverified(code, f.unverified) if edited else f.unverified})
        if old:
            same = old.code == code
            old.kind, old.code, old.test_case_keys, old.quality = f.kind, code, f.cases, quality
            if not same:
                old.status = "draft"  # changed code needs a new review
        else:
            db.add(Script(project_id=project.id, kind=f.kind, path=f.path, code=code, test_case_keys=f.cases, quality=quality, status="draft"))
    for path, old in previous.items():
        if path in seen or old.kind == "changed":
            continue
        target = (root / path).resolve()
        disk = _read(target) if target.is_relative_to(base) else None
        last_sha = (old.quality or {}).get("generated_sha") or _sha(old.code)
        if disk is not None and _sha(disk) != last_sha:
            old.code, old.quality = disk, {**(old.quality or {}), "edited": True, "no_longer_generated": True}
            stats["kept"].append(path)
            continue
        if disk is not None:
            target.unlink(missing_ok=True)
        db.delete(old)
        stats["removed"].append(path)
    db.flush()
    return stats


def save_changes(db: Session, project: Project, root: Path, changes: list, profile: dict) -> list[str]:
    """Write the commented additions to files of the existing repository, and keep the text from before for the review."""
    rows = {s.path: s for s in db.scalars(select(Script).where(Script.project_id == project.id, Script.kind == "changed"))}
    done = []
    for c in changes:
        target, old = root / c.path, rows.pop(c.path, None)
        disk = _read(target)
        if disk is None:
            continue
        quality = dict(old.quality or {}) if old else {}
        if old and _sha(disk) == _sha(c.code):
            old.test_case_keys = c.cases
            continue
        write_text(target, c.code)
        quality.update({"original_code": c.original, "note": c.note, "review": "waiting", "generated_sha": _sha(c.code), "syntax": syntax_check(target, profile)})
        if old:
            old.code, old.quality, old.test_case_keys, old.status = c.code, quality, c.cases, "draft"
        else:
            db.add(Script(project_id=project.id, kind="changed", path=c.path, code=c.code, test_case_keys=c.cases, quality=quality, status="draft"))
        done.append(c.path)
    for path, old in rows.items():
        disk = _read(root / path)
        if disk is not None and _sha(disk) == (old.quality or {}).get("generated_sha"):
            write_text(root / path, old.quality["original_code"])  # the tests no longer need the addition
        db.delete(old)
        done.append(path)
    db.flush()
    return done


def undo_change(db: Session, project: Project, script: Script) -> None:
    """The person did not want this addition. The file goes back to its earlier text, unless it was edited since."""
    target = workspace(project) / script.path
    quality = dict(script.quality or {})
    if _sha(_read(target) or "") != quality.get("generated_sha"):
        raise ValueError("This file was edited after AutoQA Studio changed it, so it was not touched. Remove the marked block by hand.")
    write_text(target, quality["original_code"])
    script.code, script.quality = quality["original_code"], {**quality, "review": "undone"}
    db.flush()


def choose_version(db: Session, project: Project, script: Script, use: str) -> None:
    """A person compared both versions of an edited file and picked one."""
    quality = dict(script.quality or {})
    new = quality.pop("pending_code", None)
    if new is None:
        raise ValueError("This file has no newer version waiting.")
    if use == "new":
        target = (workspace(project) / script.path).resolve()
        if not target.is_relative_to(workspace(project).resolve()):
            raise ValueError("The file is outside the project folder.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new, encoding="utf-8")
        script.code, script.status = new, "draft"
        fp = active_profile(db, project)
        quality.update({"edited": False, "generated_sha": _sha(new), "syntax": syntax_check(target, fp.data if fp else {})})
    script.quality = quality
    db.flush()


EXISTING = {("playwright", "typescript"), ("playwright", "javascript"), ("playwright", "python"), ("playwright", "java"), ("selenium", "typescript"), ("selenium", "javascript"),
            ("selenium", "python"), ("selenium", "java"), ("cypress", "typescript"), ("cypress", "javascript")}


def is_our_framework(root: Path) -> bool:
    """A repository that started from the built-in framework of this app."""
    return (root / "FRAMEWORK_GUIDE.md").exists() and "AutoQA Studio" in (_read(root / "FRAMEWORK_GUIDE.md") or "")


def _needs_network(files: list[GenFile]) -> bool:
    """Generated tests that import the request-wait helper need it beside them."""
    return any("network import" in f.code or "support/network'" in f.code or ".support.Network;" in f.code for f in files if f.kind == "web")


def defect_notes(db: Session, project: Project) -> dict[str, list[str]]:
    """Confirmed issues of the dev repo scan per test case. The test keeps the correct expected result and fails until the fix."""
    out: dict[str, list[str]] = {}
    for d in db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project.id, SuspectedDefect.source == "code_review", SuspectedDefect.status == "confirmed")):
        title = re.sub(r"\s+", " ", d.title)[:160]
        for key in d.test_case_keys or []:
            out.setdefault(key, []).append(f"{d.key} {title}")
    return out


def note_defects(f: GenFile, known: dict[str, list[str]]) -> GenFile:
    def add(m: re.Match) -> str:
        return m.group(0) + "".join(f"{m.group(1)}{m.group(2)} Known issue: {text}. This test fails until it is fixed.\n" for text in known.get(m.group(3), []))

    return replace(f, code=re.sub(r"(?m)^([ \t]+)(//|#) (TC-[\w-]+): .*\n", add, f.code))


def _save_elements(project: Project, files: list[GenFile], pages: list[PageObject], repo: existing.Repo | None) -> None:
    """What each locator variable stands for, so the run report can show its label and its locator."""
    out: dict[str, dict] = {}
    for po in pages:
        cls = (re.search(r"class (\w+)", po.code or "") or ["", ""])[1]
        pc = repo.match(po.name, po.elements) if repo else None
        for f in _fields(po.elements):
            loc = f.get("locator") or {}
            about = {"label": str(f.get("label") or f.get("name") or "")[:120], "locator": f"{loc.get('strategy', 'css')}: {loc.get('value', '')}"[:300]}
            names = {f["ident"], f["snake"], f["snake"].upper()}
            if pc:
                names |= {n for n, key in pc.members.items() if key == existing.element_key(f)}
            for n in names:
                out[f"{pc.name if pc else cls}.{n}"] = about
            css = {"id": f"#{loc.get('value')}", "css": str(loc.get("value")), "name": f"[name=\"{loc.get('value')}\"]", "testid": f"[data-testid=\"{loc.get('value')}\"]"}.get(loc.get("strategy", ""))
            if css:
                out.setdefault(css, {**about, "name": f"{pc.name if pc else cls}.{f['ident']}"})
    project.settings = {**(project.settings or {}), "element_map": out}


def _finish_style(db: Session, project: Project, root: Path, profile: dict) -> str:
    """Run the repository's own formatter on the files we wrote, then remember their final text."""
    rows = [s for s in db.scalars(select(Script).where(Script.project_id == project.id, Script.kind != "changed")) if not (s.quality or {}).get("edited")]
    used = standards_rules.run_formatter(root, [s.path for s in rows if s.path.endswith((".ts", ".js", ".py"))], profile.get("language") or "", run_process)
    for s in rows if used else []:
        text = _read(root / s.path)
        if text is not None and text != s.code:
            s.code, s.quality = text, {**(s.quality or {}), "generated_sha": _sha(text), "formatted_from": (s.quality or {}).get("generated_sha")}
    return used


def dry_run(root: Path, profile: dict) -> dict:
    """Compile or list tests without running them, when the toolchain is installed."""
    lang, tool, build = profile.get("language"), profile.get("tool"), profile.get("build_tool")
    cmd: list[str] | None = None
    if lang == "python" and shutil.which("pytest"):
        cmd = ["pytest", "--collect-only", "-q", "-o", "addopts=", "-p", "no:xdist"]
    elif lang in ("typescript", "javascript") and (root / "node_modules").exists():
        if tool == "playwright":
            cmd = ["npx", "playwright", "test", "--list"]
        elif lang == "typescript":
            cmd = ["npx", "tsc", "--noEmit", "-p", "."]
    elif lang == "java":
        if build == "maven" and shutil.which("mvn") and (root / "pom.xml").exists():
            cmd = ["mvn", "-q", "-B", "test-compile"]
        elif build == "gradle" and shutil.which("gradle"):
            cmd = ["gradle", "-q", "compileTestJava"]
    if not cmd:
        return {"ran": False, "ok": None, "message": "Toolchain or dependencies not installed here. Run the dry run in CI or after 'install'."}
    try:
        r = run_process(cmd, cwd=root, capture_output=True, text=True, timeout=600)
        return {"ran": True, "ok": r.returncode == 0, "command": " ".join(cmd), "message": (r.stdout + r.stderr)[-3000:]}
    except (subprocess.SubprocessError, OSError) as exc:
        return {"ran": True, "ok": False, "command": " ".join(cmd), "message": str(exc)}


def generate(db: Session, project: Project, ai: AILayer, progress=lambda p, m="": None) -> dict:
    fp = active_profile(db, project)
    if not fp or not fp.confirmed:
        raise ValueError("Confirm the framework at gate G3 first")
    profile = dict(fp.data)
    profile["app_type"] = project.app_type
    profile["scaffold"] = fp.source == "wizard"
    profile["login"] = (project.settings or {}).get("login_flow") or {}
    # Buttons such as "Proceed to payment" are only pressed when a test environment allows irreversible actions.
    profile["allow_irreversible"] = any(e.allow_irreversible and e.kind != "production" for e in db.scalars(select(Environment).where(Environment.project_id == project.id)))
    root = workspace(project)
    qa_repo = db.scalar(select(Repository).where(Repository.project_id == project.id, Repository.role == "qa", Repository.status == "indexed"))
    files: list[GenFile] = []
    chosen = own_folder(project)
    web = project.app_type in ("web", "both")
    made_here = bool(chosen) and fp.source == "repo" and is_our_framework(root)
    std = (fp.source == "wizard" or made_here) and web and standard_supported(profile)
    repo: existing.Repo | None = None
    rules = (((project.settings or {}).get("automation") or {}).get("rules") or {}) if chosen else {}
    if std:
        # The same standard framework as the Framework builder. Generated pages and tests plug into it.
        profile = prepare_profile(profile)
        envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
        base = project.app_url or next((e.base_url for e in envs if e.kind != "production" and e.base_url), "")
        if chosen:
            (root / ".autoqa-layout").write_text("standard\n")
        else:
            _reset_workspace_for_standard(root)
        files.extend(project_framework(profile, project.name, base))
    elif fp.source == "wizard":
        files.extend(scaffold(profile, project.name))
    elif qa_repo or chosen:
        # Existing framework. Without a chosen folder, copy it into the workspace so new files sit beside it.
        if not chosen and not (root / ".specpilot-base").exists():
            shutil.copytree(qa_repo.local_path, root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "node_modules", "target", "build"))
            (root / ".specpilot-base").write_text(qa_repo.url)
        if web and (profile.get("tool"), profile.get("language")) in EXISTING:
            own = {x.path: x.code for x in db.scalars(select(Script).where(Script.project_id == project.id))}
            repo = existing.Repo(root, profile, own, rules.get("follow") or {})
            profile = repo.profile
        elif web and chosen:
            raise ValueError(f"The automation repository uses {profile.get('tool') or 'a tool this app does not know'} with {profile.get('language') or 'an unknown language'}. AutoQA Studio can write Playwright, Selenium and Cypress tests in TypeScript, JavaScript, Python and Java.")
    screens: list[tuple] = []
    pages: list[PageObject] = []
    if project.app_type in ("web", "both"):
        pages, note = ensure_exploration(db, project, ai, profile, progress)
        ai.warnings.append(note)
        profile["login"] = (project.settings or {}).get("login_flow") or {}
    for po in pages:
        gen = page_object(po.name, po.url, po.elements, profile, setup=(po.checks or {}).get("setup"))
        po.path, po.code = gen.path, gen.code
        files.append(gen)
        screens.append((gen, po.name, po.url, po.elements, (po.checks or {}).get("setup")))
    cases = [c for c in db.scalars(select(TestCase).where(TestCase.project_id == project.id)) if c.decision in ("Approve", "Modify") or c.status == "Approved"]
    if project.app_type in ("web", "both"):
        if not cases:
            raise ValueError("No approved test cases. Approve test cases at gate G2 first.")
        from ..models import Requirement

        req_refs = {r.key: r.source_ref or "" for r in db.scalars(select(Requirement).where(Requirement.project_id == project.id))}
        journeys = (project.settings or {}).get("journeys") or []
        journey_cases: dict[int, list[TestCase]] = {}
        for c in list(cases):
            m = re.search(r"journey (\d+)$", req_refs.get(c.requirement_key or "", ""))
            if m and 0 < int(m.group(1)) <= len(journeys):
                journey_cases.setdefault(int(m.group(1)) - 1, []).append(c)
        for idx, group in journey_cases.items():
            dicts = [{"key": c.key, "title": c.title, "steps": c.steps, "expected": c.expected} for c in group]
            gen = journey_test_file(f"Full journey {idx + 1}", dicts, journeys[idx], profile)
            gen.kind = "web"
            gen.cases = [c.key for c in group]
            files.append(gen)
        done = {c.key for g in journey_cases.values() for c in g}
        by_feature: dict[str, list[TestCase]] = {}
        page_of: dict[str, PageObject | None] = {}
        for c in cases:
            if c.key in done:
                continue
            po = _page_for_case(c, req_refs, pages)
            name = po.name if po else (c.feature or c.module or "General")
            page_of[name] = po
            by_feature.setdefault(name, []).append(c)
        for i, (feature, group) in enumerate(by_feature.items()):
            progress(15 + int(55 * i / max(1, len(by_feature))), f"Writing tests for {feature}")
            po = page_of.get(feature)
            page = {"name": po.name, "url": po.url, "elements": po.elements, "journey_end": bool((po.checks or {}).get("journey_end"))} if po else {"name": feature, "url": project.app_url or "/", "elements": []}
            if not po:
                files.append(page_object(feature, project.app_url or "/", [], profile))
            dicts = [{"key": c.key, "title": c.title, "test_type": c.test_type, "requirement_key": c.requirement_key, "steps": c.steps, "expected": c.expected, "test_data": c.test_data, "automation_candidate": c.automation_candidate} for c in group]
            gen = test_file(feature, dicts, page, profile)
            if not ai.is_offline("script_generation"):
                context = {
                    "framework": summary(profile),
                    "utilities": [{"name": u["name"], "methods": u["methods"][:15]} for u in profile.get("utilities", [])][:20],
                    "base_classes": [{"name": b["name"], "methods": b["methods"][:15]} for b in profile.get("base_classes", [])][:10],
                    "coding_rules": rules.get("text", "")[:12000],
                    "page_object": po.code if po else "",
                    "test_cases": dicts,
                }
                try:
                    res = ai.complete_json("script_generation", SYSTEM, f"Context:\n{json.dumps(context)[:80000]}\n\nGenerated file {gen.path}:\n{gen.code}", offline=lambda: None)
                    new_code = res.get("code", "") if isinstance(res, dict) else ""
                    ok, missing = assertions_preserved(gen.code, new_code) if new_code else (False, [])
                    if new_code and ok:
                        gen = GenFile(gen.path, new_code, gen.kind, unverified=still_unverified(new_code, gen.unverified))
                    elif new_code:
                        ai.warnings.append(f"AI edit of {gen.path} removed assertions, so the generated version was kept: {missing[:2]}")
                except Exception as exc:  # noqa: BLE001
                    ai.warnings.append(f"AI refinement skipped for {feature}: {exc}")
            gen.kind = "web"
            gen.cases = [c.key for c in group]
            files.append(gen)
    if project.app_type in ("api", "both"):
        coll_doc = db.scalar(select(Document).where(Document.project_id == project.id, Document.role == "postman"))
        env_doc = db.scalar(select(Document).where(Document.project_id == project.id, Document.role == "postman_env"))
        if not coll_doc:
            if project.app_type == "api":
                raise ValueError("Upload the Postman collection for API testing")
        else:
            coll = load_collection(Path(coll_doc.path))
            env = load_environment(Path(env_doc.path)) if env_doc else None
            files.extend(api_tests(coll, env, profile))
            ai.warnings.extend(coll["notes"])
    if std:
        # Framework and project-layer files are ready as built. Generated pages and tests read values through the settings.
        files = [adapt(f, profile) if f.kind in ("page", "web", "api") else f for f in files]
        files += python_packages([f.path for f in files]) if profile.get("language") == "python" else []
    known = defect_notes(db, project)
    reused: dict = {}
    if repo:
        envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
        base = project.app_url or next((e.base_url for e in envs if e.kind != "production" and e.base_url), "")
        files, reused, browser = existing.fit(repo, files, screens, base)
        profile.update(helper_dir=repo.helpers, browser_expr=browser, steps_module=repo.module("steps") if profile.get("language") == "python" else "")
    elif web and not std:
        files += [f for f in network_files(profile) if f.path not in {x.path for x in files}] if _needs_network(files) else []
    files = record_steps(files, profile, reused)
    if repo:
        files = repo.finish(files)
    if known:
        files = [note_defects(f, known) if f.kind in ("web", "api") else f for f in files]
    if std and profile.get("language") == "python":
        files += python_packages([f.path for f in files if f.path.endswith("steps.py")])
        files = list({f.path: f for f in files}.values())
    _save_elements(project, files, pages, repo)
    progress(75, "Running quality gates")
    saved = save_files(db, project, root, files, profile, guard=bool(chosen))
    changed = save_changes(db, project, root, repo.changes if repo else [], profile)
    if repo:
        ai.warnings.extend(repo.notes)
        tool_used = _finish_style(db, project, root, profile)
        if tool_used:
            ai.warnings.append(f"The new files were formatted with {tool_used} from your repository.")
    if changed and repo and repo.changes:
        ai.warnings.append(f"{len(repo.changes)} existing file(s) got new locators or methods in a commented block. They are listed for your review after the run.")
    results = saved["checks"]
    if saved["waiting"]:
        ai.warnings.append(f"{len(saved['waiting'])} file(s) you changed by hand have a newer generated version. Your files were kept. Open the Scripts tab to compare and choose.")
    elif saved["kept"]:
        ai.warnings.append(f"{len(saved['kept'])} file(s) you changed by hand were kept as they are.")
    dr = dry_run(root, profile)
    for s in db.scalars(select(Script).where(Script.project_id == project.id, Script.status == "draft")):
        s.quality = {**(s.quality or {}), "dry_run": {"ran": dr["ran"], "ok": dr["ok"]}}
    failed = [r for r in results if not r["ok"]]
    return {"files": len(files), "workspace": str(root), "syntax_failures": len(failed), "dry_run": dr, "kept": saved["kept"], "waiting": saved["waiting"], "removed": saved["removed"], "changed": changed, "reused": repo.reused if repo else [], "present": saved["present"],
            "not_verified": sum(len(f.unverified) for f in files), "warnings": ai.warnings}


def zip_workspace(project: Project) -> Path:
    root = workspace(project)
    out = settings.data_dir / "exports" / f"project-{project.id}-tests"
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(root, tmp / "tests", ignore=shutil.ignore_patterns("node_modules", "target", "build", ".specpilot-base", ".git", ".venv", ".autoqa", ".autoqa-layout", "test-results", "__pycache__"))
    archive = shutil.make_archive(str(out), "zip", tmp / "tests")
    shutil.rmtree(tmp, ignore_errors=True)
    return Path(archive)


def changed_files(project: Project) -> list[str]:
    root = workspace(project)
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and not re.search(r"(node_modules|target|build|__pycache__|\.specpilot-base|test-results)", str(p)))
