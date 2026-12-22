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
from ..generators.codegen import NOT_VERIFIED
from ..ingestion.postman import load_collection, load_environment
from ..models import Document, Environment, PageObject, Project, Result, Run, Script, TestAccountRef, TestCase, now
from ..security import mask, mask_known, read_secret
from .exploration import is_allowed
from .defects import Register, case_key, test_key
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
        if report.exists():
            return [report]
        # A repeat of chosen Java tests runs outside the TestNG suite file, so only the build tool writes a report.
        return [*root.glob("target/surefire-reports/TEST-*.xml"), *root.glob("build/test-results/test/TEST-*.xml")]
    out = []
    for pattern in ("test-results/**/*.xml", "target/surefire-reports/*.xml", "build/test-results/**/*.xml", "results/*.xml"):
        out.extend(root.glob(pattern))
    return out


def clear_reports(root: Path) -> None:
    """Remove the reports of an earlier run, so old results are never read again."""
    if is_standard(root):
        (root / "reports" / "junit.xml").unlink(missing_ok=True)
    for old in junit_reports(root):
        old.unlink(missing_ok=True)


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
    coll_doc = db.scalar(select(Document).where(Document.project_id == project.id, Document.role == "postman"))
    if env_doc or coll_doc:
        from ..generators.api import env_var

        # Values written into the collection first, then the Postman environment, which wins.
        for doc, load in ((coll_doc, load_collection), (env_doc, load_environment)):
            if not doc:
                continue
            pm = load(Path(doc.path))
            for k, v in (pm.get("values") or pm.get("variables") or {}).items():
                if v in ("", None):
                    continue
                e[env_var(k)] = str(v)
                if k in pm["secrets"]:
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


def rerun_command(profile: dict, standard: bool, test_cmd: list[str], failing: list[str], scripts: list[Script]) -> list[str]:
    """The command that repeats only these tests. Falls back to the whole suite when a test cannot be selected."""
    lang, tool, runner = profile.get("language"), profile.get("tool"), profile.get("runner")
    if lang == "python":
        return [*test_cmd, "--lf", "--lfnf=none"]
    titles = [n.split("::")[-1] for n in failing]
    keys = [case_key(t) for t in titles]
    if lang in ("typescript", "javascript"):
        if tool == "playwright":
            return [*test_cmd, "--last-failed"]
        if tool == "cypress":
            specs = sorted({s.path for s in scripts for k in keys if k and k in (s.test_case_keys or [])})
            return [*test_cmd, "--spec", ",".join(specs)] if specs and all(keys) else test_cmd
        pattern = "|".join(f"{k}(?!\\d)" if k else re.escape(t.strip()) for k, t in zip(keys, titles))
        if len(pattern) > 20000:
            return test_cmd
        return ["npx", "jest", *test_cmd[2:], "-t", pattern] if runner == "jest" else ["npx", "mocha", "--grep", pattern]
    if lang == "java":
        methods = java_methods(titles, scripts)
        if not methods:
            return test_cmd
        if profile.get("build_tool") == "gradle":
            return [*test_cmd, *[x for cls, names in methods.items() for n in names for x in ("--tests", f"{cls}.{n}")]]
        return [*test_cmd, "-Dtest=" + ",".join(f"{cls}#{'+'.join(names)}" for cls, names in methods.items()), "-Dsurefire.failIfNoSpecifiedTests=false"]
    return test_cmd


