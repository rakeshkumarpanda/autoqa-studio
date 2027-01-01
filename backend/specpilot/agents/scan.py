"""The dev repo scan between approved test cases and automation.

It starts by itself as soon as every test case has a decision, and checks the code against the approved
ones. Automation waits until a person has confirmed or rejected every issue it found. When the test cases
were made from the dev repo itself there is nothing to compare, so there is no scan.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Document, Job, PageObject, Project, Repository, SuspectedDefect, TestCase


def approved_cases(db: Session, project_id: int) -> list[TestCase]:
    return list(db.scalars(select(TestCase).where(TestCase.project_id == project_id, TestCase.decision.in_(["Approve", "Modify"])).order_by(TestCase.key)))


def remember_source(project: Project, source: str) -> None:
    """Keep where the test cases came from: documents, exploration (the app URL) or code (the dev repo)."""
    have = [s for s in (project.settings or {}).get("case_sources") or [] if s != source]
    project.settings = {**(project.settings or {}), "case_sources": [*have, source]}


def needed(db: Session, project: Project) -> bool:
    dev = db.scalar(select(Repository.id).where(Repository.project_id == project.id, Repository.role == "dev"))
    if not dev:
        return False
    sources = (project.settings or {}).get("case_sources")
    if sources:
        return any(s != "code" for s in sources)
    # A project from an older version: judge by what it holds.
    docs = db.scalar(select(func.count()).select_from(Document).where(Document.project_id == project.id, Document.role.in_(["requirements", "rate_table"])))
    return bool(docs or db.scalar(select(func.count()).select_from(PageObject).where(PageObject.project_id == project.id)))


def signature(db: Session, project: Project) -> str:
    """Changes when an approved test case or the code changes, so an old scan is not taken for a new one."""
    dev = db.scalar(select(Repository).where(Repository.project_id == project.id, Repository.role == "dev"))
    cases = [(c.key, c.title, c.steps, c.expected, c.test_data) for c in approved_cases(db, project.id)]
    return hashlib.sha256(json.dumps([cases, dev.id if dev else 0, str(dev.indexed_at) if dev else ""], sort_keys=True, default=str).encode()).hexdigest()[:32]


def open_issues(db: Session, project: Project) -> int:
    """Issues about approved test cases that nobody confirmed or rejected yet."""
    rows = db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project.id, SuspectedDefect.source == "code_review", SuspectedDefect.status.in_(["suspected", "reopened"])))
    return sum(1 for d in rows if d.test_case_keys)


def state(db: Session, project: Project) -> dict:
    """Where the scan stands: not_needed | waiting | running | failed | review | done."""
    last = (project.settings or {}).get("scan") or {}
    out = {"needed": needed(db, project), "open_issues": open_issues(db, project), "checked_cases": last.get("cases", 0), "found": last.get("found", 0), "left_out": last.get("left_out", 0),
           "finished_at": last.get("finished_at", ""), "message": "", "job_id": None}
    if not out["needed"]:
        return {**out, "status": "not_needed"}
    job = db.scalar(select(Job).where(Job.project_id == project.id, Job.kind == "dev_scan").order_by(Job.id.desc()))
    if job and job.status in ("queued", "running", "waiting"):
        return {**out, "status": "running", "job_id": job.id}
    if last.get("signature") == signature(db, project):
        return {**out, "status": "review" if out["open_issues"] else "done"}
    if job and job.status in ("failed", "cancelled") and last.get("failed") != job.id:
        return {**out, "status": "failed", "message": job.message, "job_id": job.id}
    dev = db.scalar(select(Repository).where(Repository.project_id == project.id, Repository.role == "dev"))
    if dev.status != "indexed":
        out["message"] = f"The dev repo is not read yet (status: {dev.status or 'new'})."
    elif last.get("signature"):
        out["message"] = "The test cases or the code changed since the last scan."
    return {**out, "status": "waiting"}


def ready(db: Session, project: Project) -> bool:
    """Every test case has a decision, at least one is approved, and the code is there to check."""
    total = db.scalar(select(func.count()).select_from(TestCase).where(TestCase.project_id == project.id)) or 0
    open_cases = db.scalar(select(func.count()).select_from(TestCase).where(TestCase.project_id == project.id, TestCase.decision == "")) or 0
    dev = db.scalar(select(Repository).where(Repository.project_id == project.id, Repository.role == "dev", Repository.status == "indexed"))
    return bool(dev and total and not open_cases and approved_cases(db, project.id))


def start(project_id: int, confirmed: bool = False) -> int:
    from ..audit import record
    from ..models import now
    from ..routers.common import progress_cb, run_job
    from . import code_review

    def work(db, project, ai, ctx):
        mark = signature(db, project)
        res = code_review.run(db, project, ai, progress_cb(ctx), cases=approved_cases(db, project.id))
        project.settings = {**(project.settings or {}), "scan": {"signature": mark, "cases": res["cases"], "found": res["count"], "left_out": res["left_out"], "finished_at": now().isoformat()}}
        record(db, "dev_scan_finished", project.id, actor="agent", findings=res["count"], cases=res["cases"])
        return res

    return run_job("dev_scan", project_id, work, confirmed)


def start_if_ready(db: Session, project: Project) -> int | None:
    """Start the scan when the last decision was made. Returns the job, or None when there is nothing to do."""
    if not needed(db, project) or not ready(db, project):
        return None
    now_ = state(db, project)
    if now_["status"] in ("running", "done", "review"):
        return None
    return start(project.id)
