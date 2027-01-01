"""The automation repository, its branch, the run until the review, and the manual push."""

from __future__ import annotations

import difflib
import os
import string
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents import automation, scan, script_gen
from ..audit import record
from ..config import settings
from ..connectors import gitrepo, vcs
from ..db import get_db
from ..models import Job, Result, Run, Script, VCSAccount
from .common import progress_cb, project_or_404, run_job, to_dict

router = APIRouter(prefix="/api", tags=["automation"])


class SetupIn(BaseModel):
    mode: str = Field(pattern="^(repo|folder|new)$")
    url: str = ""
    path: str = ""
    base_branch: str = ""
    branch: str = ""
    account_id: int | None = None
    allow_git_init: bool = False


class BranchIn(BaseModel):
    branch: str = Field(min_length=1, max_length=200)


class StartIn(BaseModel):
    environment_id: int | None = None
    install: bool = True
    unattended: bool = False
    confirmed: bool = False


class PushIn(BaseModel):
    url: str = ""
    open_pr: bool = False
    title: str = ""


class ReviewIn(BaseModel):
    keep: bool


def _busy(db: Session, project_id: int) -> None:
    job = db.scalar(select(Job).where(Job.project_id == project_id, Job.kind.in_(["automation", "automation_setup", "script_generation", "execution", "framework_read"]), Job.status.in_(["queued", "running", "waiting"])))
    if job:
        raise HTTPException(409, "Another automation task is running for this project. Wait for it or cancel it first.")


@router.get("/projects/{project_id}/automation")
def get_automation(project_id: int, db: Session = Depends(get_db)):
    return automation.state(db, project_or_404(db, project_id))


@router.post("/projects/{project_id}/automation")
def set_automation(project_id: int, body: SetupIn, db: Session = Depends(get_db)):
    """Choose the automation repository: a link, a folder on this computer, or a new framework in a new folder."""
    p = project_or_404(db, project_id)
    _busy(db, p.id)
    body.branch, body.base_branch = body.branch.strip(), body.base_branch.strip()
    if body.branch and not gitrepo.valid_branch(body.branch):
        raise HTTPException(400, f"Git does not accept the branch name {body.branch!r}. Use letters, numbers, dashes and slashes, without spaces.")
    if body.base_branch and not gitrepo.valid_branch(body.base_branch):
        raise HTTPException(400, "The base branch is not a valid branch name.")
    if body.branch and body.branch == body.base_branch:
        raise HTTPException(400, "The new branch and the base branch need different names.")
    if body.mode == "repo":
        url = body.url.strip()
        if not url.startswith("https://") and not (url.startswith("file://") and settings.allow_local_repos):
            raise HTTPException(400, "Use the HTTPS link of the automation repository.")
        if body.account_id is not None:
            acct = db.get(VCSAccount, body.account_id)
            if not acct:
                raise HTTPException(404, "Account not found")
            if not vcs.account_matches(acct.provider, acct.host, url):
                raise HTTPException(400, f"The {acct.provider} sign-in is not for {vcs.host_of(url) or 'this address'}, so its token was not used.")
    else:
        try:
            old = automation.config(p)
            if body.mode == "folder" or old.get("workspace") != str(Path(body.path).expanduser().resolve()):
                root = automation.check_folder(body.path, body.mode)
                if body.mode == "folder" and not body.allow_git_init and not gitrepo.is_repo(root):
                    # The person decides. Nothing was changed.
                    return {"needs_git": True, "message": f"{root} is not a Git folder yet. AutoQA Studio can set up Git there, save the files that are there now as the first commit, and then create your branch."}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    data = body.model_dump()

    def work(db, project, ai, ctx):
        res = automation.connect(db, project, data, progress_cb(ctx))
        record(db, "automation_repository_set", project.id, mode=data["mode"], where=data["url"] or data["path"])
        return res

    return {"job_id": run_job("automation_setup", p.id, work)}


@router.post("/projects/{project_id}/automation/read")
def read_again(project_id: int, db: Session = Depends(get_db)):
    """Read the framework and the coding rules again, for example after a standards document was added."""
    p = project_or_404(db, project_id)
    _busy(db, p.id)
    root = Path(automation.config(p).get("workspace") or "")
    if automation.config(p).get("mode") not in ("repo", "folder") or not root.is_dir():
        raise HTTPException(409, "Choose the repository or the folder of your automation framework first.")

    def work(db, project, ai, ctx):
        progress_cb(ctx)(20, "Reading the framework and its coding rules")
        data = automation.read_framework(db, project, root)
        return {"tool": data.get("tool"), "differences": len(data["rules"]["differences"])}

    return {"job_id": run_job("framework_read", p.id, work)}


@router.put("/projects/{project_id}/automation/branch")
def set_branch(project_id: int, body: BranchIn, db: Session = Depends(get_db)):
    """Name the branch for the next scripts."""
    p = project_or_404(db, project_id)
    _busy(db, p.id)
    cfg, name = automation.config(p), body.branch.strip()
    if not cfg.get("mode"):
        raise HTTPException(409, "Choose the automation repository or folder first.")
    if not gitrepo.valid_branch(name):
        raise HTTPException(400, f"Git does not accept the branch name {name!r}. Use letters, numbers, dashes and slashes, without spaces.")
    if name != cfg.get("branch"):
        automation.save(p, branch=name, branch_ready=False, pr_url="", pushed="", phase="idle", stable=None, unstable=[], run_id=None)
        record(db, "automation_branch_named", p.id, branch=name)
        db.commit()
    return automation.state(db, p)


