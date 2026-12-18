"""Read and write JSON test data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]


def read_json(file: str | Path) -> Any:
    return json.loads(Path(file).read_text(encoding="utf-8"))


def write_json(file: str | Path, data: Any) -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def value_at(data: Any, dotted_path: str) -> Any:
    """Reads one value by a dotted path, for example value_at(data, "users.0.email")."""
    node = data
    for key in dotted_path.split("."):
        if node is None:
            return None
        node = node[int(key)] if isinstance(node, list) else node.get(key)
    return node


def test_data(name: str) -> Any:
    """Reads test-data/<name>.json."""
    return read_json(ROOT / "test-data" / (name if name.endswith(".json") else f"{name}.json"))
