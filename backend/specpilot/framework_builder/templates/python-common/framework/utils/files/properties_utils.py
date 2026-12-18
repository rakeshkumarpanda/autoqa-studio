"""Read and write Java style .properties files (key=value or key: value)."""

from __future__ import annotations

import re
from pathlib import Path


def read_properties(file: str | Path) -> dict[str, str]:
    out: dict[str, str] = {}
    lines = Path(file).read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        while line.endswith("\\") and i + 1 < len(lines):
            i += 1
            line = line[:-1] + lines[i].strip()
        i += 1
        if not line or line[0] in "#!":
            continue
        match = re.match(r"^([^=:\s]+)\s*[=:\s]\s*(.*)$", line)
        if match:
            out[match.group(1)] = match.group(2)
    return out


def write_properties(file: str | Path, values: dict) -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
