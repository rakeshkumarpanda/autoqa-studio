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
            except ConfirmationRequired as exc:
                raise RuntimeError(f"Confirmation needed: {exc}. Start again and confirm the cost.") from exc
            except BudgetExceeded as exc:
                raise RuntimeError(f"Budget limit reached: {exc}") from exc
            except (ValueError, PermissionError) as exc:
                if not _is_ai_shape_error(exc):
                    raise  # a message for the user, such as "Approve requirements first"
                result = _retry_with_rules(db, project_id, kind, ctx, work, exc, run_ref)
            except Exception as exc:  # noqa: BLE001 - an AI answer or provider broke the task
                if not _used_ai(db, project_id, ai):
                    raise
                result = _retry_with_rules(db, project_id, kind, ctx, work, exc, run_ref)
            if is_cancelled(ctx.job_id):
                raise JobCancelled()  # pressed at the very end: still undo, nothing is committed yet
            return result

    return submit(kind, project_id, fn, sync=sync)


def _used_ai(db: Session, project_id: int, ai: AILayer) -> bool:
    """True when at least one task of this job would go to a real AI model (so the rule engine can take over)."""
    from ..ai.layer import TASKS

    try:
        return any(not ai.is_offline(t) for t in TASKS)
    except Exception:  # noqa: BLE001
        return False


def _is_ai_shape_error(exc: Exception) -> bool:
    """A ValueError raised by unexpected AI output (bad JSON, a word where a number belongs)."""
    text = str(exc)
    return any(k in text for k in ("could not convert", "invalid literal", "JSON", "Expecting value", "not subscriptable", "has no attribute", "unhashable"))


def _retry_with_rules(db: Session, project_id: int, kind: str, ctx: JobContext, work, exc: Exception, run_ref: str) -> dict:
    """The AI step failed. Undo its partial work and finish the same task with the built-in rule engine."""
    import logging

    logging.getLogger("specpilot.jobs").warning("AI step failed in %s, retrying with the rule engine: %s", kind, exc)
    db.rollback()
    ctx.progress(5, "The AI answer could not be used. Finishing with the built-in rule engine")
    project = db.get(Project, project_id)
    safe = AILayer(db, project_id, run_ref=run_ref or f"{kind}-{ctx.job_id}", force_offline=True)
    result = work(db, project, safe, ctx) or {}
    note = f"The AI step failed ({str(exc)[:160]}), so the built-in rule engine finished this task. Results are complete but without AI suggestions."
    if isinstance(result, dict):
        result.setdefault("warnings", [])
        if isinstance(result["warnings"], list):
            result["warnings"].append(note)
        result.setdefault("notes", [])
        if isinstance(result["notes"], list):
            result["notes"].append(note)
    return result


def progress_cb(ctx: JobContext):
    def cb(pct: int, msg: str = "") -> None:
        if pct < 0:
            ctx.status("waiting", msg)
        else:
            ctx.status("running")
            ctx.progress(pct, msg)

    return cb