@router.post("/projects/{project_id}/automation/start")
def start_automation(project_id: int, body: StartIn, db: Session = Depends(get_db)):
    """Create the branch, write the scripts, run them until the result can be trusted, then stop for the review."""
    p = project_or_404(db, project_id)
    _busy(db, p.id)
    stop = automation.blockers(db, p)
    if stop:
        raise HTTPException(409, stop[0]["text"])
    options = body.model_dump()

    def work(db, project, ai, ctx):
        return automation.start(db, project, ai, ctx, options, progress_cb(ctx))

    return {"job_id": run_job("automation", p.id, work, body.confirmed)}


@router.post("/projects/{project_id}/automation/push")
def push_branch(project_id: int, body: PushIn, db: Session = Depends(get_db)):
    """The manual push after the review."""
    p = project_or_404(db, project_id)
    _busy(db, p.id)
    if automation.state(db, p)["phase"] not in ("review", "pushed"):
        raise HTTPException(409, "Run the automation first and review its report. Then push.")
    try:
        return automation.push(db, p, body.url, body.open_pr, body.title)
    except (ValueError, gitrepo.GitError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


@router.post("/projects/{project_id}/automation/scan")
def scan_again(project_id: int, db: Session = Depends(get_db)):
    """Start the dev repo scan by hand, for example after it failed."""
    p = project_or_404(db, project_id)
    st = scan.state(db, p)
    if st["status"] == "running":
        return {"job_id": st["job_id"]}
    if st["status"] == "not_needed":
        raise HTTPException(409, "The test cases were made from the dev repo itself, or there is no dev repo. There is nothing to compare.")
    if not scan.ready(db, p):
        raise HTTPException(409, "Decide on every test case first, and wait until the dev repo is read.")
    return {"job_id": scan.start(p.id)}


# ------------------------------------------------------------------ changed files of the existing framework


def _changed(db: Session, project_id: int, script_id: int) -> Script:
    s = db.get(Script, script_id)
    if not s or s.project_id != project_id or s.kind != "changed":
        raise HTTPException(404, "File not found")
    return s


@router.get("/projects/{project_id}/automation/changes/{script_id}")
def change_diff(project_id: int, script_id: int, db: Session = Depends(get_db)):
    s = _changed(db, project_id, script_id)
    diff = difflib.unified_diff((s.quality or {}).get("original_code", "").splitlines(), s.code.splitlines(), "before", "after", lineterm="")
    return {"path": s.path, "note": (s.quality or {}).get("note", ""), "diff": "\n".join(diff)}


@router.post("/projects/{project_id}/automation/changes/{script_id}")
def review_change(project_id: int, script_id: int, body: ReviewIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    _busy(db, p.id)
    s = _changed(db, project_id, script_id)
    if body.keep:
        s.quality = {**(s.quality or {}), "review": "kept"}
    else:
        try:
            automation.check_open(p)
            script_gen.undo_change(db, p, s)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
    record(db, "existing_file_change_reviewed", p.id, path=s.path, kept=body.keep)
    db.commit()
    return to_dict(s)


# ------------------------------------------------------------------ evidence and folders


@router.get("/projects/{project_id}/results/{result_id}/screenshot")
def result_screenshot(project_id: int, result_id: int, db: Session = Depends(get_db)):
    res = db.get(Result, result_id)
    run = db.get(Run, res.run_id) if res else None
    if not run or run.project_id != project_id or not res.screenshot:
        raise HTTPException(404, "No screenshot for this test")
    base = (settings.data_dir / "artifacts" / f"project-{project_id}").resolve()
    file = (base / res.screenshot).resolve()
    if not file.is_relative_to(base) or not file.is_file():
        raise HTTPException(404, "The screenshot is no longer there")
    return FileResponse(file, media_type="image/png")


@router.get("/fs/browse")
def browse(path: str = ""):
    """Folders on this computer, for the folder picker. Only names of folders, never files or their content."""
    if not settings.allow_local_repos:
        raise HTTPException(403, "This installation does not allow local folders.")
    root = Path(path).expanduser() if path else Path.home()
    if not root.is_absolute() or not root.is_dir():
        raise HTTPException(404, "There is no folder with this path.")
    root = root.resolve()
    dirs = []
    try:
        for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            try:
                if child.is_dir() and not child.name.startswith((".", "$")):
                    dirs.append({"name": child.name, "path": str(child), "git": (child / ".git").exists()})
            except OSError:
                continue
    except PermissionError as exc:
        raise HTTPException(403, "This computer does not let AutoQA Studio read this folder.") from exc
    drives = [f"{d}:\\" for d in string.ascii_uppercase if Path(f"{d}:\\").exists()] if os.name == "nt" else []
    return {"path": str(root), "parent": str(root.parent) if root.parent != root else "", "dirs": dirs[:500], "home": str(Path.home()), "drives": drives, "git": gitrepo.is_repo(root), "separator": os.sep}
