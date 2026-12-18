"""Read and write CSV files. Handles quoted values, commas and new lines inside quotes."""

from __future__ import annotations

import csv
from pathlib import Path


def read_csv(file: str | Path, delimiter: str = ",") -> list[dict[str, str]]:
    with open(file, newline="", encoding="utf-8-sig") as handle:
        return [dict(row) for row in csv.DictReader(handle, delimiter=delimiter)]


def write_csv(file: str | Path, rows: list[dict], delimiter: str = ",") -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = list(rows[0].keys()) if rows else []
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)
