"""Excel export, template mapping and the review round trip (plan 7.11 and 9.3)."""

from __future__ import annotations

import io
import re
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

DEFAULT_COLUMNS = [
    "TC ID", "Requirement ID", "Module", "Feature", "Scenario", "Test Case Title", "Test Type", "Priority",
    "Preconditions", "Test Data", "Steps", "Expected Result", "Automation Candidate", "Status", "Decision", "Comments",
]
FIELD_FOR = {
    "TC ID": "key", "Requirement ID": "requirement_key", "Module": "module", "Feature": "feature", "Scenario": "scenario",
    "Test Case Title": "title", "Test Type": "test_type", "Priority": "priority", "Preconditions": "preconditions",
    "Test Data": "test_data", "Steps": "steps", "Expected Result": "expected", "Automation Candidate": "automation_candidate",
    "Status": "status", "Decision": "decision", "Comments": "comments",
}
SYNONYMS = {
    "TC ID": ["test case id", "tc id", "tcid", "id", "test id", "case id", "tc no", "test case no", "s no"],
    "Requirement ID": ["requirement", "req id", "requirement id", "user story", "story id", "brd ref", "reference", "traceability"],
    "Module": ["module", "component", "area"],
    "Feature": ["feature", "function", "functionality", "screen", "page"],
    "Scenario": ["scenario", "test scenario", "scenario description"],
    "Test Case Title": ["title", "test case", "test case name", "test case title", "description", "test case description", "summary", "objective"],
    "Test Type": ["type", "test type", "category", "test category"],
    "Priority": ["priority", "severity", "prio"],
    "Preconditions": ["precondition", "preconditions", "pre condition", "prerequisite", "prerequisites", "setup"],
    "Test Data": ["test data", "data", "input data", "inputs"],
    "Steps": ["steps", "test steps", "procedure", "actions", "step description"],
    "Expected Result": ["expected", "expected result", "expected results", "expected outcome", "expected behaviour", "expected behavior"],
    "Automation Candidate": ["automation", "automatable", "automation candidate", "to automate"],
    "Status": ["status", "execution status", "result"],
    "Decision": ["decision", "review decision", "approval"],
    "Comments": ["comments", "comment", "remarks", "notes", "reviewer comments"],
}
DECISIONS = ["Approve", "Modify", "Reject"]
HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower()).strip()


def read_template_headers(path: Path) -> dict:
    wb = openpyxl.load_workbook(str(path))
    ws = wb.active
    header_row, headers = 1, []
    for r in range(1, min(ws.max_row, 15) + 1):
        vals = [c.value for c in ws[r]]
        if sum(1 for v in vals if v not in (None, "")) >= 3:
            header_row, headers = r, ["" if v is None else str(v).strip() for v in vals]
            break
    return {"sheet": ws.title, "header_row": header_row, "headers": headers}


