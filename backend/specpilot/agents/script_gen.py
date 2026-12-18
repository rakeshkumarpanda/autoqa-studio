"""Script generation agent (plan 7.9).

Builds web tests from approved test cases and generated page objects, and API
tests from the Postman collection, in the framework's style. Reuses the
framework's base classes and utilities. Every file passes quality gates
(syntax or compile check, and a dry run when the toolchain is present)
before it can go to a pull request.
"""

from __future__ import annotations

import json
import py_compile
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.layer import AILayer
from ..config import settings
from ..generators.api import api_tests
from ..generators.codegen import journey_test_file, GenFile, page_object, test_file
from ..generators.scaffold import scaffold
from ..framework_builder.project import adapt, prepare_profile, project_framework, python_packages, standard_supported
from ..ingestion.code_index import tokens
from ..ingestion.postman import load_collection, load_environment
from ..models import Environment, Document, FrameworkProfile, PageObject, Project, Repository, Script, TestCase
from .framework_analysis import summary
from .triage import assertions_preserved
from ..jobs import run_process

SYSTEM = """You are a senior test automation engineer. Improve the generated test file so each test performs the steps and checks the expected result of its test case.
Rules:
- Keep the same language, framework, imports style, class and method names, and file structure.
- Use only the page objects, base classes and utilities listed. Do not duplicate utilities.
- Credentials and OTPs come from environment variables or the OTP provider. Never hard-code secrets.
- Keep every existing assertion. Add assertions that check the expected result.
- Do not mark tests as skipped unless they were skipped already.
Return only JSON: {"code": "<full file content>"}."""


def workspace(project: Project) -> Path:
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
    std = fp.source == "wizard" and project.app_type in ("web", "both") and standard_supported(profile)
    if std:
        # The same standard framework as the Framework builder. Generated pages and tests plug into it.
        profile = prepare_profile(profile)
        envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
        base = project.app_url or next((e.base_url for e in envs if e.kind != "production" and e.base_url), "")
        _reset_workspace_for_standard(root)
        files.extend(project_framework(profile, project.name, base))
    elif fp.source == "wizard":
        files.extend(scaffold(profile, project.name))
    elif qa_repo:
        # Existing framework: copy it into the workspace so new files sit beside it.
        if not (root / ".specpilot-base").exists():
            shutil.copytree(qa_repo.local_path, root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "node_modules", "target", "build"))
            (root / ".specpilot-base").write_text(qa_repo.url)
    pages: list[PageObject] = []
    if project.app_type in ("web", "both"):
        pages, note = ensure_exploration(db, project, ai, profile, progress)
        ai.warnings.append(note)
        profile["login"] = (project.settings or {}).get("login_flow") or {}
    for po in pages:
        gen = page_object(po.name, po.url, po.elements, profile, setup=(po.checks or {}).get("setup"))
        po.path, po.code = gen.path, gen.code
        files.append(gen)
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
                    "page_object": po.code if po else "",
                    "test_cases": dicts,
                }
                try:
                    res = ai.complete_json("script_generation", SYSTEM, f"Context:\n{json.dumps(context)[:80000]}\n\nGenerated file {gen.path}:\n{gen.code}", offline=lambda: None)
                    new_code = res.get("code", "") if isinstance(res, dict) else ""
                    ok, missing = assertions_preserved(gen.code, new_code) if new_code else (False, [])
                    if new_code and ok:
                        gen = GenFile(gen.path, new_code, gen.kind)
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
    if std:
        # Framework and project-layer files are ready as built. Generated pages and tests read values through the settings.
        files = [adapt(f, profile) if f.kind in ("page", "web", "api") else f for f in files]
        files += python_packages([f.path for f in files]) if profile.get("language") == "python" else []
    progress(75, "Running quality gates")
    # Write files and run quality gates.
    for old in db.scalars(select(Script).where(Script.project_id == project.id, Script.status == "draft")):
        db.delete(old)
    db.flush()
    results = []
    for f in files:
        target = (root / f.path).resolve()
        if not str(target).startswith(str(root.resolve())):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f.code, encoding="utf-8")
        check = syntax_check(target, profile)
        results.append(check)
        db.add(Script(project_id=project.id, kind=f.kind, path=f.path, code=f.code, test_case_keys=f.cases, quality={"syntax": check}, status="draft"))
    db.flush()
    dr = dry_run(root, profile)
    for s in db.scalars(select(Script).where(Script.project_id == project.id, Script.status == "draft")):
        s.quality = {**s.quality, "dry_run": {"ran": dr["ran"], "ok": dr["ok"]}}
    failed = [r for r in results if not r["ok"]]
    return {"files": len(files), "workspace": str(root), "syntax_failures": len(failed), "dry_run": dr, "warnings": ai.warnings}


def zip_workspace(project: Project) -> Path:
    root = workspace(project)
    out = settings.data_dir / "exports" / f"project-{project.id}-tests"
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(root, tmp / "tests", ignore=shutil.ignore_patterns("node_modules", "target", "build", ".specpilot-base", "test-results", "__pycache__"))
    archive = shutil.make_archive(str(out), "zip", tmp / "tests")
    shutil.rmtree(tmp, ignore_errors=True)
    return Path(archive)


def changed_files(project: Project) -> list[str]:
    root = workspace(project)
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and not re.search(r"(node_modules|target|build|__pycache__|\.specpilot-base|test-results)", str(p)))
