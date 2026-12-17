from types import SimpleNamespace

from conftest import DEMO

from specpilot.agents.requirements import offline_from_documents
from specpilot.ingestion.documents import parse_document


def _brd():
    kind, sections = parse_document(DEMO / "docs" / "ABC_Motor_BRD.md")
    return kind, sections


def test_markdown_brd_parses_sections_and_tables():
    kind, sections = _brd()
    assert kind == "md"
    headings = [s["heading"] for s in sections]
    assert any("Quote form" in h for h in headings)
    tables = [t for s in sections for t in s.get("tables", [])]
    assert any(t[0][-1] == "Expected total premium" for t in tables)


def test_offline_requirements_capture_pricing_statements():
    _, sections = _brd()
    doc = SimpleNamespace(filename="ABC_Motor_BRD.md", sections=sections)
    items = offline_from_documents([doc])
    pricing = [i["title"] for i in items if i["kind"] == "pricing_rule"]
    assert any("minimum premium is 300" in t for t in pricing)
    assert any("3.5 percent" in t for t in pricing)
    assert any(i["details"].get("table") for i in items)
    # Each item keeps a source reference for traceability.
    assert all(i["source_ref"] for i in items)
