"""Writes one run in the shared results format (schema v1) and builds the HTML report.

Output in the report folder:
  results.json   every test with its attempts, errors and attachments
  junit.xml      for the test tab of GitHub, GitLab, Azure, Jenkins and Bitbucket
  report.html    the themed report, opens from disk with no server
  attachments/   screenshots, traces and other files
This code never raises, so a reporting problem cannot change the test result.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

SHELL = Path(__file__).with_name("report_shell.html")
IMAGE_LIMIT_BYTES = 20 * 1024 * 1024


def test_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def signature(message: str) -> str:
    """Error text with numbers, ids and addresses removed, so the same cause groups together."""
    first = (message or "").splitlines()[0] if message else ""
    first = re.sub(r"https?://\S+", "<url>", first)
    first = re.sub(r"\b[0-9a-f]{8,}\b", "<id>", first, flags=re.I)
    return re.sub(r"\d+", "N", first)[:200]


def final_status(attempts: list[dict]) -> str:
    """A passed final attempt after a failed one means the test is flaky."""
    if not attempts:
        return "skipped"
    last = attempts[-1]["status"]
    if last == "passed":
        return "flaky" if any(a["status"] == "failed" for a in attempts) else "passed"
    return last


def keep_attachment(report_dir: Path, tid: str, source: str | Path, name: str | None = None) -> str | None:
    """Copies a file into reports/attachments/<test id>/ and returns its path relative to the report."""
    try:
        src = Path(source)
        if not src.is_file():
            return None
        folder = report_dir / "attachments" / tid
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / re.sub(r"[^\w.-]+", "-", name or src.name)
        if src.resolve() != target.resolve():
            shutil.copyfile(src, target)
        return target.relative_to(report_dir).as_posix()
    except OSError:
        return None


def save_attachment(report_dir: Path, tid: str, name: str, body: bytes) -> str | None:
    try:
        folder = report_dir / "attachments" / tid
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / re.sub(r"[^\w.-]+", "-", name)
        target.write_bytes(body)
        return target.relative_to(report_dir).as_posix()
    except OSError:
        return None


def _ci() -> dict:
    e = os.environ
    if e.get("GITHUB_ACTIONS"):
        return {"ciProvider": "GitHub Actions", "ciUrl": f"{e.get('GITHUB_SERVER_URL')}/{e.get('GITHUB_REPOSITORY')}/actions/runs/{e.get('GITHUB_RUN_ID')}",
                "buildId": e.get("GITHUB_RUN_NUMBER", ""), "branch": e.get("GITHUB_REF_NAME", ""), "commit": e.get("GITHUB_SHA", "")}
    if e.get("GITLAB_CI"):
        return {"ciProvider": "GitLab CI", "ciUrl": e.get("CI_PIPELINE_URL", ""), "buildId": e.get("CI_PIPELINE_ID", ""),
                "branch": e.get("CI_COMMIT_REF_NAME", ""), "commit": e.get("CI_COMMIT_SHA", "")}
    if e.get("TF_BUILD"):
        return {"ciProvider": "Azure Pipelines", "ciUrl": f"{e.get('SYSTEM_COLLECTIONURI', '')}{e.get('SYSTEM_TEAMPROJECT', '')}/_build/results?buildId={e.get('BUILD_BUILDID', '')}",
                "buildId": e.get("BUILD_BUILDNUMBER", ""), "branch": e.get("BUILD_SOURCEBRANCHNAME", ""), "commit": e.get("BUILD_SOURCEVERSION", "")}
    if e.get("JENKINS_URL"):
        return {"ciProvider": "Jenkins", "ciUrl": e.get("BUILD_URL", ""), "buildId": e.get("BUILD_NUMBER", ""),
                "branch": e.get("BRANCH_NAME", e.get("GIT_BRANCH", "")), "commit": e.get("GIT_COMMIT", "")}
    if e.get("BITBUCKET_BUILD_NUMBER"):
        return {"ciProvider": "Bitbucket Pipelines", "ciUrl": f"https://bitbucket.org/{e.get('BITBUCKET_REPO_FULL_NAME')}/pipelines/results/{e.get('BITBUCKET_BUILD_NUMBER')}",
                "buildId": e.get("BITBUCKET_BUILD_NUMBER", ""), "branch": e.get("BITBUCKET_BRANCH", ""), "commit": e.get("BITBUCKET_COMMIT", "")}
    return {"ciProvider": "CI" if e.get("CI") else "", "ciUrl": "", "buildId": "", "branch": "", "commit": ""}


def _junit(tests: list[dict], project: str) -> str:
    suites: dict[str, list[dict]] = {}
    for t in tests:
        suites.setdefault(t["suite"] or t["file"] or "tests", []).append(t)
    parts = []
    for name, items in suites.items():
        cases = []
        for t in items:
            last = t["attempts"][-1] if t["attempts"] else {}
            error = last.get("error") or {}
            inner = ""
            if t["status"] == "failed":
                inner = f"<failure message={quoteattr((error.get('message') or 'failed').splitlines()[0][:500])}>{escape(error.get('stack') or error.get('message') or '')}</failure>"
            elif t["status"] == "skipped":
                inner = "<skipped/>"
            elif t["status"] == "flaky":
                inner = f"<system-out>Flaky: passed on attempt {len(t['attempts'])}</system-out>"
            cases.append(f'    <testcase classname={quoteattr(name)} name={quoteattr(t["title"])} time="{t["durationMs"] / 1000:.3f}">{inner}</testcase>')
        failures = sum(1 for t in items if t["status"] == "failed")
        skipped = sum(1 for t in items if t["status"] == "skipped")
        time = sum(t["durationMs"] for t in items) / 1000
        parts.append(f'  <testsuite name={quoteattr(name)} tests="{len(items)}" failures="{failures}" skipped="{skipped}" time="{time:.3f}">\n' + "\n".join(cases) + "\n  </testsuite>")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuites name={quoteattr(project)} tests="{len(tests)}">\n' + "\n".join(parts) + "\n</testsuites>\n"


def _inline_images(report_dir: Path, tests: list[dict]) -> list[dict]:
    """Puts screenshots inside the HTML file, up to 20 MB, so one file can be shared."""
    used = 0
    out = json.loads(json.dumps(tests))
    for t in out:
        for attempt in t["attempts"]:
            for att in attempt["attachments"]:
                file = report_dir / att["path"]
                if not att["type"].startswith("image/") or not file.is_file():
                    continue
                size = file.stat().st_size
                if used + size > IMAGE_LIMIT_BYTES:
                    continue
                used += size
                att["path"] = f"data:{att['type']};base64," + base64.b64encode(file.read_bytes()).decode()
    return out


def write_results(report_dir: str | Path, run: dict, tests: list[dict], single_file: bool = False) -> None:
    try:
        report_dir = Path(report_dir)
        report_dir.mkdir(parents=True, exist_ok=True)
        summary = {"total": len(tests), "passed": 0, "failed": 0, "flaky": 0, "skipped": 0}
        for t in tests:
            summary[t["status"]] += 1
        data = {
            "schemaVersion": 1,
            "run": {**run, "os": f"{platform.system()} {platform.release()}", "finishedAt": datetime.now(timezone.utc).isoformat(), **_ci()},
            "summary": summary,
            "tests": tests,
        }
        (report_dir / "results.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        (report_dir / "junit.xml").write_text(_junit(tests, run.get("project", "tests")), encoding="utf-8")
        if SHELL.is_file():
            html_data = {**data, "tests": _inline_images(report_dir, tests)} if single_file else data
            payload = json.dumps(html_data).replace("<", "\\u003c")
            (report_dir / "report.html").write_text(SHELL.read_text(encoding="utf-8").replace("/*__RESULTS__*/", payload), encoding="utf-8")
        print(f"\nReport: {(report_dir / 'report.html').resolve()}  (passed {summary['passed']}, failed {summary['failed']}, flaky {summary['flaky']}, skipped {summary['skipped']})")
    except Exception as error:  # noqa: BLE001 - reporting must never fail the run
        print(f"Could not write the report: {error}")
