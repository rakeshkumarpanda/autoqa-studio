import io

import openpyxl

from specpilot.exports.excel import DEFAULT_COLUMNS, auto_map, export_test_cases, normalize_decision, parse_steps, read_review

CASE = {
    "key": "TC-0001", "requirement_key": "REQ-001", "module": "Quote", "feature": "Quote form", "scenario": "Age", "title": "Reject age 17",
    "test_type": "Boundary and edge", "priority": "High", "preconditions": "Signed in", "test_data": "Value: 17",
    "steps": [{"action": "Enter 17", "expected": "Error shown"}], "expected": "Rejected", "automation_candidate": True, "status": "draft", "decision": "", "comments": "",
}


def test_export_has_default_columns_and_decision_round_trip():
    data = export_test_cases([CASE])
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb.worksheets[0]
    headers = [c.value for c in ws[1]]
    assert headers[: len(DEFAULT_COLUMNS)] == DEFAULT_COLUMNS
    ws.cell(2, headers.index("Decision") + 1, "approved")
    out = io.BytesIO()
    wb.save(out)
    rows = read_review(out.getvalue(), ["TC ID"])
    assert rows[0]["TC ID"] == "TC-0001"
    assert normalize_decision(rows[0]["Decision"]) == "Approve"


def test_auto_map_matches_common_synonyms():
    m = auto_map(["Test ID", "Req ID", "Test Steps", "Expected Outcome", "Reviewer decision"])
    assert m["Test ID"] == "TC ID"
    assert m["Req ID"] == "Requirement ID"
    assert m["Test Steps"] == "Steps"


def test_parse_steps_reads_arrows():
    assert parse_steps("1. Open -> Loads\n2. Click") == [{"action": "Open", "expected": "Loads"}, {"action": "Click", "expected": ""}]
