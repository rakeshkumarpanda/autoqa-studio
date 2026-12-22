"""Reports (plan 7.12): coverage, run and defect reports, plus requirement documents.

Exports to Excel, HTML and PDF. PDF is printed from the HTML with headless
Chromium, so it needs no extra library.
"""

from __future__ import annotations

import html
import io
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AICallLog, Project, Requirement, Result, Run, SuspectedDefect, TestCase
from .excel import _style_sheet

CATEGORIES = [
    "Positive", "Negative", "Boundary and edge", "Functional", "Pricing and rating", "Security", "Usability",
    "Accessibility", "Compatibility", "Performance", "Integration and API", "Data integrity",
]


def coverage(db: Session, project: Project) -> dict:
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.status != "rejected")))
    cases = [c for c in db.scalars(select(TestCase).where(TestCase.project_id == project.id)) if c.decision != "Reject"]
    by_req: dict[str, Counter] = defaultdict(Counter)
    for c in cases:
        by_req[c.requirement_key][c.test_type] += 1
    rows = []
    for r in reqs:
        cnt = by_req.get(r.key, Counter())
        rows.append({"key": r.key, "title": r.title, "kind": r.kind, "derived": r.derived, "status": r.status, "total": sum(cnt.values()), **{cat: cnt.get(cat, 0) for cat in CATEGORIES}})
    covered = sum(1 for r in rows if r["total"])
    by_type = Counter(c.test_type for c in cases)
    return {
        "requirements": len(reqs), "covered": covered, "coverage_pct": round(100 * covered / len(reqs), 1) if reqs else 0.0,
        "test_cases": len(cases), "by_type": {cat: by_type.get(cat, 0) for cat in CATEGORIES}, "matrix": rows,
        "uncovered": [r["key"] for r in rows if not r["total"]],
    }


def ai_usage(db: Session, project: Project) -> list[dict]:
    q = (
        select(AICallLog.task, AICallLog.provider, AICallLog.model, AICallLog.effort, func.count(), func.sum(AICallLog.tokens_in), func.sum(AICallLog.tokens_out), func.sum(AICallLog.cost_usd), func.sum(AICallLog.duration_ms))
        .where(AICallLog.project_id == project.id)
        .group_by(AICallLog.task, AICallLog.provider, AICallLog.model, AICallLog.effort)
    )
    return [{"task": t, "provider": p, "model": m, "effort": e, "calls": n, "tokens_in": ti or 0, "tokens_out": to or 0, "cost_usd": round(c or 0, 6), "seconds": round((d or 0) / 1000, 1)} for t, p, m, e, n, ti, to, c, d in db.execute(q)]


def run_report(db: Session, project: Project, run: Run) -> dict:
    results = list(db.scalars(select(Result).where(Result.run_id == run.id)))
    return {"run": {"id": run.id, "status": run.status, "command": run.command, "summary": run.summary, "created_at": str(run.created_at), "finished_at": str(run.finished_at or "")},
            "results": [{"test": r.test_name, "status": r.status, "class": r.classification, "reason": r.reason, "attempts": [a["status"] for a in r.attempts], "fix": r.fix_note, "triage": r.triage_status} for r in results],
            "ai": ai_usage(db, project)}


def defects(db: Session, project: Project) -> list[dict]:
    return [{"key": d.key, "title": d.title, "category": d.category, "severity": d.severity, "confidence": d.confidence, "status": d.status, "source": d.source, "file": d.file, "line": d.line, "rule_ref": d.rule_ref, "evidence": d.evidence, "seen_count": d.seen_count, "last_seen": d.last_seen}
            for d in db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project.id).order_by(SuspectedDefect.id))]


# ------------------------------------------------------------------ HTML

CSS = """body{font-family:system-ui,Segoe UI,Arial,sans-serif;color:#1d2433;margin:32px;}h1{color:#1f3a5f}h2{color:#1f3a5f;border-bottom:2px solid #e3e8ef;padding-bottom:4px;margin-top:32px}
table{border-collapse:collapse;width:100%;font-size:12px;margin:8px 0}th{background:#1f3a5f;color:#fff;text-align:left;padding:6px}td{border-bottom:1px solid #e3e8ef;padding:5px;vertical-align:top}
.kpis{display:flex;gap:12px;flex-wrap:wrap}.kpi{border:1px solid #e3e8ef;border-radius:8px;padding:10px 16px;min-width:120px}.kpi b{display:block;font-size:22px}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;background:#eef2f7;font-size:11px}.derived{background:#fff4d6}.muted{color:#5b6576}"""


