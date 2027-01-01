"""Projects, inputs, environments, documents and test accounts (plan section 5)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import record
from ..config import settings
from ..db import get_db
from ..exports.excel import auto_map, read_template_headers
from ..ingestion.documents import kind_for, parse_document
from ..ingestion.postman import load_collection, load_environment, masked_environment
from ..models import (
    Document, Environment, FrameworkProfile, Job, Project, Repository, Requirement, Result, Run, Script, Secret,
    SuspectedDefect, TestAccountRef, TestCase,
)
from ..security import store_secret
from .common import project_or_404, to_dict

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    client: str = ""
    product: str = ""
    domain: str = "generic"
    app_type: str = Field("web", pattern="^(web|api|both)$")
    app_url: str = ""


class EnvironmentIn(BaseModel):
    name: str
    base_url: str = Field(pattern=r"^https?://")
    kind: str = Field("test", pattern="^(test|qa|staging|dev|uat)$")
    otp_method: str = Field("manual", pattern="^(manual|totp|mailbox|none)$")
    otp_wait_seconds: int = Field(180, ge=30, le=1800)
    max_login_attempts: int = Field(2, ge=1, le=5)
    # Full journeys (place order, pay with a sandbox card). None means: on for test, QA and dev, off for staging and UAT.
    allow_irreversible: bool | None = None


def default_irreversible(kind: str) -> bool:
    return kind in ("test", "qa", "dev")


class AccountIn(BaseModel):
    label: str = "Test user"
    username: str = ""
    password: str = ""
    totp_secret: str = ""
    storage_state: str = ""
    storage_state_days: int = 7
    # Sandbox payment card. Only published test cards are accepted (see payments.py).
    card_number: str = ""
    card_expiry: str = ""
    card_cvv: str = ""
    card_name: str = ""


@router.get("")
def list_projects(include_archived: bool = False, db: Session = Depends(get_db)):
    out = [to_dict(p) for p in db.scalars(select(Project).order_by(Project.id.desc()))]
    out = out if include_archived else [p for p in out if not (p.get("settings") or {}).get("archived")]
    for p in out:
        p["overview"] = _overview(db, p["id"])
    return out


def _overview(db: Session, pid: int) -> dict:
    """Counts shown on the dashboard card."""
    from sqlalchemy import func

    from ..models import PageObject, Requirement, Run, TestCase

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(model.project_id == pid, *where)) or 0

    last = db.scalar(select(Run).where(Run.project_id == pid).order_by(Run.id.desc()).limit(1))
    s = (last.summary or {}) if last else {}
    return {
        "screens": count(PageObject),
        "requirements": count(Requirement),
        "test_cases": count(TestCase),
        "approved_cases": count(TestCase, TestCase.status == "Approved"),
        "last_run": {"status": last.status, "total": s.get("total", 0), "passed": s.get("passed", 0), "failed": s.get("failed", 0),
                     "skipped": s.get("skipped", 0), "at": (last.finished_at or last.created_at).isoformat() if (last.finished_at or last.created_at) else ""} if last else None,
    }


@router.post("")
def create_project(body: ProjectIn, db: Session = Depends(get_db)):
    p = Project(**body.model_dump())
    db.add(p)
    db.flush()
    if body.app_url:
        _maybe_env_from_url(db, p, body.app_url)
    record(db, "project_created", p.id, name=p.name)
    db.commit()
    return to_dict(p)


def _maybe_env_from_url(db: Session, p: Project, url: str) -> None:
    host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    kind = next((k for k in ("staging", "uat", "qa", "test", "dev") if k in host), "")
    exists = db.scalar(select(Environment).where(Environment.project_id == p.id, Environment.base_url == url))
    if not exists and kind:
        k = "test" if kind == "dev" else kind
        db.add(Environment(project_id=p.id, name=kind.upper(), base_url=url, kind=k, allow_irreversible=default_irreversible(k)))


@router.get("/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    return {**to_dict(p), "state": state(db, p)}


@router.put("/{project_id}")
def update_project(project_id: int, body: ProjectIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    keep = {k: v for k, v in (p.settings or {}).items() if k in ("archived", "login_flow")}
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    if keep and hasattr(p, "settings"):
        p.settings = {**(p.settings or {}), **keep}
    record(db, "project_updated", p.id)
    db.commit()
    return to_dict(p)


class ArchiveIn(BaseModel):
    archived: bool = True


@router.put("/{project_id}/archive")
def archive_project(project_id: int, body: ArchiveIn, db: Session = Depends(get_db)):
    """Remove a project from the dashboard (or bring it back). Nothing is deleted."""
    p = project_or_404(db, project_id)
    p.settings = {**(p.settings or {}), "archived": body.archived}
    record(db, "project_archived" if body.archived else "project_restored", p.id)
    db.commit()
    return {"ok": True, "archived": body.archived}


@router.delete("/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    """Delete a project completely: its records, secrets, uploads, cloned repos, workspaces and screenshots."""
    from .. import models as m

    p = project_or_404(db, project_id)
    name = p.name
    run_ids = list(db.scalars(select(m.Run.id).where(m.Run.project_id == p.id)))
    env_ids = list(db.scalars(select(m.Environment.id).where(m.Environment.project_id == p.id)))
    if run_ids:
        db.query(m.Result).filter(m.Result.run_id.in_(run_ids)).delete(synchronize_session=False)
    if env_ids:
        db.query(m.TestAccountRef).filter(m.TestAccountRef.environment_id.in_(env_ids)).delete(synchronize_session=False)
        db.query(m.Secret).filter(m.Secret.environment_id.in_(env_ids)).delete(synchronize_session=False)
    for model in (m.Run, m.Script, m.PageObject, m.FrameworkProfile, m.SuspectedDefect, m.TestCase, m.Requirement, m.RuntimePrompt,
                  m.ReviewImport, m.AICallLog, m.Budget, m.TaskModelSetting, m.Job, m.Secret, m.Environment, m.Document, m.Repository, m.AuditEvent):
        db.query(model).filter(model.project_id == p.id).delete(synchronize_session=False)
    db.delete(p)
    for sub in ("uploads", "repos", "workspaces", "artifacts", "automation"):
        shutil.rmtree(settings.data_dir / sub / f"project-{project_id}", ignore_errors=True)
    shutil.rmtree(settings.data_dir / "workspaces" / f"pr-{project_id}", ignore_errors=True)
    record(db, "project_deleted", None, deleted_project_id=project_id, name=name)
    db.commit()
    return {"ok": True}


def state(db: Session, p: Project) -> dict:
    """Workflow state and gate status (plan section 10)."""
    count = lambda model, *conds: db.scalar(select(func.count()).select_from(model).where(model.project_id == p.id, *conds)) or 0  # noqa: E731
    docs = count(Document, Document.role.in_(["requirements", "rate_table"]))
    dev = db.scalar(select(Repository).where(Repository.project_id == p.id, Repository.role == "dev"))
    qa = db.scalar(select(Repository).where(Repository.project_id == p.id, Repository.role == "qa"))
    postman = count(Document, Document.role == "postman")
    req_total = count(Requirement)
    req_approved = count(Requirement, Requirement.status == "approved")
    req_draft = count(Requirement, Requirement.status == "draft")
    derived_draft = count(Requirement, Requirement.status == "draft", Requirement.derived.is_(True))
    tc_total = count(TestCase)
    tc_decided = count(TestCase, TestCase.decision != "")
    tc_approved = count(TestCase, TestCase.decision.in_(["Approve", "Modify"]))
    fp = db.scalar(select(FrameworkProfile).where(FrameworkProfile.project_id == p.id).order_by(FrameworkProfile.id.desc()))
    scripts = count(Script)
    scripts_pr = count(Script, Script.status == "in_pr")
    runs = db.scalar(select(Run).where(Run.project_id == p.id).order_by(Run.id.desc()))
    open_results = 0
    if runs:
        open_results = db.scalar(select(func.count()).select_from(Result).where(Result.run_id == runs.id, Result.status.in_(["failed", "flaky", "needs_human"]), Result.triage_status == "open")) or 0
    suspected = count(SuspectedDefect, SuspectedDefect.status.in_(["suspected", "reopened"]))
    envs = count(Environment)
    from ..jobs import live

    jobs = [{**to_dict(j), **live(j.id)} for j in db.scalars(select(Job).where(Job.project_id == p.id, Job.status.in_(["queued", "running", "waiting"])))]
    from ..models import PageObject

    explored = count(PageObject)
    inputs_ok = bool(docs or dev or explored)
    errors = []
    if not inputs_ok:
        errors.append("Add a requirement document or a dev repo, or explore the application, before test design.")
    if p.app_type in ("api", "both") and not postman:
        errors.append("API testing needs a Postman collection.")
    if p.app_url and not envs:
        errors.append("Add the app URL's environment to the allowlist (test, QA or staging).")
    from ..agents import automation, scan

    auto = automation.config(p)
    return {
        "scan": scan.state(db, p),
        "automation": {k: auto.get(k) for k in ("mode", "branch", "phase", "stable", "run_id")},
        "inputs": {"documents": docs, "dev_repo": bool(dev), "dev_repo_status": dev.status if dev else "", "qa_repo": bool(qa), "qa_repo_status": qa.status if qa else "", "postman": postman, "environments": envs, "explored_pages": explored, "ok": inputs_ok, "errors": errors},
        "G1": {"total": req_total, "approved": req_approved, "pending": req_draft, "derived_pending": derived_draft, "passed": req_approved > 0 and derived_draft == 0},
        "G2": {"total": tc_total, "decided": tc_decided, "approved": tc_approved, "passed": tc_total > 0 and tc_decided == tc_total and tc_approved > 0},
        "G3": {"profile": bool(fp), "source": fp.source if fp else "", "passed": bool(fp and fp.confirmed)},
        "G4": {"scripts": scripts, "in_pr": scripts_pr, "passed": scripts > 0 and (scripts_pr > 0 or count(Script, Script.status == "approved") > 0)},
        "G5": {"suspected_defects": suspected, "open_failures": open_results, "last_run": runs.id if runs else None, "passed": bool(runs) and open_results == 0 and suspected == 0},
        "jobs": jobs,
    }


# ------------------------------------------------------------------ documents


@router.get("/{project_id}/documents")
def list_documents(project_id: int, db: Session = Depends(get_db)):
    project_or_404(db, project_id)
    out = []
    for d in db.scalars(select(Document).where(Document.project_id == project_id)):
        x = to_dict(d, exclude={"sections", "path"})
        x["section_count"] = len(d.sections or [])
        x["preview"] = [{"heading": s["heading"], "ref": s["ref"], "text": s["text"][:300]} for s in (d.sections or [])[:30]]
        out.append(x)
    return out


@router.post("/{project_id}/documents")
async def upload_documents(project_id: int, files: list[UploadFile] = File(...), role: str = Form("requirements"), db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    if role not in ("requirements", "rate_table", "postman", "postman_env", "template", "coding_rules"):
        raise HTTPException(400, "Unknown document role")
    folder = settings.data_dir / "uploads" / f"project-{p.id}"
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        name = Path(f.filename or "upload").name
        if role in ("postman", "postman_env") and not name.lower().endswith(".json"):
            raise HTTPException(400, f"{name}: Postman files must be JSON")
        if role == "template" and not name.lower().endswith((".xlsx", ".xlsm")):
            raise HTTPException(400, f"{name}: the template must be an Excel file")
        if role in ("requirements", "rate_table", "coding_rules") and not kind_for(name):
            raise HTTPException(400, f"{name}: unsupported type. Use PDF, DOCX, XLSX, MD or TXT.")
        dest = folder / f"{len(list(folder.iterdir())) + 1:03d}-{name}"
        with dest.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        sections: list = []
        kind = kind_for(name) or "json"
        try:
            if role in ("requirements", "rate_table", "coding_rules"):
                kind, sections = parse_document(dest)
            elif role == "postman":
                coll = load_collection(dest)
                sections = [{"heading": r["folder"] + " / " + r["name"], "level": 2, "text": f"{r['method']} {r['url']}", "tables": [], "ref": name} for r in coll["requests"]]
            elif role == "postman_env":
                env = masked_environment(load_environment(dest))
                sections = [{"heading": env["name"], "level": 1, "text": "\n".join(f"{k} = {v}" for k, v in env["values"].items()), "tables": [], "ref": name}]
            elif role == "template":
                info = read_template_headers(dest)
                p.template_mapping = {"file": str(dest), "headers": info["headers"], "mapping": auto_map(info["headers"])}
        except Exception as exc:  # noqa: BLE001
            dest.unlink(missing_ok=True)
            raise HTTPException(400, f"{name}: could not read the file ({exc})") from exc
        if role in ("postman", "postman_env", "template"):
            for old in db.scalars(select(Document).where(Document.project_id == p.id, Document.role == role)):
                Path(old.path).unlink(missing_ok=True)
                db.delete(old)
        d = Document(project_id=p.id, filename=name, kind=kind, path=str(dest), sections=sections, role=role)
        db.add(d)
        db.flush()
        record(db, "document_uploaded", p.id, filename=name, role=role, sections=len(sections))
        saved.append(to_dict(d, exclude={"sections", "path"}))
    db.commit()
    return saved


@router.delete("/{project_id}/documents/{doc_id}")
def delete_document(project_id: int, doc_id: int, db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d or d.project_id != project_id:
        raise HTTPException(404, "Document not found")
    Path(d.path).unlink(missing_ok=True)
    if d.role == "template":
        p = project_or_404(db, project_id)
        p.template_mapping = {}
    db.delete(d)
    db.commit()
    return {"ok": True}


class MappingIn(BaseModel):
    mapping: dict[str, str]


@router.put("/{project_id}/template-mapping")
def set_mapping(project_id: int, body: MappingIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    if not p.template_mapping:
        raise HTTPException(400, "Upload a template first")
    p.template_mapping = {**p.template_mapping, "mapping": body.mapping}
    db.commit()
    return p.template_mapping


# ------------------------------------------------------------------ environments and accounts


@router.get("/{project_id}/environments")
def list_envs(project_id: int, db: Session = Depends(get_db)):
    project_or_404(db, project_id)
    out = []
    for e in db.scalars(select(Environment).where(Environment.project_id == project_id)):
        x = to_dict(e)
        acct = db.scalar(select(TestAccountRef).where(TestAccountRef.environment_id == e.id))
        x["account"] = {"label": acct.label, "username": bool(acct.username_secret_id), "password": bool(acct.password_secret_id), "totp": bool(acct.totp_secret_id), "storage_state": bool(acct.storage_state_secret_id)} if acct else None
        card = db.scalar(select(Secret).where(Secret.environment_id == e.id, Secret.kind == "payment_card"))
        if card:
            from ..payments import masked, unpack
            from ..security import read_secret

            c = unpack(read_secret(db, card.id))
            x["card"] = masked(c.get("number", ""))
            x["card_info"] = {"expiry": bool(c.get("expiry")), "cvv": bool(c.get("cvv")), "name": bool(c.get("name"))}
        else:
            x["card"] = ""
            x["card_info"] = None
        if acct and acct.username_secret_id:
            from ..security import read_secret as _rs

            u = _rs(db, acct.username_secret_id) or ""
            x["account"]["username_hint"] = (u[:2] + "*" * max(len(u) - 2, 2)) if u else ""
        out.append(x)
    return out


@router.post("/{project_id}/environments")
def add_env(project_id: int, body: EnvironmentIn, db: Session = Depends(get_db)):
    from ..agents.exploration import PROD_HINT

    project_or_404(db, project_id)
    host = re.sub(r"^https?://", "", body.base_url).split("/")[0].lower()
    if PROD_HINT.search(host + ".") or any(host.startswith(b) for b in settings.blocked_hosts if b):
        raise HTTPException(400, f"{host} looks like a production host. AutoQA Studio runs only on test, QA or staging environments.")
    data = body.model_dump()
    if data["allow_irreversible"] is None:
        data["allow_irreversible"] = default_irreversible(body.kind)
    e = Environment(project_id=project_id, **data)
    db.add(e)
    db.flush()
    record(db, "environment_added", project_id, name=e.name, url=e.base_url, kind=e.kind)
    db.commit()
    return to_dict(e)


@router.put("/{project_id}/environments/{env_id}")
def update_env(project_id: int, env_id: int, body: EnvironmentIn, db: Session = Depends(get_db)):
    e = db.get(Environment, env_id)
    if not e or e.project_id != project_id:
        raise HTTPException(404, "Environment not found")
    for k, v in body.model_dump().items():
        if k == "allow_irreversible" and v is None:
            v = default_irreversible(body.kind)
        setattr(e, k, v)
    db.commit()
    return to_dict(e)


class EnvSwitch(BaseModel):
    allow_irreversible: bool


@router.patch("/{project_id}/environments/{env_id}/full-journey")
def set_full_journey(project_id: int, env_id: int, body: EnvSwitch, db: Session = Depends(get_db)):
    e = db.get(Environment, env_id)
    if not e or e.project_id != project_id:
        raise HTTPException(404, "Environment not found")
    e.allow_irreversible = body.allow_irreversible
    record(db, "full_journey_switched", project_id, environment=e.name, on=body.allow_irreversible)
    db.commit()
    return to_dict(e)


@router.delete("/{project_id}/environments/{env_id}")
def delete_env(project_id: int, env_id: int, db: Session = Depends(get_db)):
    e = db.get(Environment, env_id)
    if not e or e.project_id != project_id:
        raise HTTPException(404, "Environment not found")
    db.delete(e)
    db.commit()
    return {"ok": True}


@router.put("/{project_id}/environments/{env_id}/account")
def set_account(project_id: int, env_id: int, body: AccountIn, db: Session = Depends(get_db)):
    from datetime import datetime, timedelta, timezone

    e = db.get(Environment, env_id)
    if not e or e.project_id != project_id:
        raise HTTPException(404, "Environment not found")
    acct = db.scalar(select(TestAccountRef).where(TestAccountRef.environment_id == e.id)) or TestAccountRef(environment_id=e.id, label=body.label)
    acct.label = body.label

    replaced: list[int] = []

    def put(old_id, kind, value, expires=None):
        if not value:
            return old_id  # blank keeps the saved value
        if old_id:
            replaced.append(old_id)  # deleted once the account points at the new secret
        return store_secret(db, kind, f"{e.name}:{kind}", value, project_id=project_id, environment_id=e.id, expires_at=expires).id

    acct.username_secret_id = put(acct.username_secret_id, "username", body.username)
    acct.password_secret_id = put(acct.password_secret_id, "password", body.password)
    acct.totp_secret_id = put(acct.totp_secret_id, "totp", body.totp_secret.replace(" ", ""))
    acct.storage_state_secret_id = put(acct.storage_state_secret_id, "storage_state", body.storage_state, datetime.now(timezone.utc) + timedelta(days=body.storage_state_days))
    if body.card_number or body.card_expiry or body.card_cvv or body.card_name:
        from ..payments import card_for_env, pack, validate_card

        # Update: a blank card field keeps the saved value, so the user can change only the expiry or the CVV.
        saved = card_for_env(db, e.id)
        number = body.card_number or saved.get("number", "")
        expiry = body.card_expiry or saved.get("expiry", "")
        cvv = body.card_cvv or saved.get("cvv", "")
        name = body.card_name or saved.get("name", "")
        if not number:
            raise HTTPException(400, "Enter the test card number first.")
        problem = validate_card(number, expiry, cvv)
        if problem:
            raise HTTPException(400, problem)
        for old in db.scalars(select(Secret).where(Secret.environment_id == e.id, Secret.kind == "payment_card")):
            db.delete(old)
        store_secret(db, "payment_card", f"{e.name}:payment_card", pack(number, expiry, cvv, name), project_id=project_id, environment_id=e.id)
    db.add(acct)
    db.flush()
    for sid in replaced:
        old = db.get(Secret, sid)
        if old:
            db.delete(old)
    record(db, "test_account_saved", project_id, environment=e.name,
           fields=[k for k in ("username", "password", "totp_secret", "storage_state", "card_number", "card_expiry", "card_cvv", "card_name") if getattr(body, k)])
    db.commit()
    return {"ok": True}


@router.delete("/{project_id}/environments/{env_id}/account")
def remove_account(project_id: int, env_id: int, part: str = "all", db: Session = Depends(get_db)):
    """Delete saved secrets: part=card (test card), account (sign-in details) or all."""
    e = db.get(Environment, env_id)
    if not e or e.project_id != project_id:
        raise HTTPException(404, "Environment not found")
    if part not in ("card", "account", "all"):
        raise HTTPException(400, "part must be card, account or all")
    if part in ("card", "all"):
        for old in db.scalars(select(Secret).where(Secret.environment_id == e.id, Secret.kind == "payment_card")):
            db.delete(old)
    if part in ("account", "all"):
        acct = db.scalar(select(TestAccountRef).where(TestAccountRef.environment_id == e.id))
        if acct:
            ids = [sid for sid in (acct.username_secret_id, acct.password_secret_id, acct.totp_secret_id, acct.storage_state_secret_id) if sid]
            db.delete(acct)
            db.flush()  # the account row points at the secrets, so it goes first
            for sid in ids:
                old = db.get(Secret, sid)
                if old:
                    db.delete(old)
    record(db, "test_account_removed", project_id, environment=e.name, part=part)
    db.commit()
    return {"ok": True}
