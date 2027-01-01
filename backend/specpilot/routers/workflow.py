"""The end-to-end workflow: agents, review gates G1 to G5, runs and reports (plan section 10)."""

from __future__ import annotations

import secrets as pysecrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, Header, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import runtime, wizard
from ..agents import automation, code_review, execution, exploration, requirements, scan, script_gen, test_design
from ..audit import record
from ..connectors import vcs
from ..db import get_db
from ..exports import excel, reports
from ..models import (
    AuditEvent, Environment, FrameworkProfile, Job, PageObject, Project, Repository, Requirement, Result, ReviewImport, Run,
    RuntimePrompt, Script, SuspectedDefect, TestCase, VCSAccount,
)
from ..security import read_secret, store_secret
from .common import progress_cb, project_or_404, run_job, to_dict

router = APIRouter(prefix="/api", tags=["workflow"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _xlsx(data: bytes, name: str) -> Response:
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


class StartIn(BaseModel):
    confirmed: bool = False


# ------------------------------------------------------------------ jobs and audit


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    from ..jobs import live

    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404, "Job not found")
    out = to_dict(j)
    if j.status in ("queued", "running", "waiting"):
        out.update(live(job_id))
    return out


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int, db: Session = Depends(get_db)):
    """Stop a running job and undo what it changed (database rows, generated files, a half-finished run)."""
    from ..jobs import request_cancel

    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404, "Job not found")
    if j.status not in ("queued", "running", "waiting"):
        raise HTTPException(409, f"The task has already ended ({j.status}).")
    # No database write here: the job may hold the write lock until it stops. The job records the cancel itself.
    request_cancel(job_id)
    return {"ok": True}


@router.get("/projects/{project_id}/jobs")
def list_jobs(project_id: int, db: Session = Depends(get_db)):
    from ..jobs import live

    return [{**to_dict(j), **(live(j.id) if j.status in ("queued", "running", "waiting") else {})} for j in db.scalars(select(Job).where(Job.project_id == project_id).order_by(Job.id.desc()).limit(50))]


@router.get("/projects/{project_id}/audit")
def audit(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(a) for a in db.scalars(select(AuditEvent).where((AuditEvent.project_id == project_id) | (AuditEvent.project_id.is_(None))).order_by(AuditEvent.id.desc()).limit(500))]


# ------------------------------------------------------------------ requirements and G1


class ReqUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    module: str | None = None
    feature: str | None = None
    kind: str | None = Field(None, pattern="^(requirement|business_rule|pricing_rule)$")
    status: str | None = Field(None, pattern="^(draft|approved|rejected)$")


class BulkStatus(BaseModel):
    ids: list[int]
    status: str = Field(pattern="^(draft|approved|rejected)$")


