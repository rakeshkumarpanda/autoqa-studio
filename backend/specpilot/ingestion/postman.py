"""Postman collection (v2.0 and v2.1) and environment parsing (plan 7.9.2).

Secret environment values are never copied into generated tests. They are
replaced with environment variable references.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SENSITIVE = re.compile(r"(?i)(pass|pwd|secret|token|key|auth|bearer|cookie|session|otp|pin|credential)")
VAR = re.compile(r"\{\{\s*(\$?[\w.\-]+)\s*\}\}")  # {{name}}, and Postman's own {{$guid}} style values
SECRET_FIELD = re.compile(r"(?i)^(.*_)?(password|passwd|pwd|secret|client_?secret|token|access_?token|refresh_?token|api_?key|otp|pin)$")
SET_CALL = re.compile(r"(?:pm|postman)\.(?:environment\.|collectionVariables\.|globals\.|variables\.)?set(?:EnvironmentVariable|GlobalVariable)?\(\s*['\"]([\w.\-]+)['\"]\s*,\s*(.+?)\)\s*;?\s*$", re.M)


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


def _script(events: list, kind: str) -> str:
    out = []
    for ev in events or []:
        if ev.get("listen") == kind:
            code = (ev.get("script") or {}).get("exec") or []
            out.append(code if isinstance(code, str) else "\n".join(code))
    return "\n".join(out).replace(";", ";\n")  # one statement a line


def _path_parts(path: str) -> list:
    """.data.items[0].id or ["data"] as ["data", "items", 0, "id"]."""
    return [int(n) if n else (a or b) for a, n, b in re.findall(r"\.?\??\.?([A-Za-z_$][\w$]*)|\[(\d+)\]|\[['\"]([^'\"]+)['\"]\]", path)]


JSON_BODY = r"(?:pm\.response\.json\(\)|JSON\.parse\(\s*(?:responseBody|pm\.response\.text\(\))\s*\))"


def _captures(script: str) -> tuple[list[dict], list[str]]:
    """Values a test script saves from the response for later requests, and the names it could not read."""
    aliases: dict[str, list] = {}
    for m in re.finditer(rf"(?:var|let|const)\s+(\w+)\s*=\s*{JSON_BODY}([\w.$\[\]'\"?]*)", script):
        aliases[m.group(1)] = _path_parts(m.group(2))
    for m in re.finditer(rf"(?:var|let|const)\s*\{{([^}}]+)\}}\s*=\s*{JSON_BODY}([\w.$\[\]'\"?]*)", script):
        for part in m.group(1).split(","):
            key, _, alias = part.partition(":")
            if key.strip():
                aliases[(alias or key).strip()] = [*_path_parts(m.group(2)), key.strip()]
    for _ in range(3):  # const user = body.data; const id = user.id
        for m in re.finditer(r"(?:var|let|const)\s+(\w+)\s*=\s*(\w+)((?:\.|\[|\?\.)[\w.$\[\]'\"?]*)", script):
            if m.group(2) in aliases:
                aliases.setdefault(m.group(1), [*aliases[m.group(2)], *_path_parts(m.group(3))])
    found, missed = [], []
    for name, expr in SET_CALL.findall(script):
        expr = re.sub(r"\.toString\(\)$|^String\((.*)\)$|^`\$\{(.*)\}`$", lambda m: m.group(1) or m.group(2) or "", expr.strip())
        head = re.search(r"response\.headers\.get\(\s*['\"]([\w\-]+)['\"]", expr)
        direct = re.fullmatch(rf"{JSON_BODY}(.*)", expr)
        ref = re.fullmatch(r"(\w+)((?:\.|\[|\?\.).*)?", expr)
        if head:
            found.append({"name": name, "header": head.group(1)})
        elif direct and _path_parts(direct.group(1)):
            found.append({"name": name, "path": _path_parts(direct.group(1))})
        elif ref and ref.group(1) in aliases and (aliases[ref.group(1)] or ref.group(2)):
            found.append({"name": name, "path": [*aliases[ref.group(1)], *_path_parts(ref.group(2) or "")]})
        elif not re.fullmatch(r"null|undefined|''|\"\"", expr):
            missed.append(name)
    return found, missed


def _pre_request(script: str) -> tuple[dict, dict, list[str]]:
    """Variables a pre-request script sets: fixed text, values that must be new each time, and those it could not read."""
    fixed, fresh, missed = {}, {}, []
    for name, expr in SET_CALL.findall(script):
        literal = re.fullmatch(r"(['\"])((?:(?!\1).)*)\1|(-?\d+(?:\.\d+)?)", expr.strip())
        if literal and "{{$" not in expr:
            fixed[name] = literal.group(2) if literal.group(1) else literal.group(3)
        elif re.search(r"(?i)Date|random|guid|uuid|timestamp|moment", expr + script):
            blob = f"{name} {expr}".lower()
            fresh[name] = "email" if "mail" in blob or "@" in blob else "guid" if re.search("guid|uuid", blob) else "isoTimestamp" if "iso" in blob or "date" in name.lower() else "timestamp" if "time" in blob and "+" not in expr else "text"
        else:
            missed.append(name)
    return fixed, fresh, missed


def _auth_values(auth: dict) -> dict:
    """Postman stores auth settings as a list (v2.1) or as an object (v2.0)."""
    raw = auth.get(auth.get("type", "")) or {}
    if isinstance(raw, list):
        return {str(x.get("key")): x.get("value") for x in raw if isinstance(x, dict)}
    return raw if isinstance(raw, dict) else {}


def load_collection(path: Path) -> dict:
    """Read a collection. ``secrets`` names every variable whose value must never reach the code."""
    data = json.loads(path.read_text(encoding="utf-8"))
    requests: list[dict] = []
    variables = {v.get("key"): v.get("value", "") for v in data.get("variable", []) or [] if v.get("key")}
    secrets = {k for k in variables if SENSITIVE.search(k)}
    fresh: dict[str, str] = {}
    notes: list[str] = []

    def hide(value, name: str) -> str:
        """Move a secret written into the collection to a variable, so the code only holds its name."""
        value = "" if value is None else str(value)
        if not value or VAR.fullmatch(value.strip()):
            return value
        known = next((k for k in secrets if variables.get(k) == value), None)
        if known:
            return "{{" + known + "}}"
        base, n = re.sub(r"\W+", "_", name).strip("_").lower() or "secret", 1
        while (base if n == 1 else f"{base}_{n}") in variables:
            n += 1
        key = base if n == 1 else f"{base}_{n}"
        variables[key] = value
        secrets.add(key)
        return "{{" + key + "}}"

    def apply_auth(auth: dict, where: str, url: str, headers: dict) -> tuple[str, dict | None, list[str]]:
        kind, v = auth.get("type", ""), _auth_values(auth)
        if kind == "bearer":
            headers["Authorization"] = "Bearer " + hide(v.get("token"), "auth_token")
            return url, None, ["Authorization"]
        if kind == "basic":
            return url, {"user": str(v.get("username") or ""), "password": hide(v.get("password"), "auth_password")}, ["Authorization"]
        if kind == "apikey":
            key, value = str(v.get("key") or "X-API-Key"), hide(v.get("value"), "auth_api_key")
            if v.get("in") == "query":
                return url + ("&" if "?" in url else "?") + f"{key}={value}", None, []
            headers[key] = value
            return url, None, [key]
        if kind == "oauth2":
            token = hide(v.get("accessToken"), "oauth_access_token") or "{{oauth_access_token}}"
            if token == "{{oauth_access_token}}":
                secrets.add("oauth_access_token")
                variables.setdefault("oauth_access_token", "")
                if not variables["oauth_access_token"]:
                    notes.append("The collection signs in with OAuth 2.0 but holds no access token. Set PM_OAUTH_ACCESS_TOKEN before the run.")
            headers["Authorization"] = f"{v.get('headerPrefix') or 'Bearer'} ".strip() + " " + token
            return url, None, ["Authorization"]
        if kind and kind != "noauth":
            notes.append(f"{where}: sign-in type {kind} is not supported yet. Add its headers to the request by hand.")
        return url, None, []

    def walk(items, folder: list[str], auth: dict):
        for it in items or []:
            if "item" in it:
                walk(it["item"], folder + [it.get("name", "Folder")], it.get("auth") or auth)
                continue
            req = it.get("request") or {}
            if isinstance(req, str):
                req = {"method": "GET", "url": req}
            name = it.get("name", "Request")
            body = req.get("body") or {}
            mode = body.get("mode")
            payload = None
            if mode == "raw":
                payload = re.sub(r'("(\w+)"\s*:\s*")([^"{}\\]+)(")', lambda m: m.group(1) + hide(m.group(3), m.group(2)) + m.group(4) if SECRET_FIELD.match(m.group(2)) else m.group(0), body.get("raw") or "")
            elif mode in ("urlencoded", "formdata"):
                payload = {p["key"]: hide(p.get("value"), p["key"]) if SECRET_FIELD.match(p["key"]) else str(p.get("value") or "")
                           for p in body.get(mode) or [] if p.get("key") and not p.get("disabled") and p.get("type") != "file"}
                if any(p.get("type") == "file" for p in body.get(mode) or []):
                    notes.append(f"{name}: the file upload is not part of the generated test.")
            elif mode == "graphql":
                g = body.get("graphql") or {}
                try:
                    given = json.loads(g.get("variables") or "{}") if isinstance(g.get("variables"), str) else g.get("variables") or {}
                except ValueError:
                    given = {}
                payload = json.dumps({"query": g.get("query", ""), "variables": given})
            headers = {h["key"]: h.get("value") or "" for h in req.get("header", []) or [] if isinstance(h, dict) and h.get("key") and not h.get("disabled")}
            for k, value in list(headers.items()):
                m = re.match(r"(?i)^((?:bearer|basic|token|apikey)\s+)?(.+)$", value)
                if m and re.search(r"(?i)^(authorization|cookie|.*(api-?key|token|secret).*)$", k) and not VAR.search(value):
                    headers[k] = (m.group(1) or "") + hide(m.group(2), k)
            url, basic, auth_headers = apply_auth(req.get("auth") or auth, name, _url(req.get("url")), headers)
            types = {k.lower() for k in headers}
            if mode in ("urlencoded", "formdata") and "content-type" not in types:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            elif payload and "content-type" not in types and (mode == "graphql" or ((body.get("options") or {}).get("raw") or {}).get("language") == "json"):
                headers["Content-Type"] = "application/json"
            events = it.get("event", [])
            captures, missed = _captures(_script(events, "test"))
            fixed, new, missed_before = _pre_request(_script(events, "prerequest"))
            variables.update({k: v for k, v in fixed.items() if k not in secrets})
            fresh.update(new)
            for k in missed + missed_before:
                notes.append(f"{name}: the script sets {k} in a way that could not be read. Set PM_{re.sub(r'[^A-Za-z0-9]', '_', k).upper()} before the run.")
            requests.append({
                "name": name,
                "folder": " / ".join(folder) or "Collection",
                "method": (req.get("method") or "GET").upper(),
                "url": url,
                "headers": headers,
                "body_mode": mode or "",
                "body": payload,
                "auth": "" if (req.get("auth") or auth).get("type") == "noauth" else (req.get("auth") or auth).get("type", ""),
                "auth_headers": auth_headers,
                "basic": basic,
                "captures": captures,
                "fresh": new,
                "expect": _expectations(events),
            })

    _, start_fresh, _ = _pre_request(_script(data.get("event", []), "prerequest"))
    fresh.update(start_fresh)
    walk(data.get("item", []), [], data.get("auth") or {})
    return {"name": data.get("info", {}).get("name", path.stem), "requests": requests, "variables": variables, "secrets": sorted(secrets), "fresh": fresh, "notes": list(dict.fromkeys(notes))}


def variables_used(collection: dict) -> list[str]:
    found: set[str] = set()
    for r in collection["requests"]:
        blob = json.dumps(r)
        found.update(VAR.findall(blob))
    return sorted(found)