def java_methods(titles: list[str], scripts: list[Script]) -> dict[str, list[str]] | None:
    """Class and method for each test title, read from the generated code. None when one is not found."""
    out: dict[str, list[str]] = defaultdict(list)
    for title in titles:
        want, hit = case_key(title), None
        for s in scripts:
            if s.kind not in ("web", "api") or not s.path.endswith(".java"):
                continue
            pkg = re.search(r"^package ([\w.]+);", s.code, re.M)
            for m in re.finditer(r"public void (\w+)\(\)", s.code):
                name = m.group(1)
                if name == title.strip().removesuffix("()") or (want and case_key(name) == want):
                    hit = (f"{pkg.group(1)}." if pkg else "") + Path(s.path).stem, name
                    break
            if hit:
                break
        if not hit:
            return None
        if hit[1] not in out[hit[0]]:
            out[hit[0]].append(hit[1])
    return out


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
    if use_docker and not shutil.which("docker"):
        raise ValueError("Docker is not installed on this computer. Install and start Docker, or untick Run inside Docker.")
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
        scripts = list(db.scalars(select(Script).where(Script.project_id == project.id)))
        total_runs = max(1, run.reruns)
        for i in range(total_runs):
            # The first run is the whole suite. Later runs repeat only the tests that have failed every time so far.
            failing = [n for n, tries in attempts.items() if all(t["status"] == "failed" for t in tries)]
            if i and not failing:
                break
            cmd = rerun_command(profile, is_standard(root), test_cmd, failing, scripts) if i else test_cmd
            progress(10 + int(70 * i / total_runs), f"Run {i + 1} of up to {total_runs}" + (f": repeating {len(failing)} failed test(s)" if i else ""))
            clear_reports(root)
            code, out = _exec(cmd, root, env_vars, image)
            log_parts.append(f"$ {' '.join(cmd)[:2000]}  (attempt {i + 1}, exit {code})\n{out[-8000:]}")
            parsed = parse_junit(junit_reports(root))
            if not parsed:
                if not i:
                    # Nothing ran. Repeating it gives the same answer.
                    attempts["(suite)"].append({"status": "failed", "message": f"The test tool stopped before it ran any test (exit code {code}).\n{out[-4000:]}"})
                break
            by_case = {test_key(n): n for n in failing}
            for name, res in parsed.items():
                known = name if not i or name in failing else by_case.get(test_key(name))
                if known:
                    attempts[known].append(res)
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
    """Save one result per test and give every failure a class and a reason."""
    counts: dict[str, int] = defaultdict(int)
    classes: dict[str, int] = defaultdict(int)
    # Test cases whose script has no check that can prove the expected result.
    unverified: dict[str, str] = {}
    titles = {c.key: c.title for c in db.scalars(select(TestCase).where(TestCase.project_id == project.id))}
    for s in db.scalars(select(Script).where(Script.project_id == project.id)):
        unverified.update((s.quality or {}).get("not_verified") or {})
    ran = "(suite)" not in attempts
    if ran:
        reported = {case_key(n) for n in attempts}
        for key, why in unverified.items():
            if key not in reported:  # some tools leave skipped tests out of the report
                attempts[f"{key} {titles.get(key, '')}".strip()].append({"status": "skipped", "message": NOT_VERIFIED + why})
    book = Register(db, project, "execution", f"Run {run.id}")
    passed_keys: set[str] = set()
    for name, tries in attempts.items():
        outcomes = [t["status"] for t in tries]
        message = mask(mask_known("\n---\n".join(t["message"] for t in tries if t["status"] == "failed")[:8000], secrets))
        why = unverified.get(case_key(name), "")
        if why and all(o in ("skipped", "passed") for o in outcomes) or (outcomes and all(o == "skipped" for o in outcomes) and str(tries[0].get("message", "")).startswith(NOT_VERIFIED)):
            status, cls, reason = "not_verified", "", (NOT_VERIFIED + why if why else tries[0]["message"])[:1000]
        elif all(o == "skipped" for o in outcomes):
            status, cls, reason = "skipped", "", (tries[0]["message"] or "Skipped")
        elif all(o == "passed" for o in outcomes):
            status, cls, reason = "passed", "", ""
            passed_keys.add(test_key(name))
        else:
            cls, reason = classify(message, outcomes, unattended)
            status = {"flaky": "flaky", "blocked": "blocked", "needs_human": "needs_human"}.get(cls, "failed")
            classes[cls] += 1
        counts[status] += 1
        res = Result(run_id=run.id, test_name=name[:500], status=status, attempts=[{"status": t["status"], "time": t.get("time", 0)} for t in tries], classification=cls, reason=reason, message=message)
        db.add(res)
        db.flush()
        if cls == "product_defect":
            _draft_bug(db, project, run, res, book)
        elif cls == "locator_issue":
            _try_locator_fix(db, project, res, ai)
        elif cls in TEST_SIDE:
            res.fix_note = "Test-side issue. Fix the script or data, then re-run. Expected results and assertions must not change without approval."
    total = sum(counts.values())
    # A defect found by an earlier run is fixed when its test now passes.
    open_keys = {d.match_key for d in book.rows if d.id in book.touched}
    for d in list(book.rows):
        key = d.match_key or f"test:{test_key(d.rule_ref or d.file)}"
        if key.startswith("test:") and key[5:] in passed_keys and key not in open_keys:
            book.fixed(d)
    db.flush()
    explained = ran and not classes.get("needs_human")
    summary = {
        "total": total, "passed": counts["passed"], "failed": counts["failed"], "flaky": counts["flaky"], "blocked": counts["blocked"],
        "needs_human": counts["needs_human"], "skipped": counts["skipped"], "not_verified": counts["not_verified"], "tests_ran": ran, "classes": {LABELS.get(k, k): v for k, v in classes.items()},
        "every_failure_explained": explained, "reruns": run.reruns,
    }
    return summary


def _draft_bug(db: Session, project: Project, run: Run, res: Result, book: Register) -> None:
    key_tc = case_key(res.test_name)
    steps = ""
    if key_tc:
        tc = db.scalar(select(TestCase).where(TestCase.project_id == project.id, TestCase.key == key_tc))
        if tc:
            steps = "\n".join(f"{i}. {s.get('action', '')} (expected: {s.get('expected', '')})" for i, s in enumerate(tc.steps, start=1))
            steps += f"\nExpected result: {tc.expected}"
    key = f"test:{test_key(res.test_name)}"
    old = book.find(key)
    if old is None:
        # Records from older versions carry no key. Take over the one for this test case, and a person's decision first.
        rank = {"rejected": 0, "confirmed": 1}
        mine = [d for d in book.rows if not d.match_key and (d.rule_ref == key_tc if key_tc and d.rule_ref else test_key(d.file) == test_key(res.test_name))]
        old = min(mine, key=lambda d: (rank.get(d.status, 2), d.id), default=None)
        for extra in mine:
            if extra is not old and extra.status == "suspected":
                book.rows.remove(extra)
                db.delete(extra)
    book.report(
        key, old, title=res.test_name.split("::")[-1][:300], category="Execution failure",
        file=res.test_name[:500], rule_ref=key_tc, evidence=f"Found in run {run.id}\nSteps to reproduce:\n{steps}\n\nFailure:\n{res.message[:3000]}",
        severity="High", confidence=0.6,
    )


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
