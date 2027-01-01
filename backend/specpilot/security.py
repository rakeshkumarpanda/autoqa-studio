"""Secret encryption and sensitive-data masking (plan sections 7.13 and 11)."""

from __future__ import annotations

import os
import re
from datetime import datetime

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from .config import settings
from .models import Secret


def _load_key() -> bytes:
    if settings.secret_key:
        return settings.secret_key.encode()
    key_file = settings.data_dir / "secret.key"
    if key_file.exists():
        return key_file.read_bytes().strip()
    key = Fernet.generate_key()
    key_file.write_bytes(key)
    os.chmod(key_file, 0o600)
    return key


_fernet = Fernet(_load_key())


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet.decrypt(token.encode()).decode()
    except InvalidToken as exc:  # pragma: no cover - key rotated
        raise ValueError("Secret cannot be decrypted with the current key") from exc


def store_secret(
    db: Session,
    kind: str,
    name: str,
    value: str,
    project_id: int | None = None,
    environment_id: int | None = None,
    expires_at: datetime | None = None,
) -> Secret:
    secret = Secret(
        kind=kind,
        name=name,
        ciphertext=encrypt(value),
        project_id=project_id,
        environment_id=environment_id,
        expires_at=expires_at,
    )
    db.add(secret)
    db.flush()
    return secret


def read_secret(db: Session, secret_id: int | None) -> str | None:
    if not secret_id:
        return None
    secret = db.get(Secret, secret_id)
    if not secret:
        return None
    return decrypt(secret.ciphertext)


# Patterns masked before any text reaches a model, a log or an export.
_MASKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"), "[PRIVATE_KEY]"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "[GITHUB_TOKEN]"),
    (re.compile(r"\bglpat-[A-Za-z0-9\-_]{16,}\b"), "[GITLAB_TOKEN]"),
    (re.compile(r"\bsk-(ant-)?[A-Za-z0-9\-_]{16,}\b"), "[API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"), "[API_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[AWS_KEY]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"), "[JWT]"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9\-_.=]{12,}"), r"\1 [TOKEN]"),
    (
        re.compile(r"(?i)(\"?(?:password|passwd|pwd|secret|api[_-]?key|token|otp|pin)\"?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;}&]+)"),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"\b(?:\d[ -]?){13,16}\b"), "[CARD_OR_ID]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN]"),
    (re.compile(r"(?<![\w.])\+?\d{1,3}[ -]?\(?\d{3,5}\)?[ -]?\d{3,4}[ -]?\d{3,4}(?![\w.])"), "[PHONE]"),
]


def mask(text: str) -> str:
    """Replace credentials, tokens and personal data with placeholders."""
    if not text:
        return text
    for pattern, repl in _MASKS:
        text = pattern.sub(repl, text)
    return text


def mask_secrets(text: str) -> str:
    """Hide credentials and card numbers, but keep made up emails and phone numbers. They are what a tester reads in a report."""
    for pattern, repl in _MASKS:
        if text and repl not in ("[EMAIL]", "[PHONE]"):
            text = pattern.sub(repl, text)
    return text


def mask_known(text: str, values: list[str]) -> str:
    """Mask exact secret values (for example a typed password) wherever they appear."""
    for value in values:
        if value and len(value) >= 3:
            text = text.replace(value, "[MASKED]")
    return text
