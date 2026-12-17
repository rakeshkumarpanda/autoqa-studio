"""Audit log helper (plan section 11.5). Never record secret values here."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AuditEvent
from .security import mask


def record(db: Session, action: str, project_id: int | None = None, actor: str = "user", **detail) -> None:
    clean = {k: (mask(v) if isinstance(v, str) else v) for k, v in detail.items()}
    db.add(AuditEvent(project_id=project_id, actor=actor, action=action, detail=clean))
    db.flush()
