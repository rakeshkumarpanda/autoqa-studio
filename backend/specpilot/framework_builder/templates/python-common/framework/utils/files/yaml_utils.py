"""Read and write YAML files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def read_yaml(file: str | Path) -> Any:
    return yaml.safe_load(Path(file).read_text(encoding="utf-8"))


def write_yaml(file: str | Path, data: Any) -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