def auto_map(headers: list[str]) -> dict[str, str]:
    """Map each template column to a AutoQA Studio field name (or '' to leave empty)."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for h in headers:
        if not h:
            continue
        n = _norm(h)
        best = ""
        for col, syns in SYNONYMS.items():
            if col in used:
                continue
            if n == _norm(col) or n in syns:
                best = col
                break
        if not best:
            for col, syns in SYNONYMS.items():
                if col not in used and any(s in n for s in syns if len(s) > 3):
                    best = col
                    break
        mapping[h] = best
        if best:
            used.add(best)
    return mapping


def _cell_value(case: dict, column: str) -> str:
    field = FIELD_FOR.get(column, "")
    v = case.get(field, "")
    if field == "steps":
        return "\n".join(f"{i}. {s.get('action', '')}" + (f" -> {s.get('expected', '')}" if s.get("expected") else "") for i, s in enumerate(v or [], start=1))
    if field == "automation_candidate":
        return "Yes" if v else "No"
    if field == "title" and case.get("derived"):
        return f"[DERIVED] {v}"
    return "" if v is None else str(v)


def _style_sheet(ws, ncols: int, decision_col: int | None, header_row: int = 1) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=header_row, column=c)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = 22
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    for row in ws.iter_rows(min_row=header_row + 1):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    if decision_col:
        dv = DataValidation(type="list", formula1='"' + ",".join(DECISIONS) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{get_column_letter(decision_col)}{header_row + 1}:{get_column_letter(decision_col)}{max(ws.max_row, header_row + 500)}")


def export_test_cases(cases: list[dict], template: Path | None = None, mapping: dict | None = None) -> bytes:
    if template and template.exists():
        info = read_template_headers(template)
        wb = openpyxl.load_workbook(str(template))
        ws = wb[info["sheet"]]
        hr = info["header_row"]
        headers = info["headers"]
        mapping = mapping or auto_map(headers)
        # Clear rows below the header, keep styles of the header.
        if ws.max_row > hr:
            ws.delete_rows(hr + 1, ws.max_row - hr)
        if "Decision" not in mapping.values():
            headers = headers + ["Decision", "Comments"] if "Comments" not in mapping.values() else headers + ["Decision"]
            for i, h in enumerate(headers, start=1):
                if ws.cell(row=hr, column=i).value in (None, ""):
                    ws.cell(row=hr, column=i, value=h)
            mapping = {**mapping, "Decision": "Decision", "Comments": mapping.get("Comments", "Comments")}
        for r, case in enumerate(cases, start=hr + 1):
            for c, h in enumerate(headers, start=1):
                col = mapping.get(h, "")
                if col:
                    ws.cell(row=r, column=c, value=_cell_value(case, col)).alignment = Alignment(wrap_text=True, vertical="top")
        dcol = next((i for i, h in enumerate(headers, start=1) if mapping.get(h) == "Decision"), None)
        if dcol:
            dv = DataValidation(type="list", formula1='"' + ",".join(DECISIONS) + '"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{get_column_letter(dcol)}{hr + 1}:{get_column_letter(dcol)}{hr + max(500, len(cases))}")
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Test Cases"
        ws.append(DEFAULT_COLUMNS)
        for case in cases:
            ws.append([_cell_value(case, col) for col in DEFAULT_COLUMNS])
        _style_sheet(ws, len(DEFAULT_COLUMNS), DEFAULT_COLUMNS.index("Decision") + 1)
        ws.column_dimensions["K"].width = 60
        ws.column_dimensions["L"].width = 40
        ws.column_dimensions["F"].width = 40
    readme = wb.create_sheet("How to review")
    readme.append(["How to review"])
    readme.append(["1. In the Decision column choose Approve, Modify or Reject for each row."])
    readme.append(["2. For Modify, edit the row and explain the change in Comments."])
    readme.append(["3. Keep the ID column unchanged. Save and upload the file in AutoQA Studio."])
    readme.append(["Rows marked [DERIVED] come from code, not from a business document. Check them against the business rules."])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_review(rows: list[dict], columns: list[str], title: str) -> bytes:
    """Generic review sheet with a Decision column (gates G1 and G5)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    headers = columns + ["Decision", "Comments"]
    ws.append(headers)
    for r in rows:
        ws.append([("" if r.get(c) is None else (", ".join(map(str, r[c])) if isinstance(r.get(c), list) else str(r.get(c)))) for c in columns] + [r.get("Decision", ""), r.get("Comments", "")])
    _style_sheet(ws, len(headers), len(headers) - 1)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def read_review(data: bytes, id_candidates: list[str], mapping: dict | None = None) -> list[dict]:
    """Read an uploaded review file. Returns rows as dicts keyed by AutoQA Studio column names."""
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:  # openpyxl raises many kinds of errors for a damaged or different file
        raise ValueError("This file could not be read as an Excel workbook (.xlsx). Export the review file again and upload it with your decisions.") from exc
    ws = wb.worksheets[0]
    header_row, headers = 1, []
    for r in range(1, min(ws.max_row, 15) + 1):
        vals = ["" if v is None else str(v).strip() for v in (c.value for c in ws[r])]
        if any(_norm(v) in [_norm(x) for x in id_candidates] + ["decision"] for v in vals):
            header_row, headers = r, vals
            break
    if not headers:
        raise ValueError("Could not find the header row. Keep the ID and Decision columns.")
    mapping = mapping or {}
    auto = auto_map(headers)
    rows = []
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if not row or all(v in (None, "") for v in row):
            continue
        rec: dict = {}
        for h, v in zip(headers, row):
            key = mapping.get(h) or auto.get(h) or h
            rec[key] = "" if v is None else str(v).strip()
        rows.append(rec)
    return rows


def parse_steps(text: str) -> list[dict]:
    steps = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*\d+[.)]\s*", "", line).strip()
        if not line:
            continue
        if "->" in line:
            a, e = line.split("->", 1)
            steps.append({"action": a.strip(), "expected": e.strip()})
        else:
            steps.append({"action": line, "expected": ""})
    return steps


def normalize_decision(v: str) -> str:
    v = (v or "").strip().lower()
    if v.startswith(("approve", "accept", "yes", "ok")):
        return "Approve"
    if v.startswith(("modif", "change", "update", "edit")):
        return "Modify"
    if v.startswith(("reject", "no", "drop", "remove")):
        return "Reject"
    return ""
