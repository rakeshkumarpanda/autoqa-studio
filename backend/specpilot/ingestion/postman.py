"""Postman collection (v2.0 and v2.1) and environment parsing (plan 7.9.2).

Secret environment values are never copied into generated tests. They are
replaced with environment variable references.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SENSITIVE = re.compile(r"(?i)(pass|pwd|secret|token|key|auth|bearer|cookie|session|otp|pin|credential)")
VAR = re.compile(r"\{\{\s*([\w.\-]+)\s*\}\}")


def load_environment(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    values = {}
    secrets = set()
    for v in data.get("values", []) or data.get("variable", []):
        if v.get("enabled", True) is False:
            continue
        key = v.get("key", "")
        values[key] = v.get("value", "")
        if v.get("type") == "secret" or SENSITIVE.search(key):
            secrets.add(key)
    return {"name": data.get("name", path.stem), "values": values, "secrets": sorted(secrets)}


def masked_environment(env: dict) -> dict:
    return {"name": env["name"], "values": {k: ("[SECRET]" if k in env["secrets"] else v) for k, v in env["values"].items()}, "secrets": env["secrets"]}


def _url(u) -> str:
    if isinstance(u, str):
        return u
    if not isinstance(u, dict):
        return ""
    if u.get("raw"):
        return u["raw"]
    host = ".".join(u.get("host", [])) if isinstance(u.get("host"), list) else u.get("host", "")
    path = "/".join(u.get("path", [])) if isinstance(u.get("path"), list) else u.get("path", "")
    q = "&".join(f"{x.get('key')}={x.get('value', '')}" for x in u.get("query", []) if not x.get("disabled"))
    return f"{u.get('protocol', 'https')}://{host}/{path}" + (f"?{q}" if q else "")


def _expectations(events: list) -> dict:
    exp: dict = {"status": None, "json_keys": [], "max_ms": None, "checks": []}
    for ev in events or []:
        if ev.get("listen") != "test":
            continue
        script = "\n".join(ev.get("script", {}).get("exec", []) or [])
        m = re.search(r"to\.have\.status\((\d{3})\)|response\.code\)\.to\.(?:eql|equal)\((\d{3})\)|responseCode\.code\s*===?\s*(\d{3})", script)
        if m:
            exp["status"] = int(next(g for g in m.groups() if g))
        for km in re.finditer(r"to\.have\.property\(['\"]([\w.\-]+)['\"]", script):
            exp["json_keys"].append(km.group(1))
        tm = re.search(r"responseTime\)\.to\.be\.below\((\d+)\)", script)
        if tm:
            exp["max_ms"] = int(tm.group(1))
        for name in re.findall(r"pm\.test\(['\"]([^'\"]+)['\"]", script):
            exp["checks"].append(name)
    return exp


def load_collection(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    requests: list[dict] = []
    coll_vars = {v.get("key"): v.get("value", "") for v in data.get("variable", []) or []}

    def walk(items, folder: list[str]):
        for it in items or []:
            if "item" in it:
                walk(it["item"], folder + [it.get("name", "Folder")])
                continue
            req = it.get("request") or {}
            if isinstance(req, str):
                req = {"method": "GET", "url": req}
            body = req.get("body") or {}
            mode = body.get("mode")
            payload = None
            if mode == "raw":
                payload = body.get("raw", "")
            elif mode == "urlencoded":
                payload = {p["key"]: p.get("value", "") for p in body.get("urlencoded", []) if not p.get("disabled")}
            elif mode == "formdata":
                payload = {p["key"]: p.get("value", "") for p in body.get("formdata", []) if not p.get("disabled") and p.get("type") != "file"}
            headers = {h["key"]: h.get("value", "") for h in req.get("header", []) or [] if not h.get("disabled")}
            auth = req.get("auth") or data.get("auth") or {}
            requests.append({
                "name": it.get("name", "Request"),
                "folder": " / ".join(folder) or "Collection",
                "method": (req.get("method") or "GET").upper(),
                "url": _url(req.get("url")),
                "headers": headers,
                "body_mode": mode or "",
                "body": payload,
                "auth": auth.get("type", ""),
                "expect": _expectations(it.get("event", [])),
            })

    walk(data.get("item", []), [])
    return {"name": data.get("info", {}).get("name", path.stem), "requests": requests, "variables": coll_vars}


def variables_used(collection: dict) -> list[str]:
    found: set[str] = set()
    for r in collection["requests"]:
        blob = json.dumps(r)
        found.update(VAR.findall(blob))
    return sorted(found)
