"""Background job runner.

Long-running agent work runs here so HTTP requests return at once. The
runner uses a thread pool, which keeps a single-node install simple. For a
larger install the same ``submit`` call can be backed by Celery or RQ.
"""

from __future__ import annotations

import logging
import threading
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


_cancel: set[int] = set()  # jobs the user asked to stop
_current = threading.local()  # the job this worker thread is running


class JobCancelled(BaseException):
    """Raised inside a job when the user presses Cancel.

    It is a BaseException so the broad ``except Exception`` blocks inside agents do not
    swallow it. The job's database session closes without a commit, which rolls it back.
    """


def live(job_id: int) -> dict:
    return dict(_live.get(job_id, {}))


def request_cancel(job_id: int) -> None:
    _cancel.add(job_id)
    cur = _live.setdefault(job_id, {})
    cur["message"] = "Cancelling and undoing the changes..."


def is_cancelled(job_id: int | None = None) -> bool:
    """True when the user cancelled this job (by default the job of the calling thread)."""
    jid = job_id if job_id is not None else getattr(_current, "job_id", None)
    return jid is not None and jid in _cancel


def check_cancel() -> None:
    """Long loops call this (progress does too) so a cancel stops the work quickly."""
    if is_cancelled():
        raise JobCancelled()


class JobContext:
    def __init__(self, job_id: int):
        self.job_id = job_id
        self.undo: list[Callable[[], None]] = []  # steps that undo work outside the database (files, runs)
        self.kept = ""  # what was finished before a cancel and stays, in a sentence for the person

    def on_cancel(self, fn: Callable[[], None]) -> None:
        self.undo.append(fn)

    def progress(self, pct: int, message: str = "") -> None:
        if is_cancelled(self.job_id):
            raise JobCancelled()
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
    _current.job_id = job_id
    if job_id in _cancel:  # cancelled while it waited in the queue
        _finish_cancelled(ctx)
        _current.job_id = None
        return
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
    except JobCancelled:
        # The job's own database session has already rolled back. Undo the rest.
        _finish_cancelled(ctx)
    except Exception as exc:  # noqa: BLE001 - job boundary
        if job_id in _cancel:
            _finish_cancelled(ctx)
            return
        log.exception("Job %s failed", job_id)
        with session_scope() as db:
            job = db.get(Job, job_id)
            job.status = "failed"
            job.message = str(exc)[:2000]
            job.result = {"trace": traceback.format_exc()[-4000:]}
            job.finished_at = now()
        _live.pop(job_id, None)
    finally:
        _current.job_id = None
        _cancel.discard(job_id)


def _finish_cancelled(ctx: JobContext) -> None:
    problems = []
    for fn in reversed(ctx.undo):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - keep undoing the rest
            log.exception("Undo step failed for job %s", ctx.job_id)
            problems.append(str(exc)[:200])
    with session_scope() as db:
        job = db.get(Job, ctx.job_id)
        job.status = "cancelled"
        job.message = (f"Cancelled. {ctx.kept}" if ctx.kept else "Cancelled. Everything this task changed was undone.") + (f" Some files could not be restored: {'; '.join(problems)}" if problems else "")
        job.finished_at = now()
        from .audit import record

        record(db, "job_cancelled", job.project_id, kind=job.kind, job_id=job.id, undo_problems=problems)
    _live.pop(ctx.job_id, None)
    _cancel.discard(ctx.job_id)


def submit(kind: str, project_id: int | None, fn: Callable[[JobContext], dict | None], sync: bool = False) -> int:
    job_id = create_job(kind, project_id)
    if sync:
        _run(job_id, fn)
    else:
        _pool.submit(_run, job_id, fn)
    return job_id


def run_process(cmd: list[str], timeout: float | None = None, **kwargs):
    """subprocess.run that also stops when the user cancels the job running it.

    Same arguments and result as subprocess.run (use capture_output and text as usual).
    On cancel the process is killed and JobCancelled is raised.
    """
    import subprocess
    import time

    stdin = kwargs.pop("input", None)
    capture = kwargs.pop("capture_output", False)
    if capture:
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
    if stdin is not None:
        kwargs["stdin"] = subprocess.PIPE
    proc = subprocess.Popen(cmd, **kwargs)
    result: dict = {}

    def talk() -> None:
        result["out"], result["err"] = proc.communicate(stdin)

    t = threading.Thread(target=talk, daemon=True)
    t.start()
    start = time.monotonic()
    while t.is_alive():
        t.join(0.5)
        if is_cancelled():
            proc.kill()
            t.join(5)
            raise JobCancelled()
        if timeout is not None and time.monotonic() - start > timeout:
            proc.kill()
            t.join(5)
            raise subprocess.TimeoutExpired(cmd, timeout, result.get("out"), result.get("err"))
    return subprocess.CompletedProcess(cmd, proc.returncode, result.get("out"), result.get("err"))


SKIP_DIRS = {"node_modules", ".venv", "venv", "target", "build", "dist", ".git", "__pycache__", ".pytest_cache", "test-results", "playwright-report", ".gradle"}


def snapshot_dir(root) -> Callable[[], None]:
    """Copy a folder aside and return a step that puts it back exactly (used to undo generated files).

    Installed packages and build output are left alone: they are large and not part of the work.
    """
    import shutil
    import tempfile
    from pathlib import Path

    root = Path(root)
    keep = Path(tempfile.mkdtemp(prefix="specpilot-undo-"))
    existed = root.exists()
    if existed:
        shutil.copytree(root, keep / "copy", ignore=shutil.ignore_patterns(*SKIP_DIRS), symlinks=True)

    def restore() -> None:
        try:
            if root.exists():
                for item in root.iterdir():
                    if item.name in SKIP_DIRS:
                        continue
                    if item.is_dir() and not item.is_symlink():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
            if existed:
                shutil.copytree(keep / "copy", root, dirs_exist_ok=True, symlinks=True)
        finally:
            shutil.rmtree(keep, ignore_errors=True)

    return restore
