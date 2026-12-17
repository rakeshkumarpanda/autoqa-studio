"""Client and product scoping (plan sections 7.3.3 and 9.2).

Finds client and product names in a multi-client codebase from folder
conventions, config files and feature flags, then filters files to one
client and product. The user confirms the mapping before it is used.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from .code_index import walk

CLIENT_DIRS = {"clients", "client", "tenants", "tenant", "customers", "carriers", "carrier", "insurers", "brands", "partners"}
PRODUCT_DIRS = {"products", "product", "lob", "lobs", "lines", "plans", "schemes", "coverages"}
CONFIG_EXT = {".json", ".yaml", ".yml", ".properties", ".xml", ".toml", ".ini", ".cfg"}
KEY_PATTERNS = {
    "client": re.compile(r"""(?i)["']?(?:client|tenant|carrier|insurer|brand)(?:_?(?:id|code|name))?["']?\s*[:=]\s*["']?([A-Za-z][\w &\-]{1,40})["']?"""),
    "product": re.compile(r"""(?i)["']?(?:product|lob|line_?of_?business|plan)(?:_?(?:id|code|name))?["']?\s*[:=]\s*["']?([A-Za-z][\w &\-]{1,40})["']?"""),
}
RATING_HINTS = re.compile(r"(?i)(rate|rating|factor|premium|tariff|pricing|discount|surcharge|loading|tax)")


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def discover(root: Path) -> dict:
    clients: dict[str, set[str]] = defaultdict(set)
    products: dict[str, set[str]] = defaultdict(set)
    flags: set[str] = set()
    rating_files: list[str] = []
    for p, rel in walk(root):
        parts = rel.split("/")
        for i, part in enumerate(parts[:-1]):
            low = part.lower()
            if low in CLIENT_DIRS and i + 1 < len(parts) - 1:
                clients[parts[i + 1]].add("/".join(parts[: i + 2]))
            if low in PRODUCT_DIRS and i + 1 < len(parts) - 1:
                products[parts[i + 1]].add("/".join(parts[: i + 2]))
        name = p.name.lower()
        if RATING_HINTS.search(name) and p.suffix.lower() in {".csv", ".json", ".yaml", ".yml", ".xlsx", ".xml", ".sql", ".properties"}:
            rating_files.append(rel)
        if p.suffix.lower() in CONFIG_EXT and p.stat().st_size < 300_000:
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for kind, pat in KEY_PATTERNS.items():
                for m in pat.finditer(text):
                    val = m.group(1).strip()
                    if val.lower() in {"true", "false", "null", "none", "string", "id", "name"}:
                        continue
                    (clients if kind == "client" else products)[val].add(rel)
            for m in re.finditer(r"""(?i)["']?((?:feature|flag|ff)[._-][\w.\-]{2,60})["']?\s*[:=]""", text):
                flags.add(m.group(1))
    return {
        "clients": [{"name": k, "paths": sorted(v)[:20]} for k, v in sorted(clients.items())],
        "products": [{"name": k, "paths": sorted(v)[:20]} for k, v in sorted(products.items())],
        "feature_flags": sorted(flags)[:200],
        "rating_files": sorted(rating_files)[:200],
    }


def scope_filter(discovery: dict, client: str, product: str):
    """Return a predicate over file paths for one client and product.

    Files under another client's or product's folder are excluded. Shared
    files and files under the chosen client or product are kept.
    """
    c, pr = norm(client), norm(product)
    other_roots = []
    keep_roots = []
    for entry in discovery.get("clients", []):
        roots = [p for p in entry["paths"] if "/" in p and Path(p).suffix == ""]
        (keep_roots if not c or norm(entry["name"]) == c else other_roots).extend(roots)
    for entry in discovery.get("products", []):
        roots = [p for p in entry["paths"] if "/" in p and Path(p).suffix == ""]
        (keep_roots if not pr or norm(entry["name"]) == pr else other_roots).extend(roots)

    def predicate(path: str) -> bool:
        for root in keep_roots:
            if path.startswith(root + "/"):
                return True
        for root in other_roots:
            if path.startswith(root + "/"):
                return False
        return True

    return predicate


def summarize_rating_file(root: Path, rel: str, limit: int = 60) -> str:
    p = root / rel
    try:
        if p.suffix.lower() == ".json":
            data = json.loads(p.read_text(encoding="utf-8"))
            return json.dumps(data, indent=1)[:6000]
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[:limit])
    except (OSError, ValueError):
        return ""