@router.post("/projects/{project_id}/requirements/generate")
def gen_requirements(project_id: int, source: str = "documents", body: StartIn | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    if source not in ("documents", "code", "exploration"):
        raise HTTPException(400, "source must be documents, code or exploration")
    confirmed = bool(body and body.confirmed)

    def work(db, project, ai, ctx):
        fn = {"documents": requirements.run_from_documents, "code": requirements.run_from_code, "exploration": requirements.run_from_exploration}[source]
        res = fn(db, project, ai, progress_cb(ctx))
        scan.remember_source(project, source)
        record(db, "requirements_generated", project.id, actor="agent", source=source, count=res["count"])
        return res

    return {"job_id": run_job(f"requirements_{source}", p.id, work, confirmed)}


@router.get("/projects/{project_id}/requirements")
def list_requirements(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(r) for r in db.scalars(select(Requirement).where(Requirement.project_id == project_id).order_by(Requirement.kind, Requirement.key))]


@router.put("/projects/{project_id}/requirements/{req_id}")
def update_requirement(project_id: int, req_id: int, body: ReqUpdate, db: Session = Depends(get_db)):
    r = db.get(Requirement, req_id)
    if not r or r.project_id != project_id:
        raise HTTPException(404, "Requirement not found")
    changed = {k: v for k, v in body.model_dump().items() if v is not None}
    for k, v in changed.items():
        setattr(r, k, v)
    if set(changed) - {"status"}:
        r.version += 1
    record(db, "requirement_updated", project_id, key=r.key, fields=list(changed))
    db.commit()
    return to_dict(r)


@router.post("/projects/{project_id}/requirements/status")
def bulk_requirements(project_id: int, body: BulkStatus, db: Session = Depends(get_db)):
    n = 0
    for r in db.scalars(select(Requirement).where(Requirement.project_id == project_id, Requirement.id.in_(body.ids))):
        r.status = body.status
        n += 1
    record(db, "G1_decision", project_id, status=body.status, count=n)
    db.commit()
    return {"updated": n}


@router.get("/projects/{project_id}/requirements/review.xlsx")
def export_requirements(project_id: int, db: Session = Depends(get_db)):
    rows = [{**to_dict(r), "derived": "DERIVED" if r.derived else "", "Decision": {"approved": "Approve", "rejected": "Reject"}.get(r.status, "")} for r in db.scalars(select(Requirement).where(Requirement.project_id == project_id))]
    data = excel.export_review(rows, ["key", "kind", "module", "feature", "title", "description", "derived", "confidence", "source_ref"], "G1 Requirements")
    return _xlsx(data, f"G1_requirements_project{project_id}.xlsx")


@router.post("/projects/{project_id}/requirements/review")
async def import_requirements(project_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    rows = excel.read_review(await file.read(), ["key"])
    stats = {"Approve": 0, "Modify": 0, "Reject": 0, "unknown": 0}
    for row in rows:
        r = db.scalar(select(Requirement).where(Requirement.project_id == project_id, Requirement.key == row.get("key", "")))
        if not r:
            stats["unknown"] += 1
            continue
        d = excel.normalize_decision(row.get("Decision", ""))
        if d == "Modify":
            for f in ("title", "description", "module", "feature"):
                if row.get(f) and row[f] != getattr(r, f):
                    setattr(r, f, row[f])
            r.version += 1
            r.status = "approved"
        elif d == "Approve":
            r.status = "approved"
        elif d == "Reject":
            r.status = "rejected"
        if d:
            stats[d] += 1
    db.add(ReviewImport(project_id=project_id, gate="G1", filename=file.filename or "", summary=stats))
    record(db, "G1_review_imported", project_id, **stats)
    db.commit()
    return stats


@router.get("/projects/{project_id}/requirements/document/{kind}")
def requirement_document(project_id: int, kind: str, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    if kind not in ("requirement", "business_rule", "pricing_rule"):
        raise HTTPException(400, "Unknown document kind")
    name, data = reports.requirements_doc(db, p, kind)
    return Response(data, media_type=DOCX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ test cases and G2


class CaseUpdate(BaseModel):
    title: str | None = None
    scenario: str | None = None
    test_type: str | None = None
    priority: str | None = None
    preconditions: str | None = None
    test_data: str | None = None
    steps: list[dict] | None = None
    expected: str | None = None
    automation_candidate: bool | None = None
    decision: str | None = Field(None, pattern="^(|Approve|Modify|Reject)$")
    comments: str | None = None


class BulkDecision(BaseModel):
    ids: list[int]
    decision: str = Field(pattern="^(|Approve|Modify|Reject)$")


@router.post("/projects/{project_id}/testcases/generate")
def gen_cases(project_id: int, body: StartIn | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)

    def work(db, project, ai, ctx):
        res = test_design.generate(db, project, ai, progress=progress_cb(ctx))
        record(db, "test_cases_generated", project.id, actor="agent", count=res["count"])
        return res

    return {"job_id": run_job("test_design", p.id, work, bool(body and body.confirmed))}


@router.get("/projects/{project_id}/testcases")
def list_cases(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(c) for c in db.scalars(select(TestCase).where(TestCase.project_id == project_id).order_by(TestCase.key))]


@router.put("/projects/{project_id}/testcases/{case_id}")
def update_case(project_id: int, case_id: int, body: CaseUpdate, db: Session = Depends(get_db)):
    c = db.get(TestCase, case_id)
    if not c or c.project_id != project_id:
        raise HTTPException(404, "Test case not found")
    for k, v in body.model_dump().items():
        if v is not None:
            setattr(c, k, v)
    if body.decision:
        c.status = "Approved" if body.decision in ("Approve", "Modify") else "Rejected"
    record(db, "test_case_updated", project_id, key=c.key, decision=c.decision)
    db.commit()
    scan.start_if_ready(db, project_or_404(db, project_id))
    return to_dict(c)


@router.post("/projects/{project_id}/testcases/decision")
def bulk_cases(project_id: int, body: BulkDecision, db: Session = Depends(get_db)):
    n = 0
    for c in db.scalars(select(TestCase).where(TestCase.project_id == project_id, TestCase.id.in_(body.ids))):
        c.decision = body.decision
        c.status = {"Approve": "Approved", "Modify": "Approved", "Reject": "Rejected"}.get(body.decision, "Draft")
        n += 1
    record(db, "G2_decision", project_id, decision=body.decision, count=n)
    db.commit()
    return {"updated": n, "scan_job_id": scan.start_if_ready(db, project_or_404(db, project_id))}


@router.get("/projects/{project_id}/testcases/export.xlsx")
def export_cases(project_id: int, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    cases = [to_dict(c) for c in db.scalars(select(TestCase).where(TestCase.project_id == project_id).order_by(TestCase.key))]
    if not cases:
        raise HTTPException(409, "There are no test cases yet. Generate them on the Inputs tab or the Test cases tab first.")
    tm = p.template_mapping or {}
    template = Path(tm["file"]) if tm.get("file") else None
    data = excel.export_test_cases(cases, template, tm.get("mapping"))
    record(db, "test_cases_exported", project_id, count=len(cases), template=bool(template))
    db.commit()
    return _xlsx(data, f"TestCases_{p.name.replace(' ', '_')}.xlsx")


@router.post("/projects/{project_id}/testcases/review")
async def import_cases(project_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    tm = p.template_mapping or {}
    rows = excel.read_review(await file.read(), ["TC ID", "tc id", "test case id", "id"], tm.get("mapping"))
    stats = {"Approve": 0, "Modify": 0, "Reject": 0, "unknown": 0, "no_decision": 0}
    for row in rows:
        key = row.get("TC ID") or row.get("key") or ""
        c = db.scalar(select(TestCase).where(TestCase.project_id == project_id, TestCase.key == key))
        if not c:
            stats["unknown"] += 1
            continue
        d = excel.normalize_decision(row.get("Decision", ""))
        if not d:
            stats["no_decision"] += 1
            continue
        stats[d] += 1
        c.decision = d
        c.comments = row.get("Comments", c.comments)
        c.status = "Rejected" if d == "Reject" else "Approved"
        if d == "Modify":
            title = row.get("Test Case Title", "").replace("[DERIVED] ", "")
            if title:
                c.title = title
            for col, field in (("Scenario", "scenario"), ("Test Type", "test_type"), ("Priority", "priority"), ("Preconditions", "preconditions"), ("Test Data", "test_data"), ("Expected Result", "expected")):
                if row.get(col):
                    setattr(c, field, row[col])
            if row.get("Steps"):
                c.steps = excel.parse_steps(row["Steps"])
    db.add(ReviewImport(project_id=project_id, gate="G2", filename=file.filename or "", summary=stats))
    record(db, "G2_review_imported", project_id, **stats)
    db.commit()
    return {**stats, "scan_job_id": scan.start_if_ready(db, p)}


@router.get("/projects/{project_id}/coverage")
def coverage(project_id: int, db: Session = Depends(get_db)):
    return reports.coverage(db, project_or_404(db, project_id))


# ------------------------------------------------------------------ suspected defects and G5


class DefectUpdate(BaseModel):
    status: str = Field(pattern="^(suspected|confirmed|rejected|fixed|reopened)$")
    comments: str = ""


@router.post("/projects/{project_id}/defects/review-code")
def run_code_review(project_id: int, body: StartIn | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)

    def work(db, project, ai, ctx):
        res = code_review.run(db, project, ai, progress_cb(ctx))
        record(db, "code_review_finished", project.id, actor="agent", findings=res["count"])
        return res

    return {"job_id": run_job("code_review", p.id, work, bool(body and body.confirmed))}


@router.get("/projects/{project_id}/defects")
def list_defects(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(d) for d in db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project_id).order_by(SuspectedDefect.id.desc()))]


@router.put("/projects/{project_id}/defects/{defect_id}")
def update_defect(project_id: int, defect_id: int, body: DefectUpdate, db: Session = Depends(get_db)):
    d = db.get(SuspectedDefect, defect_id)
    if not d or d.project_id != project_id:
        raise HTTPException(404, "Defect not found")
    d.status, d.comments = body.status, body.comments
    record(db, "G5_defect_triaged", project_id, key=d.key, status=d.status)
    db.commit()
    return to_dict(d)


@router.get("/projects/{project_id}/defects/review.xlsx")
def export_defects(project_id: int, db: Session = Depends(get_db)):
    rows = [{**to_dict(d), "Decision": {"confirmed": "Approve", "rejected": "Reject"}.get(d.status, "")} for d in db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project_id))]
    data = excel.export_review(rows, ["key", "title", "category", "severity", "confidence", "source", "file", "line", "rule_ref", "evidence", "status", "last_seen"], "G5 Defects")
    return _xlsx(data, f"G5_defects_project{project_id}.xlsx")


@router.post("/projects/{project_id}/defects/review")
async def import_defects(project_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    rows = excel.read_review(await file.read(), ["key"])
    stats = {"confirmed": 0, "rejected": 0, "unchanged": 0}
    for row in rows:
        d = db.scalar(select(SuspectedDefect).where(SuspectedDefect.project_id == project_id, SuspectedDefect.key == row.get("key", "")))
        dec = excel.normalize_decision(row.get("Decision", ""))
        if not d or not dec:
            stats["unchanged"] += 1
            continue
        d.status = "rejected" if dec == "Reject" else "confirmed"
        d.comments = row.get("Comments", d.comments)
        stats[d.status] += 1
    db.add(ReviewImport(project_id=project_id, gate="G5", filename=file.filename or "", summary=stats))
    record(db, "G5_review_imported", project_id, **stats)
    db.commit()
    return stats


# ------------------------------------------------------------------ framework and G3


class WizardIn(BaseModel):
    tool: str = ""
    language: str
    build_tool: str
    runner: str
    api_library: str = ""
    base_package: str = "com.specpilot.qa"
    otp_methods: dict[str, str] = {}


@router.get("/wizard/options")
def wizard_options(app_type: str, tool: str | None = None, language: str | None = None):
    return {**wizard.options(app_type, tool, language), "labels": wizard.LABELS, "otp_methods": wizard.OTP_METHODS}


@router.get("/projects/{project_id}/framework")
def get_framework(project_id: int, db: Session = Depends(get_db)):
    fp = script_gen.active_profile(db, project_or_404(db, project_id))
    return to_dict(fp) if fp else None


@router.post("/projects/{project_id}/framework/wizard")
def save_wizard(project_id: int, body: WizardIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    cfg = {**body.model_dump(), "app_type": p.app_type}
    if p.app_type == "api":
        cfg["tool"] = ""
    errors = wizard.validate(cfg)
    if errors:
        raise HTTPException(400, "; ".join(errors))
    data = {**cfg, "source": "wizard", "naming": {"page_suffix": "Page", "method_case": "snake_case" if body.language == "python" else "camelCase"}, "locator_strategy": ["data-testid", "id", "role"], "folders": {}, "base_classes": [], "utilities": []}
    fp = FrameworkProfile(project_id=p.id, source="wizard", data=data, confirmed=False)
    db.add(fp)
    for env in db.scalars(select(Environment).where(Environment.project_id == p.id)):
        if env.name in body.otp_methods:
            env.otp_method = body.otp_methods[env.name]
    record(db, "framework_wizard_saved", p.id, tool=cfg.get("tool"), language=cfg["language"], build=cfg["build_tool"], runner=cfg["runner"], api=cfg.get("api_library"))
    db.commit()
    return to_dict(fp)


@router.put("/projects/{project_id}/framework")
def edit_profile(project_id: int, data: dict, db: Session = Depends(get_db)):
    fp = script_gen.active_profile(db, project_or_404(db, project_id))
    if not fp:
        raise HTTPException(404, "No framework profile yet")
    fp.data = {**fp.data, **data}
    fp.confirmed = False
    db.commit()
    return to_dict(fp)


@router.post("/projects/{project_id}/framework/confirm")
def confirm_framework(project_id: int, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    fp = script_gen.active_profile(db, p)
    if not fp:
        raise HTTPException(400, "Run framework analysis or the wizard first")
    if fp.source == "wizard":
        errors = wizard.validate({**fp.data, "app_type": p.app_type})
        if errors:
            raise HTTPException(400, "; ".join(errors))
    fp.confirmed = True
    n = exploration.regenerate(db, p, fp.data)
    record(db, "G3_framework_confirmed", p.id, source=fp.source, tool=fp.data.get("tool"), language=fp.data.get("language"), pages_regenerated=n)
    db.commit()
    return to_dict(fp)


# ------------------------------------------------------------------ exploration


class ExploreIn(BaseModel):
    url: str = ""
    max_pages: int = Field(25, ge=1, le=60)
    fill_forms: bool = True
    submit_forms: bool = False
    confirmed: bool = False


@router.post("/projects/{project_id}/explore")
def explore(project_id: int, body: ExploreIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    url = body.url or p.app_url
    if not url:
        raise HTTPException(400, "Give the application URL")
    envs = list(db.scalars(select(Environment).where(Environment.project_id == p.id)))
    ok, why, _ = exploration.is_allowed(url, envs)
    if not ok:
        raise HTTPException(400, why)

    def work(db, project, ai, ctx):
        fp = script_gen.active_profile(db, project)
        ex = exploration.Explorer(db, project, ai, body.max_pages, body.fill_forms, body.submit_forms, progress_cb(ctx))
        return ex.run(url, fp.data if fp else {})

    return {"job_id": run_job("exploration", p.id, work, body.confirmed)}


@router.get("/projects/{project_id}/pages")
def pages(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(po) for po in db.scalars(select(PageObject).where(PageObject.project_id == project_id).order_by(PageObject.id))]


@router.get("/projects/{project_id}/pages/{page_id}/screenshot")
def page_shot(project_id: int, page_id: int, db: Session = Depends(get_db)):
    po = db.get(PageObject, page_id)
    if not po or po.project_id != project_id or not po.checks.get("screenshot"):
        raise HTTPException(404, "No screenshot")
    return FileResponse(po.checks["screenshot"], media_type="image/png")


# ------------------------------------------------------------------ scripts and G4


class PRIn(BaseModel):
    title: str = "AutoQA Studio: generated page objects and tests"
    branch: str = ""


@router.post("/projects/{project_id}/scripts/generate")
def gen_scripts(project_id: int, body: StartIn | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)

    if script_gen.own_folder(p):
        raise HTTPException(409, "This project has its own automation repository. Use Start automation on the Automation tab: it creates the branch before it writes scripts.")

    def work(db, project, ai, ctx):
        from ..jobs import snapshot_dir

        ctx.on_cancel(snapshot_dir(script_gen.workspace(project)))  # Cancel puts the framework files back as they were
        res = script_gen.generate(db, project, ai, progress_cb(ctx))
        record(db, "scripts_generated", project.id, actor="agent", files=res["files"], syntax_failures=res["syntax_failures"])
        return res

    return {"job_id": run_job("script_generation", p.id, work, bool(body and body.confirmed))}


@router.get("/projects/{project_id}/scripts")
def list_scripts(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(s) for s in db.scalars(select(Script).where(Script.project_id == project_id).order_by(Script.kind, Script.path))]


class VersionIn(BaseModel):
    use: str = Field(pattern="^(new|mine)$")


@router.get("/projects/{project_id}/scripts/{script_id}/diff")
def script_diff(project_id: int, script_id: int, db: Session = Depends(get_db)):
    """What changes when the newer generated version replaces the edited file."""
    import difflib

    s = db.get(Script, script_id)
    if not s or s.project_id != project_id:
        raise HTTPException(404, "File not found")
    new = (s.quality or {}).get("pending_code")
    if new is None:
        return {"path": s.path, "diff": ""}
    return {"path": s.path, "diff": "\n".join(difflib.unified_diff(s.code.splitlines(), new.splitlines(), "your version", "new version", lineterm=""))}


@router.post("/projects/{project_id}/scripts/{script_id}/version")
def choose_script_version(project_id: int, script_id: int, body: VersionIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    s = db.get(Script, script_id)
    if not s or s.project_id != project_id:
        raise HTTPException(404, "File not found")
    script_gen.choose_version(db, p, s, body.use)
    record(db, "script_version_chosen", project_id, path=s.path, use=body.use)
    db.commit()
    return to_dict(s)


@router.post("/projects/{project_id}/requirements/{req_id}/proposed")
def choose_requirement_wording(project_id: int, req_id: int, body: VersionIn, db: Session = Depends(get_db)):
    """The source now says something else. Take the new wording or keep the current one."""
    r = db.get(Requirement, req_id)
    if not r or r.project_id != project_id:
        raise HTTPException(404, "Requirement not found")
    new = r.proposed or {}
    if not new:
        raise HTTPException(409, "There is no new wording waiting for this requirement.")
    if body.use == "new":
        r.title, r.description = new.get("title") or r.title, new.get("description") or ""
        r.details, r.source_ref = new.get("details") or r.details, new.get("source_ref") or r.source_ref
        r.version += 1
    r.generated, r.proposed = {"title": new.get("title", ""), "description": new.get("description", "")}, {}
    record(db, "requirement_wording_chosen", project_id, key=r.key, use=body.use)
    db.commit()
    return to_dict(r)


@router.post("/projects/{project_id}/scripts/approve")
def approve_scripts(project_id: int, db: Session = Depends(get_db)):
    n = 0
    for s in db.scalars(select(Script).where(Script.project_id == project_id, Script.status == "draft")):
        s.status = "approved"
        n += 1
    record(db, "G4_scripts_approved", project_id, count=n)
    db.commit()
    return {"approved": n}


@router.get("/projects/{project_id}/scripts/download")
def download_scripts(project_id: int, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    path = script_gen.zip_workspace(p)
    return FileResponse(path, filename=f"{p.name.replace(' ', '_')}_tests.zip", media_type="application/zip")


@router.post("/projects/{project_id}/scripts/pull-request")
def pull_request(project_id: int, body: PRIn, db: Session = Depends(get_db)):
    """Generated code reaches the QA repo only through a pull request (gate G4)."""
    p = project_or_404(db, project_id)
    repo = db.scalar(select(Repository).where(Repository.project_id == p.id, Repository.role == "qa"))
    if not repo:
        raise HTTPException(400, "Connect a QA repo first, or download the tests as a zip")
    acct = db.get(VCSAccount, repo.account_id) if repo.account_id else None
    token = read_secret(db, acct.token_secret_id) if acct and vcs.account_matches(acct.provider, acct.host, repo.url) else None
    if not token:
        raise HTTPException(400, "Sign in to the QA repo's provider first")
    scripts = list(db.scalars(select(Script).where(Script.project_id == p.id)))
    if not scripts:
        raise HTTPException(400, "Generate scripts first")
    branch = body.branch or f"specpilot/tests-{pysecrets.token_hex(3)}"
    root = script_gen.workspace(p)
    clone_dir = root.parent / f"pr-{p.id}"
    try:
        vcs.clone(repo.url, clone_dir, repo.provider, token, repo.branch)
        files = [s.path for s in scripts]
        vcs.push_branch(clone_dir, root, files, branch, body.title, repo.provider, token)
        base = repo.branch or vcs.default_branch(repo.provider, repo.url, token)
        cov = reports.coverage(db, p)
        body_md = (f"Generated by AutoQA Studio for {p.name}.\n\n- Files: {len(files)}\n- Approved test cases: {sum(len(s.test_case_keys) for s in scripts)}\n"
                   f"- Requirement coverage: {cov['coverage_pct']}%\n\nReview gate G4: check page objects and scripts before merging. Credentials are read from environment variables.")
        url = vcs.create_pull_request(repo.provider, repo.url, token, branch, base, body.title, body_md)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Pull request failed: {str(exc)[:500]}") from exc
    for s in scripts:
        s.status = "in_pr"
    record(db, "G4_pull_request_opened", p.id, url=url, branch=branch, files=len(scripts))
    db.commit()
    return {"url": url, "branch": branch}


# ------------------------------------------------------------------ runs


class RunIn(BaseModel):
    environment_id: int | None = None
    reruns: int = Field(3, ge=1, le=10)
    install: bool = True
    docker: bool = False
    unattended: bool = False


class TriageIn(BaseModel):
    triage_status: str = Field(pattern="^(open|confirmed|quarantined|resolved)$")
    note: str = ""


@router.post("/projects/{project_id}/runs")
def start_run(project_id: int, body: RunIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    try:
        automation.check_open(p)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    run = Run(project_id=p.id, environment_id=body.environment_id, reruns=body.reruns, status="queued")
    db.add(run)
    db.commit()
    run_id = run.id

    def work(db, project, ai, ctx):
        def undo_run() -> None:
            execution.remove_run(run_id)  # so the Runs list is as it was before

        ctx.on_cancel(undo_run)
        r = db.get(Run, run_id)
        try:
            return execution.execute(db, project, r, ai, install=body.install, use_docker=body.docker, unattended=body.unattended, progress=progress_cb(ctx))
        except Exception:
            r.status = "failed"
            db.commit()
            raise

    job = run_job("execution", p.id, work, run_ref=f"run-{run_id}")
    return {"run_id": run_id, "job_id": job}


@router.get("/projects/{project_id}/runs")
def list_runs(project_id: int, db: Session = Depends(get_db)):
    return [to_dict(r, exclude={"log"}) for r in db.scalars(select(Run).where(Run.project_id == project_id).order_by(Run.id.desc()))]


@router.get("/projects/{project_id}/runs/{run_id}")
def get_run(project_id: int, run_id: int, db: Session = Depends(get_db)):
    r = db.get(Run, run_id)
    if not r or r.project_id != project_id:
        raise HTTPException(404, "Run not found")
    return {**to_dict(r), "results": [to_dict(x) for x in db.scalars(select(Result).where(Result.run_id == r.id))]}


@router.put("/projects/{project_id}/results/{result_id}")
def triage(project_id: int, result_id: int, body: TriageIn, db: Session = Depends(get_db)):
    res = db.get(Result, result_id)
    run = db.get(Run, res.run_id) if res else None
    if not res or not run or run.project_id != project_id:
        raise HTTPException(404, "Result not found")
    res.triage_status = body.triage_status
    if body.note:
        res.fix_note = (res.fix_note + "\n" if res.fix_note else "") + body.note
    record(db, "G5_result_triaged", project_id, test=res.test_name, status=body.triage_status)
    db.commit()
    return to_dict(res)


# ------------------------------------------------------------------ runtime prompts (7.13)


class AnswerIn(BaseModel):
    value: str = Field(min_length=1, max_length=500)
    save: bool = False


class RunnerRequestIn(BaseModel):
    site: str
    field_type: str = Field("otp", pattern="^(username|password|otp|security_answer)$")
    reason: str = ""


@router.get("/prompts")
def pending_prompts(db: Session = Depends(get_db)):
    return [to_dict(p) for p in db.scalars(select(RuntimePrompt).where(RuntimePrompt.status == "pending").order_by(RuntimePrompt.id))]


@router.post("/prompts/{prompt_id}/answer")
def answer_prompt(prompt_id: int, body: AnswerIn, db: Session = Depends(get_db)):
    p = db.get(RuntimePrompt, prompt_id)
    if not p or p.status != "pending":
        raise HTTPException(404, "This prompt is no longer waiting")
    if body.save and p.field_type in ("username", "password"):
        env = db.scalar(select(Environment).where(Environment.project_id == p.project_id, Environment.name == p.environment))
        if env:
            from ..models import TestAccountRef

            acct = db.scalar(select(TestAccountRef).where(TestAccountRef.environment_id == env.id)) or TestAccountRef(environment_id=env.id, label="Saved at runtime")
            sec = store_secret(db, p.field_type, f"{env.name}:{p.field_type}", body.value, project_id=p.project_id, environment_id=env.id)
            setattr(acct, f"{p.field_type}_secret_id", sec.id)
            db.add(acct)
            p.save_requested = True
    runtime.answer(p.id, body.value)
    record(db, "runtime_prompt_answered", p.project_id, prompt_id=p.id, field_type=p.field_type, saved=p.save_requested)
    db.commit()
    return {"ok": True}


@router.post("/prompts/{prompt_id}/cancel")
def cancel_prompt(prompt_id: int, db: Session = Depends(get_db)):
    p = db.get(RuntimePrompt, prompt_id)
    if p and p.status == "pending":
        p.status = "cancelled"
        runtime.cancel(p.id)
        record(db, "runtime_prompt_cancelled", p.project_id, prompt_id=p.id)
        db.commit()
    return {"ok": True}


@router.post("/runtime/requests")
def runner_request(body: RunnerRequestIn, x_specpilot_run_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Called by generated frameworks during a AutoQA Studio run to ask for an OTP."""
    info = runtime.run_token_info(x_specpilot_run_token)
    if not info:
        raise HTTPException(401, "Unknown run token")
    p = runtime.create(db, info["project_id"], body.site, body.field_type, body.reason or "Requested by the test runner", environment=info["environment"], run_ref="run", timeout=info["timeout"])
    db.commit()
    return {"id": p.id, "timeout_seconds": p.timeout_seconds}


@router.get("/runtime/requests/{prompt_id}/value")
def runner_value(prompt_id: int, x_specpilot_run_token: str = Header(default=""), db: Session = Depends(get_db)):
    if not runtime.run_token_info(x_specpilot_run_token):
        raise HTTPException(401, "Unknown run token")
    p = db.get(RuntimePrompt, prompt_id)
    if not p:
        raise HTTPException(404, "Unknown request")
    if p.status in ("timeout", "cancelled"):
        raise HTTPException(410, "Request expired")
    value = runtime.take(prompt_id)
    if value is None:
        return Response(status_code=204)
    p.status = "answered"
    db.commit()
    return {"value": value}


# ------------------------------------------------------------------ reports


@router.get("/projects/{project_id}/reports/html", response_class=HTMLResponse)
def report_html(project_id: int, run_id: int | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    return reports.html_report(db, p, db.get(Run, run_id) if run_id else None)


@router.get("/projects/{project_id}/reports/xlsx")
def report_xlsx(project_id: int, run_id: int | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    return _xlsx(reports.excel_report(db, p, db.get(Run, run_id) if run_id else None), f"AutoQAStudio_report_{p.id}.xlsx")


@router.get("/projects/{project_id}/reports/pdf")
def report_pdf(project_id: int, run_id: int | None = None, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    content = reports.html_report(db, p, db.get(Run, run_id) if run_id else None)
    try:
        pdf = reports.pdf_from_html(content)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"PDF export needs a browser: {exc}") from exc
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="AutoQAStudio_report_{p.id}.pdf"'})


@router.get("/projects/{project_id}/runs/{run_id}/report", response_class=HTMLResponse)
def execution_report(project_id: int, run_id: int, download: bool = False, db: Session = Depends(get_db)):
    """Every test case with its steps, logs and last page, as one file that can be shared."""
    from ..exports import run_report

    p = project_or_404(db, project_id)
    run = db.get(Run, run_id)
    if not run or run.project_id != p.id:
        raise HTTPException(404, "Run not found")
    headers = {"Content-Disposition": f'attachment; filename="AutoQAStudio_run_{run.id}.html"'} if download else {}
    return HTMLResponse(run_report.build(db, p, run), headers=headers)


@router.get("/projects/{project_id}/reports/summary")
def report_summary(project_id: int, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    last = db.scalar(select(Run).where(Run.project_id == p.id).order_by(Run.id.desc()))
    return {"coverage": reports.coverage(db, p), "defects": reports.defects(db, p), "ai": reports.ai_usage(db, p), "last_run": reports.run_report(db, p, last) if last else None}


# ------------------------------------------------------------------ one-click test case generation


class AutoGenIn(BaseModel):
    url: str = ""
    panel: bool = True
    max_pages: int = Field(25, ge=1, le=60)
    auto_approve: bool = False
    confirmed: bool = False


@router.post("/projects/{project_id}/autogen")
def autogen(project_id: int, body: AutoGenIn, db: Session = Depends(get_db)):
    """Pick the best source and generate requirements, then test cases.

    1. Requirement documents, if any are uploaded.
    2. Otherwise the running app, explored with the stored test account (requirements labelled DERIVED).
    3. Otherwise the dev repo implementation (DERIVED).
    With documents or the app, a dev repo is scanned against the approved test cases afterwards.
    Requirements stay drafts for review at G1 unless auto_approve is set.
    """
    from ..models import Document, PageObject, Repository, Requirement

    p = project_or_404(db, project_id)
    docs = db.scalar(select(Document.id).where(Document.project_id == p.id, Document.role.in_(["requirements", "rate_table"])))
    dev = db.scalar(select(Repository).where(Repository.project_id == p.id, Repository.role == "dev"))
    envs = list(db.scalars(select(Environment).where(Environment.project_id == p.id)))
    url = body.url or p.app_url or (envs[0].base_url if envs else "")
    source = "documents" if docs else "exploration" if url or not dev else "code"
    if source == "code" and dev.status != "indexed":
        raise HTTPException(400, f"The dev repo is {dev.status or 'not indexed'} yet. Wait for indexing to finish, then try again.")
    if source == "exploration":
        if not url:
            raise HTTPException(400, "No documents, no dev repo and no app URL. Add one of them first.")
        ok, why, _ = exploration.is_allowed(url, envs)
        if not ok:
            raise HTTPException(400, why + " Add the app URL as a test environment in the section above.")

    p.settings = {**(p.settings or {}), "agent_panel": body.panel}
    db.commit()

    def work(db, project, ai, ctx):
        cb = progress_cb(ctx)
        out = {"source": source, "ai": not ai.is_offline("test_design")}
        if source == "exploration":
            cb(5, "Exploring the application")
            fp = script_gen.active_profile(db, project)
            ex = exploration.Explorer(db, project, ai, body.max_pages, True, False, lambda pct, m="": cb(5 + int(pct * 0.45) if pct >= 0 else pct, m))
            res = ex.run(url, fp.data if fp else {})
            out["pages"] = res.get("pages", 0)
            out["notes"] = res.get("notes", []) + res.get("warnings", [])
            if not db.scalar(select(PageObject.id).where(PageObject.project_id == project.id)):
                raise ValueError("The exploration found no pages. Check the app URL and the test account, then try again.")
        cb(55, "Writing requirements")
        fn = {"documents": requirements.run_from_documents, "code": requirements.run_from_code, "exploration": requirements.run_from_exploration}[source]
        res = fn(db, project, ai, lambda pct, m="": cb(55 + int(pct * 0.2), m))
        out["requirements"] = res["count"]
        if res.get("panel", {}).get("used"):
            out["requirements_panel"] = {k: res["panel"].get(k) for k in ("floor", "proposed", "kept", "dropped")}
        scan.remember_source(project, source)
        record(db, "requirements_generated", project.id, actor="agent", source=source, count=res["count"])
        if not body.auto_approve:
            out["stage"] = "review_requirements"
            return out
        drafts = list(db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.status == "draft")))
        for r in drafts:
            r.status = "approved"
        record(db, "G1_auto_approved", project.id, actor="user", count=len(drafts), source=source)
        db.flush()
        cb(80, "Designing test cases")
        tc = test_design.generate(db, project, ai, progress=lambda pct, m="": cb(80 + int(pct * 0.2), m))
        record(db, "test_cases_generated", project.id, actor="agent", count=tc["count"])
        out["test_cases"] = tc["count"]
        if tc.get("panel", {}).get("used"):
            out["test_cases_panel"] = {k: tc["panel"].get(k) for k in ("proposed", "kept", "dropped", "agents")}
        out["stage"] = "review_test_cases"
        return out

    return {"job_id": run_job("autogen", p.id, work, body.confirmed), "source": source}
