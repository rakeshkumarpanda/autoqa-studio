"""Background job runner.

Long-running agent work runs here so HTTP requests return at once. The
runner uses a thread pool, which keeps a single-node install simple. For a
larger install the same ``submit`` call can be backed by Celery or RQ.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from .config import settings
from .db import session_scope
from .models import Job, now

log = logging.getLogger("specpilot.jobs")
_pool = ThreadPoolExecutor(max_workers=settings.job_workers, thread_name_prefix="specpilot-job")


# Live progress is kept in memory while a job runs, so a job never has to
# write to the database from a second connection while its own work session
# holds a write lock. The final state is stored when the job ends.
_live: dict[int, dict] = {}


def live(job_id: int) -> dict:
    return dict(_live.get(job_id, {}))


class JobContext:
    def __init__(self, job_id: int):
        self.job_id = job_id

    def progress(self, pct: int, message: str = "") -> None:
        cur = _live.setdefault(self.job_id, {})
        cur["progress"] = max(0, min(100, pct))
        if message:
            cur["message"] = message

    def status(self, status: str, message: str = "") -> None:
        cur = _live.setdefault(self.job_id, {})
        cur["status"] = status
        if message:
            cur["message"] = message


def create_job(kind: str, project_id: int | None) -> int:
    with session_scope() as db:
        job = Job(kind=kind, project_id=project_id)
        db.add(job)
        db.flush()
        return job.id


def _run(job_id: int, fn: Callable[[JobContext], dict | None]) -> None:
    ctx = JobContext(job_id)
    ctx.status("running")
    with session_scope() as db:
        job = db.get(Job, job_id)
        job.status = "running"
    try:
        result = fn(ctx) or {}
        with session_scope() as db:
            job = db.get(Job, job_id)
            job.status = "done"
            job.progress = 100
            job.result = result
            job.finished_at = now()
            job.message = "Finished"
        _live.pop(job_id, None)
    except Exception as exc:  # noqa: BLE001 - job boundary
        log.exception("Job %s failed", job_id)
        with session_scope() as db:
            job = db.get(Job, job_id)
            job.status = "failed"
            job.message = str(exc)[:2000]
            job.result = {"trace": traceback.format_exc()[-4000:]}
            job.finished_at = now()
        _live.pop(job_id, None)


def submit(kind: str, project_id: int | None, fn: Callable[[JobContext], dict | None], sync: bool = False) -> int:
    job_id = create_job(kind, project_id)
    if sync:
        _run(job_id, fn)
    else:
        _pool.submit(_run, job_id, fn)
    return job_id
