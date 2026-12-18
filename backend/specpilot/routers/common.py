"""Helpers shared by the API routers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..ai.layer import AILayer, BudgetExceeded, ConfirmationRequired
from ..db import session_scope
from ..jobs import JobCancelled, JobContext, is_cancelled, submit
from ..models import Project

HIDDEN = {"ciphertext"}


def to_dict(obj, exclude: set[str] | None = None) -> dict:
    out = {}
    for col in obj.__table__.columns:
        if col.name in HIDDEN or (exclude and col.name in exclude):
            continue
        v = getattr(obj, col.name)
        out[col.name] = v.isoformat() if isinstance(v, datetime) else v
    return out


def project_or_404(db: Session, project_id: int) -> Project:
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    return p


def run_job(kind: str, project_id: int, work: Callable[[Session, Project, AILayer, JobContext], dict], confirmed: bool = False, run_ref: str = "", sync: bool = False) -> int:
    """Run agent work in the background with its own DB session and AI layer."""

    def fn(ctx: JobContext) -> dict:
        with session_scope() as db:
            project = db.get(Project, project_id)
            ai = AILayer(db, project_id, run_ref=run_ref or f"{kind}-{ctx.job_id}", confirmed=confirmed)
            try:
                result = work(db, project, ai, ctx) or {}
                if is_cancelled(ctx.job_id):
                    raise JobCancelled()  # pressed at the very end: still undo, nothing is committed yet
                return result
            except ConfirmationRequired as exc:
                raise RuntimeError(f"Confirmation needed: {exc}. Start again and confirm the cost.") from exc
            except BudgetExceeded as exc:
                raise RuntimeError(f"Budget limit reached: {exc}") from exc

    return submit(kind, project_id, fn, sync=sync)


def progress_cb(ctx: JobContext):
    def cb(pct: int, msg: str = "") -> None:
        if pct < 0:
            ctx.status("waiting", msg)
        else:
            ctx.status("running")
            ctx.progress(pct, msg)

    return cb