def _table(rows: list[dict], cols: list[str]) -> str:
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(r.get(c, '')))}</td>" for c in cols) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def html_report(db: Session, project: Project, run: Run | None = None) -> str:
    cov = coverage(db, project)
    dfs = defects(db, project)
    parts = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>AutoQA Studio report: {html.escape(project.name)}</title><style>{CSS}</style></head><body>"]
    parts.append(f"<h1>AutoQA Studio report: {html.escape(project.name)}</h1><p class='muted'>Client: {html.escape(project.client or '-')} | Product: {html.escape(project.product or '-')} | App type: {project.app_type}</p>")
    parts.append("<h2>Coverage</h2><div class='kpis'>" + "".join(f"<div class='kpi'><span class='muted'>{k}</span><b>{v}</b></div>" for k, v in [("Requirements", cov["requirements"]), ("Covered", cov["covered"]), ("Coverage", f"{cov['coverage_pct']}%"), ("Test cases", cov["test_cases"])]) + "</div>")
    parts.append(_table([{"Test type": k, "Cases": v} for k, v in cov["by_type"].items()], ["Test type", "Cases"]))
    parts.append("<h3>Traceability matrix</h3>" + _table([{**r, "derived": "DERIVED" if r["derived"] else ""} for r in cov["matrix"]], ["key", "title", "derived", "status", "total"] + [c for c in CATEGORIES if cov["by_type"].get(c)]))
    if run:
        rr = run_report(db, project, run)
        s = run.summary or {}
        parts.append(f"<h2>Run {run.id}</h2><p class='muted'>{html.escape(run.command)}</p><div class='kpis'>" + "".join(f"<div class='kpi'><span class='muted'>{k}</span><b>{s.get(k.lower().replace(' ', '_'), 0)}</b></div>" for k in ["Total", "Passed", "Failed", "Flaky", "Blocked", "Needs human", "Not verified", "Skipped"]) + "</div>")
        parts.append("<p>Every failure explained: <b>" + ("Yes" if s.get("every_failure_explained") else "No") + "</b></p>")
        if s.get("not_verified"):
            parts.append(f"<p>{s['not_verified']} test cases are <b>not verified</b>. No automatic check can prove their expected result, so they are not counted as passed. The reason is next to each one.</p>")
        parts.append(_table([{"Class": k, "Count": v} for k, v in (s.get("classes") or {}).items()], ["Class", "Count"]))
        parts.append(_table(rr["results"], ["test", "status", "class", "reason", "attempts", "fix", "triage"]))
    parts.append("<h2>Defects</h2>" + _table(dfs, ["key", "title", "category", "severity", "confidence", "status", "source", "seen_count", "last_seen", "file", "line", "rule_ref"]))
    usage = ai_usage(db, project)
    if usage:
        parts.append("<h2>AI usage</h2>" + _table(usage, ["task", "provider", "model", "effort", "calls", "tokens_in", "tokens_out", "cost_usd", "seconds"]))
    parts.append("</body></html>")
    return "".join(parts)


def pdf_from_html(content: str) -> bytes:
    from playwright.sync_api import sync_playwright

    from ..agents.exploration import launch_browser

    with sync_playwright() as p:
        browser = launch_browser(p)
        page = browser.new_page()
        page.set_content(content, wait_until="load")
        pdf = page.pdf(format="A4", print_background=True, margin={"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"})
        browser.close()
    return pdf


def excel_report(db: Session, project: Project, run: Run | None = None) -> bytes:
    cov = coverage(db, project)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Coverage"
    cols = ["key", "title", "kind", "derived", "status", "total"] + CATEGORIES
    ws.append(cols)
    for r in cov["matrix"]:
        ws.append([("DERIVED" if r[c] else "") if c == "derived" else r.get(c, "") for c in cols])
    _style_sheet(ws, len(cols), None)
    ws2 = wb.create_sheet("Defects")
    dcols = ["key", "title", "category", "severity", "confidence", "status", "source", "seen_count", "last_seen", "file", "line", "rule_ref", "evidence"]
    ws2.append(dcols)
    for d in defects(db, project):
        ws2.append([d[c] for c in dcols])
    _style_sheet(ws2, len(dcols), None)
    if run:
        ws3 = wb.create_sheet(f"Run {run.id}")
        rcols = ["test", "status", "class", "reason", "attempts", "fix", "triage"]
        ws3.append(rcols)
        for r in run_report(db, project, run)["results"]:
            ws3.append([", ".join(r[c]) if isinstance(r[c], list) else r[c] for c in rcols])
        _style_sheet(ws3, len(rcols), None)
    usage = ai_usage(db, project)
    if usage:
        ws4 = wb.create_sheet("AI usage")
        ucols = list(usage[0].keys())
        ws4.append(ucols)
        for u in usage:
            ws4.append([u[c] for c in ucols])
        _style_sheet(ws4, len(ucols), None)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def requirements_doc(db: Session, project: Project, kind: str) -> tuple[str, bytes]:
    """Versioned BRD, business rules or pricing specification as a Word file (plan 7.4.5)."""
    import docx

    titles = {"requirement": "Business Requirements Document", "business_rule": "Business Rules", "pricing_rule": "Pricing Specification"}
    reqs = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.kind == kind, Requirement.status != "rejected").order_by(Requirement.key)))
    version = max([r.version for r in reqs] or [1])
    d = docx.Document()
    d.add_heading(f"{titles[kind]}: {project.name}", 0)
    d.add_paragraph(f"Client: {project.client or '-'}   Product: {project.product or '-'}   Version: {version}")
    if any(r.derived for r in reqs):
        d.add_paragraph("Items marked DERIVED were written from code, not from a business document. They need SME approval and must not be used as the test oracle for pricing where a rate manual exists.")
    modules: dict[str, list[Requirement]] = defaultdict(list)
    for r in reqs:
        modules[r.module or "General"].append(r)
    for module, items in modules.items():
        d.add_heading(module, 1)
        for r in items:
            d.add_heading(f"{r.key} {r.title}" + ("  [DERIVED]" if r.derived else ""), 2)
            d.add_paragraph(r.description)
            meta = f"Status: {r.status}. Source: {r.source_ref or '-'}."
            if r.derived:
                meta += f" Confidence: {r.confidence:.0%}."
            d.add_paragraph(meta).italic = True
            for k, v in (r.details or {}).items():
                if isinstance(v, list) and v and isinstance(v[0], list):
                    t = d.add_table(rows=0, cols=len(v[0]))
                    t.style = "Table Grid"
                    for row in v[:100]:
                        cells = t.add_row().cells
                        for i, val in enumerate(row[: len(cells)]):
                            cells[i].text = str(val)
                elif v:
                    d.add_paragraph(f"{k}: {v if isinstance(v, str) else ', '.join(map(str, v)) if isinstance(v, list) else v}", style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    name = f"{titles[kind].replace(' ', '_')}_v{version}.docx"
    return name, buf.getvalue()


def save_bytes(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path
