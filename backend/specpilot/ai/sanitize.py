"""Turn any AI answer into the shape the app stores.

Models do not always follow the requested format: a list where text belongs, the
word "high" for a number, steps as one string, "yes" for a boolean. Every item an
AI returns passes through these helpers before it is saved, so a loose answer
never stops a task.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .layer import to_confidence


def text(value: Any, limit: int | None = None) -> str:
    if value is None:
        out = ""
    elif isinstance(value, str):
        out = value
    elif isinstance(value, (list, tuple)):
        out = "\n".join(text(v) for v in value if v is not None)
    elif isinstance(value, dict):
        out = "; ".join(f"{k}: {text(v)}" for k, v in value.items())
    else:
        out = str(value)
    out = out.strip()
    return out[:limit] if limit else out


def yes(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "no", "n", "0", "manual", "none", "")
    return bool(value)


def choice(value: Any, allowed: tuple[str, ...], default: str) -> str:
    v = text(value).lower().replace("-", "_").replace(" ", "_")
    for a in allowed:
        if v == a.lower().replace("-", "_").replace(" ", "_"):
            return a
    for a in allowed:  # "Business rule (derived)" -> business_rule
        if a.lower().replace("_", " ") in text(value).lower():
            return a
    return default


def details(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if value in (None, "", []):
        return {}
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {"note": text(value)}


def steps(value: Any) -> list[dict]:
    """Steps as [{action, expected}] from a list of dicts, a list of strings or one block of text."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            lines = [re.sub(r"^\s*(?:step\s*)?\d+[.):-]\s*", "", ln, flags=re.I).strip() for ln in value.splitlines()]
            value = [ln for ln in lines if ln]
    if isinstance(value, dict):
        value = [value]
    out = []
    for s in value or []:
        if isinstance(s, dict):
            action = s.get("action") or s.get("step") or s.get("description") or s.get("do") or ""
            expected = s.get("expected") or s.get("expected_result") or s.get("result") or ""
            if not action and len(s) == 1:
                action = next(iter(s.values()))
            out.append({"action": text(action), "expected": text(expected)})
        elif s is not None:
            raw = text(s)
            parts = re.split(r"\s*(?:->|=>|\|\s*expected:?)\s*", raw, maxsplit=1, flags=re.I)
            out.append({"action": parts[0], "expected": parts[1] if len(parts) > 1 else ""})
    return [s for s in out if s["action"] or s["expected"]]


def requirement(it: Any) -> dict | None:
    if not isinstance(it, dict):
        return None
    out = dict(it)
    out["kind"] = choice(it.get("kind") or it.get("type"), ("requirement", "business_rule", "pricing_rule"), "requirement")
    for k in ("module", "feature", "source_ref"):
        out[k] = text(it.get(k), 500)
    out["title"] = text(it.get("title") or it.get("name") or it.get("summary"), 500)
    out["description"] = text(it.get("description") or it.get("detail") or it.get("details_text"))
    out["details"] = details(it.get("details"))
    out["confidence"] = to_confidence(it.get("confidence"), 0.5)
    return out if out["title"] else None


def test_case(c: Any, categories: tuple[str, ...]) -> dict | None:
    if not isinstance(c, dict):
        return None
    out = dict(c)
    for k in ("requirement_key", "module", "feature", "scenario", "technique", "preconditions", "expected"):
        out[k] = text(c.get(k))
    out["title"] = text(c.get("title") or c.get("name") or c.get("scenario"), 500)
    out["test_type"] = choice(c.get("test_type") or c.get("type") or c.get("category"), categories, "Functional")
    out["priority"] = choice(c.get("priority"), ("High", "Medium", "Low"), "Medium")
    td = c.get("test_data")
    out["test_data"] = td if isinstance(td, str) else (json.dumps(td, ensure_ascii=False) if td not in (None, "") else "")
    out["steps"] = steps(c.get("steps"))
    out["automation_candidate"] = yes(c.get("automation_candidate"), True)
    return out if out["title"] else None
