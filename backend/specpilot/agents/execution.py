"""Execution and stabilization agent (plan 7.10).

Runs the generated tests, repeats the run to find flaky tests, classifies
every failure and fixes only test-side causes. It never changes an expected
result or removes an assertion. A run with open product defects is a correct
result: done means every failure is explained.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from defusedxml import ElementTree as ET
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import runtime
from ..ai.layer import AILayer
from ..audit import record
from ..config import settings
from ..ingestion.postman import load_environment
from ..models import Document, Environment, PageObject, Project, Result, Run, Script, SuspectedDefect, TestAccountRef, TestCase, now
from ..security import mask, mask_known, read_secret
from .exploration import is_allowed
from .script_gen import active_profile, workspace
from .triage import LABELS, TEST_SIDE, assertions_preserved, classify
from ..jobs import run_process

DOCKER_IMAGES = {
    "playwright-typescript": "mcr.microsoft.com/playwright:v1.49.0-noble",
    "playwright-javascript": "mcr.microsoft.com/playwright:v1.49.0-noble",
    "playwright-python": "mcr.microsoft.com/playwright/python:v1.49.0-noble",
    "playwright-java": "mcr.microsoft.com/playwright/java:v1.49.0-noble",
    "cypress-typescript": "cypress/included:13.16.0",
    "cypress-javascript": "cypress/included:13.16.0",
    "selenium-java": "maven:3.9-eclipse-temurin-17",
    "selenium-python": "python:3.12",
    "selenium-typescript": "node:22",
    "selenium-javascript": "node:22",
}


def is_standard(root: Path) -> bool:
    """True when the workspace holds the standard framework (written by script generation)."""
    marker = root / ".autoqa-layout"
    return marker.exists() and marker.read_text().strip() == "standard"


def commands(profile: dict, standard: bool = False) -> tuple[list[str] | None, list[str]]:
    """Return (install command, test command) for the framework."""
    lang, tool, build, runner = profile.get("language"), profile.get("tool"), profile.get("build_tool"), profile.get("runner")
    if standard:
        # The standard framework writes reports/junit.xml, results.json and report.html itself.
        if lang in ("typescript", "javascript"):
            inst = {"yarn": ["yarn", "install"], "pnpm": ["pnpm", "install"]}.get(build, ["npm", "install", "--no-audit", "--no-fund"])
            return inst, {"playwright": ["npx", "playwright", "test"], "cypress": ["npx", "cypress", "run"]}.get(tool, ["npm", "test"])
        if lang == "python":
            inst = ["poetry", "install"] if build == "poetry" else ["pip", "install", "-q", "-r", "requirements.txt"]
            return inst, ["python", "-m", "pytest", "-q"]
        if lang == "java":
            if build == "gradle":
                return None, ["gradle", "test", "--continue"]
            return None, ["mvn", "-B", "-q", "test", "-Dmaven.test.failure.ignore=true"]
    if lang in ("typescript", "javascript"):
        inst = {"yarn": ["yarn", "install"], "pnpm": ["pnpm", "install"]}.get(build, ["npm", "install", "--no-audit", "--no-fund"])
        if tool == "playwright":
            return inst, ["npx", "playwright", "test", "--reporter=junit"]
        if tool == "cypress":
            return inst, ["npx", "cypress", "run"]
        return inst, ["npm", "test"]
    if lang == "python":
        inst = ["poetry", "install"] if build == "poetry" else ["pip", "install", "-q", "-r", "requirements.txt"]
        return inst, ["python", "-m", "pytest", "-q", "--junitxml=test-results/junit.xml"]
    if lang == "java":
        if build == "gradle":
            return None, ["gradle", "test", "--continue"]
        return None, ["mvn", "-B", "-q", "test", "-Dmaven.test.failure.ignore=true"]
    return None, []


def junit_reports(root: Path) -> list[Path]:
    if is_standard(root):
        report = root / "reports" / "junit.xml"
        return [report] if report.exists() else []
    out = []
    for pattern in ("test-results/**/*.xml", "target/surefire-reports/*.xml", "build/test-results/**/*.xml", "results/*.xml"):
        out.extend(root.glob(pattern))
    return out


def parse_junit(paths: list[Path]) -> dict[str, dict]:
    tests: dict[str, dict] = {}
    for p in paths:
        try:
            tree = ET.parse(p)
        except ET.ParseError:
            continue
        for tc in tree.iter("testcase"):
            name = f"{tc.get('classname', '')}::{tc.get('name', '')}".strip(":")
            status, message = "passed", ""
            for tag in ("failure", "error"):
                el = tc.find(tag)
                if el is not None:
                    status = "failed"
                    message = (el.get("message") or "") + "\n" + (el.text or "")
            if tc.find("skipped") is not None:
                status = "skipped"
                message = (tc.find("skipped").get("message") or "")
            sysout = tc.find("system-out")
            if status == "failed" and sysout is not None and sysout.text:
                message += "\n" + sysout.text[-2000:]
            tests[name] = {"status": status, "message": message.strip()[:6000], "time": float(tc.get("time") or 0)}
    return tests


def _env_for_run(db: Session, project: Project, env: Environment | None, run: Run) -> tuple[dict, list[str], str]:
    e = dict(os.environ)
    secrets: list[str] = []
    token = ""
    if env:
        e["BASE_URL"] = env.base_url
        e["SP_OTP_METHOD"] = env.otp_method
        e["SP_OTP_WAIT_SECONDS"] = str(env.otp_wait_seconds)
        acct = db.scalar(select(TestAccountRef).where(TestAccountRef.environment_id == env.id))
        if acct:
            for var, sid in (("SP_USERNAME", acct.username_secret_id), ("SP_PASSWORD", acct.password_secret_id), ("SP_TOTP_SECRET", acct.totp_secret_id)):
                val = read_secret(db, sid)
                if val:
                    e[var] = val
                    secrets.append(val)
        from ..payments import CARD_ENV, card_for_env

        for part, var in CARD_ENV.items():
            val = card_for_env(db, env.id).get(part, "")
            if val:
                e[var] = val
                secrets.append(val)
        token = runtime.new_run_token(project.id, env.name, env.otp_wait_seconds)
        e["SPECPILOT_URL"] = settings.public_url
        e["SPECPILOT_RUN_TOKEN"] = token
    env_doc = db.scalar(select(Document).where(Document.project_id == project.id, Document.role == "postman_env"))
    if env_doc:
        from ..generators.api import env_var

        pm = load_environment(Path(env_doc.path))
        for k, v in pm["values"].items():
            e[env_var(k)] = str(v)
            if k in pm["secrets"] and v:
                secrets.append(str(v))
    e["CI"] = "1"
    e["HEADLESS"] = "1"
    # Standard frameworks read TEST_USERNAME and TEST_PASSWORD. The app repeats the run itself to find flaky tests.
    for old, new in (("SP_USERNAME", "TEST_USERNAME"), ("SP_PASSWORD", "TEST_PASSWORD")):
        if e.get(old):
            e[new] = e[old]
    e["RETRIES"] = "0"
    if env:
        e["ENV"] = env.kind if env.kind in ("dev", "qa", "staging") else "qa"
    if settings.browser_path:
        e["PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"] = settings.browser_path
        e["BROWSER_EXECUTABLE_PATH"] = settings.browser_path
    _ = run
    return e, secrets, token


def _exec(cmd: list[str], root: Path, env: dict, docker_image: str | None, timeout: int = 3600) -> tuple[int, str]:
    if docker_image and shutil.which("docker"):
        env_args: list[str] = []
        for k, v in env.items():
            if k.startswith(("SP_", "PM_", "BASE_URL", "SPECPILOT_", "CI", "HEADLESS", "TEST_USERNAME", "TEST_PASSWORD", "RETRIES", "ENV")):
                env_args += ["-e", k]
        full = ["docker", "run", "--rm", "--network", "host", "-v", f"{root}:/work", "-w", "/work", *env_args, docker_image, *cmd]
    else:
        full = cmd
    try:
        r = run_process(full, cwd=root, env=env, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + "\n" + r.stderr)
    except FileNotFoundError as exc:
        return 127, f"Command not found: {exc}"
    except subprocess.TimeoutExpired:
        return 124, "Run timed out"


def execute(db: Session, project: Project, run: Run, ai: AILayer, install: bool = False, use_docker: bool = False, unattended: bool = False, progress=lambda p, m="": None) -> dict:
    fp = active_profile(db, project)
    if not fp or not fp.confirmed:
        raise ValueError("Confirm the framework at gate G3 first")
    profile = fp.data
    root = workspace(project)
    if not any(root.iterdir()):
        raise ValueError("Generate scripts first")
    env = db.get(Environment, run.environment_id) if run.environment_id else None
    if env:
        ok, why, _ = is_allowed(env.base_url, [env])
        if not ok:
            raise PermissionError(why)
    elif project.app_url:
        envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
        ok, why, env = is_allowed(project.app_url, envs)
        if not ok:
            raise PermissionError(why)
    install_cmd, test_cmd = commands(profile, is_standard(root))
    if not test_cmd:
        raise ValueError("No test command for this framework")
    env_vars, secrets, token = _env_for_run(db, project, env, run)
    image = DOCKER_IMAGES.get(f"{profile.get('tool')}-{profile.get('language')}") if use_docker else None
    run.command = " ".join(test_cmd) + (f" (docker {image})" if image else "")
    run.status = "running"
    db.commit()
    log_parts: list[str] = []
    try:
        if install and install_cmd:
            progress(5, "Installing dependencies")
            code, out = _exec(install_cmd, root, env_vars, image, timeout=1800)
            log_parts.append(f"$ {' '.join(install_cmd)}\n{out[-6000:]}")
            if profile.get("tool") == "playwright" and profile.get("language") in ("typescript", "javascript") and not settings.browser_path:
                _exec(["npx", "playwright", "install", "chromium"], root, env_vars, image, timeout=1800)
        attempts: dict[str, list[dict]] = defaultdict(list)
        for i in range(max(1, run.reruns)):
            progress(10 + int(70 * i / max(1, run.reruns)), f"Run {i + 1} of {run.reruns}")
            for old in junit_reports(root):
                old.unlink(missing_ok=True)
            code, out = _exec(test_cmd, root, env_vars, image)
            log_parts.append(f"$ {' '.join(test_cmd)}  (attempt {i + 1}, exit {code})\n{out[-8000:]}")
            parsed = parse_junit(junit_reports(root))
            if not parsed:
                attempts["(suite)"].append({"status": "failed", "message": out[-4000:]})
                if code in (124, 127):
                    break
                continue
            for name, res in parsed.items():
                attempts[name].append(res)
        progress(85, "Classifying failures")
        summary = classify_and_store(db, project, run, attempts, secrets, unattended, ai)
    finally:
        if token:
            runtime.revoke_run_token(token)
    log = "\n\n".join(log_parts)
    run.log = mask(mask_known(log, secrets))[-200000:]
    run.summary = summary
    run.status = "done"
    run.finished_at = now()
    record(db, "run_finished", project.id, actor="agent", run_id=run.id, **{k: v for k, v in summary.items() if isinstance(v, int)})
    db.flush()
    return summary


def classify_and_store(db: Session, project: Project, run: Run, attempts: dict[str, list[dict]], secrets: list[str], unattended: bool, ai: AILayer) -> dict:
    counts: dict[str, int] = defaultdict(int)
    classes: dict[str, int] = defaultdict(int)
    for name, tries in attempts.items():
        outcomes = [t["status"] for t in tries]
        message = mask(mask_known("\n---\n".join(t["message"] for t in tries if t["status"] == "failed")[:8000], secrets))
        if all(o == "skipped" for o in outcomes):
            status, cls, reason = "skipped", "", (tries[0]["message"] or "Skipped")
        elif all(o == "passed" for o in outcomes):
            status, cls, reason = "passed", "", ""
        else:
            cls, reason = classify(message, outcomes, unattended)
            status = {"flaky": "flaky", "blocked": "blocked", "needs_human": "needs_human"}.get(cls, "failed")
            classes[cls] += 1
        counts[status] += 1
        res = Result(run_id=run.id, test_name=name[:500], status=status, attempts=[{"status": t["status"], "time": t.get("time", 0)} for t in tries], classification=cls, reason=reason, message=message)
        db.add(res)
        db.flush()
        if cls == "product_defect":
            _draft_bug(db, project, run, res)
        elif cls == "locator_issue":
            _try_locator_fix(db, project, res, ai)
        elif cls in TEST_SIDE:
            res.fix_note = "Test-side issue. Fix the script or data, then re-run. Expected results and assertions must not change without approval."
    total = sum(counts.values())
    explained = all(c != "" for c in classes)
    summary = {
        "total": total, "passed": counts["passed"], "failed": counts["failed"], "flaky": counts["flaky"], "blocked": counts["blocked"],
        "needs_human": counts["needs_human"], "skipped": counts["skipped"], "classes": {LABELS.get(k, k): v for k, v in classes.items()},
        "every_failure_explained": explained, "reruns": run.reruns,
    }
    return summary


def _draft_bug(db: Session, project: Project, run: Run, res: Result) -> None:
    key_tc = re.search(r"(TC-\d{3,})", res.test_name)
    steps = ""
    if key_tc:
        tc = db.scalar(select(TestCase).where(TestCase.project_id == project.id, TestCase.key == key_tc.group(1)))
        if tc:
            steps = "\n".join(f"{i}. {s.get('action', '')} (expected: {s.get('expected', '')})" for i, s in enumerate(tc.steps, start=1))
            steps += f"\nExpected result: {tc.expected}"
    n = len(list(db.scalars(select(SuspectedDefect.id).where(SuspectedDefect.project_id == project.id)))) + 1
    db.add(SuspectedDefect(
        project_id=project.id, key=f"SD-{n:04d}", title=f"Run {run.id}: {res.test_name.split('::')[-1][:200]}", category="Execution failure",
        file=res.test_name[:500], rule_ref=key_tc.group(1) if key_tc else "", evidence=f"Steps to reproduce:\n{steps}\n\nFailure:\n{res.message[:3000]}",
        severity="High", confidence=0.6, source="execution",
    ))


def _try_locator_fix(db: Session, project: Project, res: Result, ai: AILayer) -> None:
    """Locator fixes touch page objects only. Assertions are guarded."""
    root = workspace(project)
    pages = list(db.scalars(select(PageObject).where(PageObject.project_id == project.id)))
    if ai.is_offline("failure_triage") or not pages:
        res.fix_note = "Locator issue. Re-run exploration for the page to refresh locators, then re-run the test."
        return
    page_files = {p.path: (root / p.path) for p in pages if (root / p.path).exists()}
    context = {path: f.read_text(encoding="utf-8")[:20000] for path, f in list(page_files.items())[:5]}
    try:
        fix = ai.complete_json(
            "failure_triage",
            "You fix broken locators in page objects only. Never edit test files, expected results or assertions. Return JSON {\"path\": str, \"code\": str, \"note\": str} or {} if unsure.",
            f"Failure:\n{res.message[:4000]}\n\nPage objects:\n{json.dumps(context)[:60000]}",
            offline=lambda: {},
        )
    except Exception as exc:  # noqa: BLE001
        res.fix_note = f"Locator fix not attempted: {exc}"
        return
    path, code = (fix or {}).get("path"), (fix or {}).get("code")
    if not path or path not in page_files or not code:
        res.fix_note = "Locator issue. No confident fix found. Re-run exploration for the page."
        return
    old = page_files[path].read_text(encoding="utf-8")
    ok, missing = assertions_preserved(old, code)
    if not ok:
        res.fix_note = f"Rejected AI fix: it would change assertions {missing[:2]}"
        return
    page_files[path].write_text(code, encoding="utf-8")
    script = db.scalar(select(Script).where(Script.project_id == project.id, Script.path == path))
    if script:
        script.code = code
    res.fixed = True
    res.fix_note = f"Locator fixed in {path}: {(fix or {}).get('note', '')}. Re-run to confirm."
    record(db, "locator_fixed", project.id, actor="agent", path=path, test=res.test_name)


def host_of(url: str) -> str:
    return urlparse(url).hostname or ""
