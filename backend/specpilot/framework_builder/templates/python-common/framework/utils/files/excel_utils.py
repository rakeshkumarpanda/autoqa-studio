"""Read and write Excel (.xlsx) files. The first row is the header."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook, load_workbook


def read_excel(file: str | Path, sheet: str | None = None) -> list[dict[str, str]]:
    book = load_workbook(file, read_only=True, data_only=True)
    try:
        ws = book[sheet] if sheet else book.worksheets[0]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        book.close()
    if not rows:
        return []
    header = [str(h).strip() if h is not None else f"column{i + 1}" for i, h in enumerate(rows[0])]
    out = []
    for row in rows[1:]:
        item = {header[i]: ("" if v is None else str(v)) for i, v in enumerate(row) if i < len(header)}
        if any(item.values()):
            out.append(item)
    return out


def sheet_names(file: str | Path) -> list[str]:
    book = load_workbook(file, read_only=True)
    try:
        return book.sheetnames
    finally:
        book.close()


def write_excel(file: str | Path, rows: list[dict], sheet: str = "Sheet1") -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    ws = book.active
    ws.title = sheet
    header = list(rows[0].keys()) if rows else []
    ws.append(header)
    for row in rows:
        ws.append([row.get(k) for k in header])
    book.save(path)
