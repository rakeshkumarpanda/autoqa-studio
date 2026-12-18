"""pytest plugin that collects every attempt of every test and writes the shared report.

Retries come from pytest-rerunfailures. A test that fails and then passes on a rerun is
reported as flaky. Works with pytest-xdist: workers send their results to the main process.
Failure screenshots are added by the browser fixture in conftest.py through attach().
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from framework.config import config as settings
from framework.reporting.results_writer import final_status, save_attachment, signature, test_id, write_results

REPORT_DIR = Path(settings.report_dir).resolve()
_tests: dict[str, dict] = {}
_started = time.time()
_started_at = datetime.now(timezone.utc).isoformat()


def attach(item: pytest.Item, name: str, body: bytes, content_type: str = "image/png") -> None:
    """Saves a file for the current attempt of a test, for example a failure screenshot."""
    attempt = getattr(item, "execution_count", 1) - 1
    path = save_attachment(REPORT_DIR, test_id(item.nodeid), f"{attempt}-{name}", body)
    if path:
        item.user_properties.append(("attachment", json.dumps({"attempt": attempt, "name": name, "type": content_type, "path": path})))


def pytest_configure(config: pytest.Config) -> None:  # noqa: D103
    # Retries: 1 in CI and 0 locally, unless --reruns is given on the command line.
    if config.pluginmanager.hasplugin("rerunfailures") and not config.getoption("reruns", None):
        config.option.reruns = settings.retries


def _readable(name: str) -> str:
    """test_wrong_password_shows_an_error[chrome] becomes "wrong password shows an error [chrome]"."""
    base, _, params = name.partition("[")
    text = base.removeprefix("test_").replace("_", " ")
    return f"{text} [{params}" if params else text


def _entry(report: pytest.TestReport) -> dict:
    file, _, rest = report.nodeid.partition("::")
    parts = rest.split("::")
    entry = _tests.setdefault(report.nodeid, {
        "id": test_id(report.nodeid), "title": _readable(parts[-1]), "fullTitle": rest.replace("::", " > "),
        "suite": " > ".join(parts[:-1]) or file, "file": file, "status": "skipped", "durationMs": 0,
        "tags": [], "attempts": [], "steps": [], "_files": [],
    })
    return entry


def pytest_runtest_logreport(report: pytest.TestReport) -> None:  # noqa: D103
    entry = _entry(report)
    entry["durationMs"] += int(report.duration * 1000)
    for key, value in report.user_properties:
        if key == "attachment":
            item = json.loads(value)
            if item not in entry["_files"]:
                entry["_files"].append(item)
        if key == "tags":
            entry["tags"] = json.loads(value)
    outcome = None
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        outcome = {"rerun": "failed", "passed": "passed", "failed": "failed", "skipped": "skipped"}.get(report.outcome)
    elif report.when == "teardown" and report.outcome == "failed" and entry["attempts"] and entry["attempts"][-1]["status"] == "passed":
        entry["attempts"][-1]["status"] = "failed"
        outcome = None
    if outcome:
        message = ""
        if report.longrepr and outcome == "failed":
            message = getattr(report.longrepr, "reprcrash", None) and report.longrepr.reprcrash.message or str(report.longrepr).splitlines()[-1]
        entry["attempts"].append({
            "index": len(entry["attempts"]), "status": outcome, "durationMs": int(report.duration * 1000),
            "error": {"message": message, "stack": str(report.longrepr) if outcome == "failed" else "", "signature": signature(message)} if outcome == "failed" else None,
            "attachments": [],
        })


def pytest_runtest_makereport(item: pytest.Item, call):  # noqa: D103
    if call.when == "setup":
        tags = [f"@{m.name}" for m in item.iter_markers() if m.name in ("smoke", "regression")]
        item.user_properties.append(("tags", json.dumps(tags)))


def pytest_sessionfinish(session: pytest.Session) -> None:  # noqa: D103
    if hasattr(session.config, "workerinput"):
        return  # xdist worker: the main process writes the report
    tests = []
    for entry in _tests.values():
        files = entry.pop("_files")
        for attempt in entry["attempts"]:
            attempt["attachments"] = [{"name": f["name"], "type": f["type"], "path": f["path"]} for f in files if f["attempt"] == attempt["index"]]
        entry["status"] = final_status(entry["attempts"])
        tests.append(entry)
    write_results(REPORT_DIR, {
        "project": "__PROJECT_NAME__",
        "tool": "__TOOL__",
        "language": "Python",
        "env": settings.env,
        "baseUrl": settings.base_url,
        "browser": {"name": settings.browser, "headless": settings.headless},
        "startedAt": _started_at,
        "durationMs": int((time.time() - _started) * 1000),
    }, tests, settings.report_single_file)
