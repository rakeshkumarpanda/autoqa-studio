"""Version control sign-in, repositories, indexing and scoping (plan 7.1 and 7.3)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents import framework_analysis
from ..audit import record
from ..config import settings
from ..connectors import vcs
from ..db import get_db
from ..ingestion.code_index import build_index
from ..ingestion.scoping import discover
from ..models import FrameworkProfile, Project, Repository, Secret, VCSAccount
from ..security import read_secret, store_secret
from .common import progress_cb, project_or_404, run_job, to_dict

router = APIRouter(prefix="/api/vcs", tags=["vcs"])


class TokenIn(BaseModel):
    provider: str = Field(pattern="^(github|gitlab|bitbucket|azure)$")
    token: str = Field(min_length=8)
    host: str = ""


class RepoIn(BaseModel):
    role: str = Field(pattern="^(dev|qa)$")
    url: str = Field(pattern=r"^(https|file)://")
    branch: str = ""
    account_id: int | None = None


class ScopeIn(BaseModel):
    client: str = ""
    product: str = ""


@router.get("/providers")
def providers():
    out = []
    for k, v in vcs.PROVIDERS.items():
        cid, _ = settings.oauth(k)
        out.append({"id": k, "label": v["label"], "oauth_configured": bool(cid), "redirect_uri": vcs.redirect_uri(k)})
    return out


@router.get("/login/{provider}")
def login(provider: str, host: str = "https://gitlab.com"):
    if provider not in vcs.PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    try:
        return RedirectResponse(vcs.authorize_url(provider, host))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/callback/{provider}", response_class=HTMLResponse)
def callback(provider: str, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    if error or not code:
        return HTMLResponse(f"<p>Sign-in was cancelled: {error or 'no code'}.</p><script>setTimeout(()=>location.href='/settings',2500)</script>")
    try:
        info = vcs.exchange(provider, code, state)
    except Exception as exc:  # noqa: BLE001
        return HTMLResponse(f"<p>Sign-in failed: {str(exc)[:300]}</p><p><a href='/settings'>Back to settings</a></p>", status_code=400)
    sec = store_secret(db, "vcs_token", f"{provider}:{info['username']}", info["token"])
    acct = VCSAccount(provider=provider, username=info["username"], host=info["host"], token_secret_id=sec.id, scopes=info.get("scopes", ""))
    db.add(acct)
    record(db, "vcs_signed_in", None, provider=provider, username=info["username"])
    db.commit()
    return RedirectResponse("/settings?signed_in=" + provider)


@router.post("/tokens")
def add_token(body: TokenIn, db: Session = Depends(get_db)):
    """For self-managed servers without an OAuth app: a fine-grained, scoped access token. Never a password."""
    if body.provider == "github" and body.token.startswith("ghp_"):
        raise HTTPException(400, "Use a fine-grained token (github_pat_) with read access on the dev repo and pull request access on the QA repo.")
    try:
        user = vcs.whoami(body.provider, body.token, body.host or "https://gitlab.com")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Token check failed: {exc}") from exc
    sec = store_secret(db, "vcs_token", f"{body.provider}:{user}", body.token)
    acct = VCSAccount(provider=body.provider, username=user, host=body.host, token_secret_id=sec.id, scopes="token")
    db.add(acct)
    record(db, "vcs_token_added", None, provider=body.provider, username=user)
    db.commit()
    return to_dict(acct)


@router.get("/accounts")
def accounts(db: Session = Depends(get_db)):
    return [to_dict(a) for a in db.scalars(select(VCSAccount))]


@router.delete("/accounts/{account_id}")
def revoke(account_id: int, db: Session = Depends(get_db)):
    a = db.get(VCSAccount, account_id)
    if not a:
        raise HTTPException(404, "Account not found")
    sid = a.token_secret_id
    for r in db.scalars(select(Repository).where(Repository.account_id == a.id)):
        r.account_id = None
    db.delete(a)
    db.flush()
    s = db.get(Secret, sid)
    if s:
        db.delete(s)
    record(db, "vcs_token_revoked", None, provider=a.provider, username=a.username)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ repositories


@router.get("/projects/{project_id}/repos")
def list_repos(project_id: int, db: Session = Depends(get_db)):
    project_or_404(db, project_id)
    out = []
    for r in db.scalars(select(Repository).where(Repository.project_id == project_id)):
        x = to_dict(r, exclude={"index"})
        idx = r.index or {}
        x["summary"] = {"files": idx.get("file_count", 0), "symbols": idx.get("symbol_count", 0), "languages": idx.get("languages", {}), "scope": idx.get("scope", {}), "confirmed_scope": idx.get("confirmed_scope")}
        out.append(x)
    return out


@router.post("/projects/{project_id}/repos")
def add_repo(project_id: int, body: RepoIn, db: Session = Depends(get_db)):
    p = project_or_404(db, project_id)
    provider = vcs.detect_provider(body.url)
    acct_id = None
    if body.account_id is not None:
        acct = db.get(VCSAccount, body.account_id)
        if not acct:
            raise HTTPException(404, "Account not found")
        if not vcs.account_matches(acct.provider, acct.host, body.url):
            raise HTTPException(400, f"The {acct.provider} sign-in is not for {vcs.host_of(body.url) or 'this address'}, so its token was not used. Check the address, or add a token for that server in Settings.")
        acct_id = acct.id
    else:
        acct_id = next((a.id for a in db.scalars(select(VCSAccount).order_by(VCSAccount.id.desc())) if vcs.account_matches(a.provider, a.host, body.url)), None)
    for old in db.scalars(select(Repository).where(Repository.project_id == p.id, Repository.role == body.role)):
        db.delete(old)
    r = Repository(project_id=p.id, role=body.role, provider=provider, url=body.url, branch=body.branch, account_id=acct_id, status="new")
    db.add(r)
    db.flush()
    record(db, "repo_added", p.id, role=body.role, url=body.url, access="read only" if body.role == "dev" else "branch and pull request")
    db.commit()
    job = _index_job(p.id, r.id)
    return {**to_dict(r, exclude={"index"}), "job_id": job}


def _index_job(project_id: int, repo_id: int) -> int:
    from ..agents import scan

    def work(db, project, ai, ctx):
        r = db.get(Repository, repo_id)
        token = None
        if r.account_id:
            acct = db.get(VCSAccount, r.account_id)
            token = read_secret(db, acct.token_secret_id) if acct and vcs.account_matches(acct.provider, acct.host, r.url) else None
        dest = settings.data_dir / "repos" / f"project-{project.id}" / r.role
        progress_cb(ctx)(10, "Cloning repository")
        r.status = "cloning"
        db.commit()
        try:
            vcs.clone(r.url, dest, r.provider, token, r.branch)
        except Exception as exc:
            r.status = "error"
            db.commit()
            raise RuntimeError(str(exc)) from exc
        r.local_path = str(dest)
        progress_cb(ctx)(50, "Indexing code")
        index = build_index(dest)
        index["scope"] = discover(dest)
        r.index = index
        r.status = "indexed"
        r.indexed_at = datetime.now(timezone.utc)
        if r.role == "qa":
            progress_cb(ctx)(80, "Analysing the QA framework")
            prof = framework_analysis.analyse(dest)
            prof["app_type"] = project.app_type
            db.add(FrameworkProfile(project_id=project.id, source="repo", data=prof, confirmed=False))
        record(db, "repo_indexed", project.id, actor="agent", role=r.role, files=index["file_count"], symbols=index["symbol_count"])
        db.commit()
        if r.role == "dev":
            scan.start_if_ready(db, project)  # the test cases may be approved already
        return {"files": index["file_count"], "symbols": index["symbol_count"], "languages": index["languages"]}

    return run_job("index_repo", project_id, work)


@router.post("/projects/{project_id}/repos/{repo_id}/reindex")
def reindex(project_id: int, repo_id: int, db: Session = Depends(get_db)):
    r = db.get(Repository, repo_id)
    if not r or r.project_id != project_id:
        raise HTTPException(404, "Repository not found")
    if r.role == "qa" and (db.get(Project, project_id).settings or {}).get("automation"):
        raise HTTPException(409, "This is the automation repository. Use Read the framework again on the Framework tab.")
    return {"job_id": _index_job(project_id, repo_id)}


@router.put("/projects/{project_id}/repos/{repo_id}/scope")
def confirm_scope(project_id: int, repo_id: int, body: ScopeIn, db: Session = Depends(get_db)):
    """The user confirms the client and product mapping (plan 7.3.3)."""
    p = project_or_404(db, project_id)
    r = db.get(Repository, repo_id)
    if not r or r.project_id != project_id:
        raise HTTPException(404, "Repository not found")
    from ..ingestion.scoping import scope_filter

    pred = scope_filter(r.index.get("scope", {}), body.client, body.product)
    files = [f["path"] for f in r.index.get("files", []) if pred(f["path"])]
    r.index = {**r.index, "confirmed_scope": {"client": body.client, "product": body.product, "files": len(files)}}
    p.client, p.product = body.client or p.client, body.product or p.product
    record(db, "scope_confirmed", p.id, client=body.client, product=body.product, files=len(files))
    db.commit()
    return {"files_in_scope": len(files), "sample": files[:30]}


@router.get("/projects/{project_id}/repos/{repo_id}/files")
def repo_file(project_id: int, repo_id: int, path: str, start: int = 1, end: int = 200, db: Session = Depends(get_db)):
    from ..ingestion.code_index import read_snippet

    r = db.get(Repository, repo_id)
    if not r or r.project_id != project_id or not r.local_path:
        raise HTTPException(404, "Repository not found")
    try:
        return {"path": path, "text": read_snippet(Path(r.local_path), path, start, end)}
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc
