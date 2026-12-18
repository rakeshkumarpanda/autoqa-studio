"""Runtime credential and OTP prompts (plan 7.13.3).

A run pauses and asks a person for a value. The value is kept only in this
process's memory until the waiting agent or test runner reads it once. It is
never written to the database, logs, prompts or screenshots.
"""

from __future__ import annotations

import secrets
import threading
import time

from sqlalchemy.orm import Session

from .audit import record
from .db import session_scope
from .models import RuntimePrompt

_values: dict[int, str] = {}
_events: dict[int, threading.Event] = {}
_lock = threading.Lock()
# Run tokens let generated test frameworks ask for an OTP during a run.
_run_tokens: dict[str, dict] = {}


def new_run_token(project_id: int, environment: str, timeout: int) -> str:
    tok = secrets.token_urlsafe(24)
    _run_tokens[tok] = {"project_id": project_id, "environment": environment, "timeout": timeout, "created": time.time()}
    return tok


def run_token_info(token: str | None) -> dict | None:
    return _run_tokens.get(token or "")


def revoke_run_token(token: str) -> None:
    _run_tokens.pop(token, None)


def create(db: Session, project_id: int, site: str, field_type: str, reason: str, environment: str = "", run_ref: str = "", timeout: int = 180) -> RuntimePrompt:
    p = RuntimePrompt(project_id=project_id, site=site, field_type=field_type, reason=reason, environment=environment, run_ref=run_ref, timeout_seconds=timeout)
    db.add(p)
    db.flush()
    with _lock:
        _events[p.id] = threading.Event()
    record(db, "runtime_prompt_created", project_id, actor="agent", prompt_id=p.id, site=site, field_type=field_type, environment=environment)
    return p


def answer(prompt_id: int, value: str) -> bool:
    with _lock:
        ev = _events.get(prompt_id)
        if ev is None:
            _events[prompt_id] = ev = threading.Event()
        _values[prompt_id] = value
    ev.set()
    return True


def take(prompt_id: int) -> str | None:
    """Read the value once. Later reads return None."""
    with _lock:
        value = _values.pop(prompt_id, None)
        _events.pop(prompt_id, None) if value is not None else None
    return value


def wait_for(prompt_id: int, timeout: int) -> str | None:
    """Block until the person answers or the timeout passes. Marks the prompt answered or timed out."""
    with _lock:
        ev = _events.setdefault(prompt_id, threading.Event())
    from .jobs import JobCancelled, is_cancelled

    import time

    end = time.monotonic() + timeout
    got = False
    while not got and time.monotonic() < end:
        got = ev.wait(min(1.0, max(0.0, end - time.monotonic())))
        if not got and is_cancelled():
            cancel(prompt_id)
            with session_scope() as db:
                p = db.get(RuntimePrompt, prompt_id)
                if p and p.status == "pending":
                    p.status = "cancelled"
            raise JobCancelled()
    value = take(prompt_id) if got else None
    with session_scope() as db:
        p = db.get(RuntimePrompt, prompt_id)
        if p and p.status == "pending":
            p.status = "answered" if value is not None else "timeout"
            record(db, "runtime_prompt_" + p.status, p.project_id, actor="agent", prompt_id=p.id, field_type=p.field_type)
    return value


def cancel(prompt_id: int) -> None:
    with _lock:
        _values.pop(prompt_id, None)
        ev = _events.pop(prompt_id, None)
    if ev:
        ev.set()
