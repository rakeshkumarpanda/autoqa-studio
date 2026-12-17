"""AI provider connections, model catalog, task settings, budgets and call logs (plan 7.2)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.base import ProviderError
from ..ai import cli_providers as cli
from ..ai.layer import PROVIDERS, TASKS, AILayer, build_provider, refresh_catalog
from ..ai.providers import OPENAI_PRESETS
from ..audit import record
from ..db import get_db
from ..models import AICallLog, AIProviderConnection, Budget, ModelCatalogEntry, Secret, TaskModelSetting, VCSAccount
from ..security import mask, read_secret, store_secret
from .common import to_dict

router = APIRouter(prefix="/api/ai", tags=["ai"])


class ConnectionIn(BaseModel):
    name: str
    provider: str
    base_url: str = ""
    api_key: str = ""
    default_model: str = ""
    is_default: bool = False
    paid_approved: bool = False
    company_policy_confirmed: bool = False
    vcs_account_id: int | None = None  # GitHub sign-in reused for Copilot


class SettingIn(BaseModel):
    project_id: int | None = None
    task: str
    connection_id: int | None = None
    model: str = ""
    effort: str = Field("medium", pattern="^(low|medium|high|max)$")
    fallback_connection_id: int | None = None
    fallback_model: str = ""


class BudgetIn(BaseModel):
    project_id: int | None = None
    scope: str = Field(pattern="^(project|run|day)$")
    limit_usd: float = Field(gt=0)
    confirm_above_usd: float = Field(1.0, ge=0)


class PriceIn(BaseModel):
    price_in_per_mtok: float | None = None
    price_out_per_mtok: float | None = None
    context_window: int | None = None


@router.get("/providers")
def providers():
    return {
        "providers": [{"id": k, **v, "base_url": OPENAI_PRESETS.get(k, {}).get("base_url", "")} for k, v in PROVIDERS.items()],
        "tasks": [{"id": k, **v} for k, v in TASKS.items()],
        "efforts": ["low", "medium", "high", "max"],
        "notes": [
            "Check each provider's terms before use. Many consumer chat subscriptions do not include API access for third-party apps.",
            "GitHub Copilot runs on the signed-in user's Copilot plan. For a company seat, confirm your organisation allows Copilot use from third-party apps.",
        ],
    }


@router.get("/connections")
def list_connections(db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(AIProviderConnection).order_by(AIProviderConnection.id)):
        x = to_dict(c)
        x["has_key"] = bool(c.secret_id)
        x["models"] = [to_dict(m) for m in db.scalars(select(ModelCatalogEntry).where(ModelCatalogEntry.connection_id == c.id).order_by(ModelCatalogEntry.name))]
        out.append(x)
    return out


def _test_and_catalog(db: Session, c: AIProviderConnection) -> dict:
    try:
        provider = build_provider(db, c)
        models = refresh_catalog(db, c)
        model = c.options.get("default_model") or (models[0].name if models else None)
        result = provider.test(model)
        c.status = "ok" if result.get("ok") else "error"
        c.last_test = {**result, "at": datetime.now(timezone.utc).isoformat()}
    except ProviderError as exc:
        c.status = "error"
        c.last_test = {"ok": False, "message": mask(str(exc)), "at": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:  # noqa: BLE001 - surface any provider failure to the user
        c.status = "error"
        c.last_test = {"ok": False, "message": mask(str(exc))[:500], "at": datetime.now(timezone.utc).isoformat()}
    return c.last_test


@router.post("/connections")
def create_connection(body: ConnectionIn, db: Session = Depends(get_db)):
    if body.provider not in PROVIDERS:
        raise HTTPException(400, "Unknown provider")
    if body.provider == "copilot" and not body.company_policy_confirmed:
        raise HTTPException(400, "Confirm that your Copilot plan or your organisation's policy allows Copilot use from third-party apps.")
    key = body.api_key
    if body.provider == "copilot" and body.vcs_account_id:
        acct = db.get(VCSAccount, body.vcs_account_id)
        if not acct or acct.provider != "github":
            raise HTTPException(400, "Pick a GitHub sign-in")
        key = read_secret(db, acct.token_secret_id) or ""
    if body.provider == "copilot" and key.startswith("ghp_"):
        raise HTTPException(400, "Classic personal access tokens (ghp_) are not supported by the Copilot SDK. Sign in with GitHub or use a fine-grained token (github_pat_).")
    if PROVIDERS[body.provider]["needs_key"] and not key and body.provider not in ("selfhosted",):
        raise HTTPException(400, "This provider needs a key or sign-in")
    c = AIProviderConnection(name=body.name, provider=body.provider, base_url=body.base_url, options={"default_model": body.default_model}, is_default=body.is_default, paid_approved=body.paid_approved)
    if key:
        c.secret_id = store_secret(db, "api_key", f"ai:{body.name}", key).id
    if body.is_default:
        for other in db.scalars(select(AIProviderConnection)):
            other.is_default = False
    db.add(c)
    db.flush()
    test = _test_and_catalog(db, c)
    record(db, "ai_connection_created", None, name=c.name, provider=c.provider, ok=test.get("ok"))
    db.commit()
    return {**to_dict(c), "test": test}


@router.put("/connections/{conn_id}")
def update_connection(conn_id: int, body: ConnectionIn, db: Session = Depends(get_db)):
    c = db.get(AIProviderConnection, conn_id)
    if not c:
        raise HTTPException(404, "Connection not found")
    c.name, c.base_url, c.paid_approved = body.name, body.base_url, body.paid_approved
    c.options = {**(c.options or {}), "default_model": body.default_model}
    if body.api_key:
        if c.secret_id:
            old = db.get(Secret, c.secret_id)
            if old:
                db.delete(old)
        c.secret_id = store_secret(db, "api_key", f"ai:{body.name}", body.api_key).id
    if body.is_default:
        for other in db.scalars(select(AIProviderConnection)):
            other.is_default = other.id == c.id
    db.commit()
    return to_dict(c)


@router.post("/connections/{conn_id}/test")
def test_connection(conn_id: int, db: Session = Depends(get_db)):
    c = db.get(AIProviderConnection, conn_id)
    if not c:
        raise HTTPException(404, "Connection not found")
    result = _test_and_catalog(db, c)
    db.commit()
    return result


@router.delete("/connections/{conn_id}")
def delete_connection(conn_id: int, db: Session = Depends(get_db)):
    c = db.get(AIProviderConnection, conn_id)
    if not c:
        raise HTTPException(404, "Connection not found")
    sid = c.secret_id
    db.delete(c)
    db.flush()
    if sid and db.get(Secret, sid):
        db.delete(db.get(Secret, sid))
    record(db, "ai_connection_revoked", None, name=c.name)
    db.commit()
    return {"ok": True}


@router.put("/models/{model_id}")
def update_model(model_id: int, body: PriceIn, db: Session = Depends(get_db)):
    m = db.get(ModelCatalogEntry, model_id)
    if not m:
        raise HTTPException(404, "Model not found")
    for k, v in body.model_dump().items():
        if v is not None:
            setattr(m, k, v)
    db.commit()
    return to_dict(m)


@router.post("/connections/{conn_id}/models")
def add_model(conn_id: int, name: str, db: Session = Depends(get_db)):
    """For providers without a model list, the user types the model name."""
    if not db.get(AIProviderConnection, conn_id):
        raise HTTPException(404, "Connection not found")
    m = ModelCatalogEntry(connection_id=conn_id, name=name)
    db.add(m)
    db.commit()
    return to_dict(m)


@router.get("/settings")
def list_settings(project_id: int | None = None, db: Session = Depends(get_db)):
    q = select(TaskModelSetting).where(TaskModelSetting.project_id == project_id) if project_id else select(TaskModelSetting).where(TaskModelSetting.project_id.is_(None))
    saved = {s.task: to_dict(s) for s in db.scalars(q)}
    ai = AILayer(db, project_id)
    out = []
    for task, meta in TASKS.items():
        r = ai.resolve(task)
        out.append({"task": task, **meta, "saved": saved.get(task), "resolved": {"connection": r.connection.name, "provider": r.connection.provider, "model": r.model, "effort": r.effort, "effort_supported": bool(r.catalog.effort_support) if r.catalog else r.connection.provider != "offline"}})
    db.commit()
    return out


@router.put("/settings")
def save_setting(body: SettingIn, db: Session = Depends(get_db)):
    if body.task not in TASKS:
        raise HTTPException(400, "Unknown task")
    if body.fallback_connection_id:
        fb = db.get(AIProviderConnection, body.fallback_connection_id)
        if fb and build_provider(db, fb).paid and not fb.paid_approved:
            raise HTTPException(400, "The fallback connection is paid and not approved. Approve paid use on that connection first.")
    s = db.scalar(select(TaskModelSetting).where(TaskModelSetting.project_id == body.project_id if body.project_id else TaskModelSetting.project_id.is_(None), TaskModelSetting.task == body.task)) or TaskModelSetting(project_id=body.project_id, task=body.task)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    db.add(s)
    db.commit()
    return to_dict(s)


@router.get("/budgets")
def list_budgets(project_id: int | None = None, db: Session = Depends(get_db)):
    q = select(Budget).where((Budget.project_id == project_id) | (Budget.project_id.is_(None))) if project_id else select(Budget)
    ai = AILayer(db, project_id)
    return [{**to_dict(b), "used_usd": round(ai.spent(b.scope) if b.scope != "run" else 0.0, 6)} for b in db.scalars(q)]


@router.post("/budgets")
def add_budget(body: BudgetIn, db: Session = Depends(get_db)):
    b = Budget(**body.model_dump())
    db.add(b)
    db.commit()
    return to_dict(b)


@router.delete("/budgets/{budget_id}")
def delete_budget(budget_id: int, db: Session = Depends(get_db)):
    b = db.get(Budget, budget_id)
    if b:
        db.delete(b)
        db.commit()
    return {"ok": True}


@router.get("/logs")
def logs(project_id: int | None = None, limit: int = 200, db: Session = Depends(get_db)):
    q = select(AICallLog).order_by(AICallLog.id.desc()).limit(min(limit, 1000))
    if project_id:
        q = q.where(AICallLog.project_id == project_id)
    return [to_dict(x) for x in db.scalars(q)]


@router.get("/estimate")
def estimate(task: str, chars: int, project_id: int | None = None, calls: int = 1, db: Session = Depends(get_db)):
    if task not in TASKS:
        raise HTTPException(400, "Unknown task")
    ai = AILayer(db, project_id)
    est = ai.estimate(task, chars, calls)
    budgets = []
    for b in ai.budgets():
        used = ai.spent(b.scope) if b.scope != "run" else 0.0
        budgets.append({"scope": b.scope, "limit_usd": b.limit_usd, "used_usd": round(used, 6), "after_usd": round(used + est["cost_usd"], 6), "warn": used + est["cost_usd"] >= 0.8 * b.limit_usd, "blocked": used + est["cost_usd"] > b.limit_usd, "confirm": est["cost_usd"] > b.confirm_above_usd})
    db.commit()
    return {**est, "budgets": budgets, "needs_confirmation": any(b["confirm"] for b in budgets)}


def refresh_stale_catalogs(db: Session) -> int:
    """Refresh model catalogs once a day (plan 7.2.2)."""
    n = 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)
    for c in db.scalars(select(AIProviderConnection)):
        at = c.catalog_refreshed_at
        if at and at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        if c.provider != "offline" and (not at or at < cutoff):
            try:
                refresh_catalog(db, c)
                n += 1
            except Exception:  # noqa: BLE001
                continue
    db.commit()
    return n


# --------------------------------------------------------------------------- Sign in with your AI plan

class PlanUseIn(BaseModel):
    model: str = ""
    effort: str = Field("medium", pattern="^(low|medium|high|max)$")
    make_default: bool = True


def _plan_or_404(plan_id: str) -> None:
    if plan_id not in cli.CLIS:
        raise HTTPException(404, "Unknown AI plan")


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)):
    """Claude, ChatGPT and Gemini cards: installed, signed in, and whether chosen."""
    default = db.scalar(select(AIProviderConnection).where(AIProviderConnection.is_default.is_(True)))
    out = []
    for pid in cli.CLIS:
        st = cli.status(pid)
        conn = db.scalar(select(AIProviderConnection).where(AIProviderConnection.provider == pid))
        st["connection_id"] = conn.id if conn else None
        st["chosen"] = bool(default and conn and default.id == conn.id)
        st["model"] = (conn.options or {}).get("default_model", "") if conn else ""
        st["effort_choice"] = (conn.options or {}).get("effort", "medium") if conn else "medium"
        out.append(st)
    return out


@router.post("/plans/{plan_id}/install")
def install_plan(plan_id: str):
    _plan_or_404(plan_id)
    return cli.install(plan_id)


@router.post("/plans/{plan_id}/connect")
def connect_plan(plan_id: str, db: Session = Depends(get_db)):
    _plan_or_404(plan_id)
    result = cli.connect(plan_id)
    record(db, "ai_plan_signin_started", None, provider=plan_id)
    db.commit()
    return result


@router.post("/plans/{plan_id}/use")
def use_plan(plan_id: str, body: PlanUseIn, db: Session = Depends(get_db)):
    """Save the plan as an AI connection (no key stored) and test it."""
    _plan_or_404(plan_id)
    conn = db.scalar(select(AIProviderConnection).where(AIProviderConnection.provider == plan_id))
    if not conn:
        conn = AIProviderConnection(name=f"{cli.CLIS[plan_id]['label']} (your plan)", provider=plan_id, options={})
        db.add(conn)
    conn.options = {**(conn.options or {}), "default_model": body.model, "effort": body.effort}
    if body.make_default:
        for other in db.scalars(select(AIProviderConnection)):
            other.is_default = False
        conn.is_default = True
    db.flush()
    test = _test_and_catalog(db, conn)
    record(db, "ai_plan_chosen", None, provider=plan_id, ok=test.get("ok"))
    db.commit()
    return {**to_dict(conn), "test": test}
