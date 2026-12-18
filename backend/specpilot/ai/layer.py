"""The AI provider layer (plan section 7.2).

Every agent calls models through :class:`AILayer` only. It picks the model and
effort for each task, checks budgets and context size, masks sensitive data,
retries, falls back, and logs every call.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AICallLog, AIProviderConnection, Budget, ModelCatalogEntry, TaskModelSetting
from ..security import mask, read_secret
from .base import EFFORTS, ChatRequest, ChatResult, ModelInfo, Provider, ProviderError, estimate_tokens
from .cli_providers import CLIS, CliProvider
from .providers import OPENAI_PRESETS, AnthropicProvider, CopilotProvider, OfflineProvider, OpenAICompatibleProvider

PROVIDERS: dict[str, dict] = {
    "claude_cli": {"label": "Claude (sign in with your Claude plan)", "needs_key": False, "kind": "plan_signin"},
    "codex_cli": {"label": "ChatGPT (sign in with your ChatGPT plan)", "needs_key": False, "kind": "plan_signin"},
    "gemini_cli": {"label": "Gemini (sign in with your Google account)", "needs_key": False, "kind": "plan_signin"},
    "offline": {"label": "Built-in rule engine (no AI, free)", "needs_key": False, "kind": "offline"},
    "copilot": {"label": "GitHub Copilot (personal or company plan)", "needs_key": True, "kind": "subscription"},
    "anthropic": {"label": "Anthropic Claude (own API key)", "needs_key": True, "kind": "byok"},
    **{k: {"label": v["label"], "needs_key": k not in ("ollama", "lmstudio", "selfhosted"), "kind": "local" if k in ("ollama", "lmstudio") else ("self_hosted" if k == "selfhosted" else ("free" if not v["paid"] else "byok"))} for k, v in OPENAI_PRESETS.items()},
}

# Per-task defaults (plan table 7.2.2). Tier is a hint for picking a model.
TASKS: dict[str, dict] = {
    "document_extraction": {"label": "Document extraction", "tier": "fast", "effort": "low", "vision": False},
    "code_indexing": {"label": "Code summarisation and indexing", "tier": "fast", "effort": "low", "vision": False},
    "requirements_from_code": {"label": "Requirements derivation from code", "tier": "strong", "effort": "high", "vision": False},
    "pricing_extraction": {"label": "Pricing and rating rule extraction", "tier": "strong", "effort": "high", "vision": False},
    "test_design": {"label": "Test case design", "tier": "strong", "effort": "high", "vision": False},
    "defect_review": {"label": "Suspected defect review", "tier": "strong", "effort": "high", "vision": False},
    "exploration": {"label": "Page exploration and locator naming", "tier": "strong_vision", "effort": "medium", "vision": True},
    "script_generation": {"label": "Script generation", "tier": "strong", "effort": "medium", "vision": False},
    "failure_triage": {"label": "Failure triage", "tier": "strong_vision", "effort": "high", "vision": True},
    "framework_design": {"label": "Framework design from your description", "tier": "strong", "effort": "high", "vision": False},
}

OUTPUT_FACTOR = {"low": 0.25, "medium": 0.5, "high": 0.9, "max": 1.4}


class BudgetExceeded(Exception):
    pass


class ConfirmationRequired(Exception):
    def __init__(self, estimate: dict):
        super().__init__(f"Estimated cost ${estimate['cost_usd']:.4f} is above the confirmation limit")
        self.estimate = estimate


class ContextTooLarge(Exception):
    pass


def build_provider(db: Session, conn: AIProviderConnection) -> Provider:
    key = read_secret(db, conn.secret_id)
    if conn.provider == "offline":
        return OfflineProvider()
    if conn.provider in CLIS:
        return CliProvider(conn.provider, conn.options)
    if conn.provider == "anthropic":
        return AnthropicProvider(conn.base_url, key, conn.options)
    if conn.provider == "copilot":
        return CopilotProvider(conn.base_url, key, conn.options)
    if conn.provider in OPENAI_PRESETS:
        return OpenAICompatibleProvider(conn.base_url, key, conn.options, preset=conn.provider)
    raise ProviderError(f"Unknown provider {conn.provider}")


def refresh_catalog(db: Session, conn: AIProviderConnection) -> list[ModelCatalogEntry]:
    provider = build_provider(db, conn)
    models: list[ModelInfo] = provider.list_models()
    existing = {m.name: m for m in db.scalars(select(ModelCatalogEntry).where(ModelCatalogEntry.connection_id == conn.id))}
    for info in models:
        entry = existing.pop(info.name, None) or ModelCatalogEntry(connection_id=conn.id, name=info.name)
        entry.context_window = info.context_window or entry.context_window or 0
        entry.vision = info.vision
        entry.tool_use = info.tool_use
        entry.effort_support = info.effort_support
        if info.price_in_per_mtok is not None:
            entry.price_in_per_mtok = info.price_in_per_mtok
        if info.price_out_per_mtok is not None:
            entry.price_out_per_mtok = info.price_out_per_mtok
        db.add(entry)
    if models:
        for stale in existing.values():
            db.delete(stale)
    conn.catalog_refreshed_at = datetime.now(timezone.utc)
    db.flush()
    return list(db.scalars(select(ModelCatalogEntry).where(ModelCatalogEntry.connection_id == conn.id)))


def extract_json(text: str) -> Any:
    """Pull the first JSON object or array out of a model reply."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if fence:
        text = fence.group(1).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("Model reply did not contain valid JSON")


@dataclass
class Resolved:
    connection: AIProviderConnection
    model: str
    effort: str
    fallback_connection: AIProviderConnection | None
    fallback_model: str
    catalog: ModelCatalogEntry | None


class AILayer:
    def __init__(self, db: Session, project_id: int | None = None, run_ref: str = "", confirmed: bool = False, force_offline: bool = False):
        self.db = db
        self.project_id = project_id
        self.run_ref = run_ref
        self.confirmed = confirmed
        self.force_offline = force_offline  # the safe retry: every task uses the built-in rule engine
        self.warnings: list[str] = []

    # ------------------------------------------------------------------ settings

    def _default_connection(self) -> AIProviderConnection:
        conn = self.db.scalar(select(AIProviderConnection).where(AIProviderConnection.is_default.is_(True)))
        if not conn:
            conn = self.db.scalar(select(AIProviderConnection).order_by(AIProviderConnection.id))
        if not conn:
            conn = AIProviderConnection(name="Built-in rule engine", provider="offline", is_default=True, status="ok")
            self.db.add(conn)
            self.db.flush()
        return conn

    def resolve(self, task: str) -> Resolved:
        if self.force_offline:
            return Resolved(AIProviderConnection(name="Built-in rule engine", provider="offline", is_default=False, status="ok"), "specpilot-rules", "medium", None, "", None)
        setting = None
        if self.project_id:
            setting = self.db.scalar(select(TaskModelSetting).where(TaskModelSetting.project_id == self.project_id, TaskModelSetting.task == task))
        if not setting:
            setting = self.db.scalar(select(TaskModelSetting).where(TaskModelSetting.project_id.is_(None), TaskModelSetting.task == task))
        conn = None
        model = ""
        effort = TASKS.get(task, {}).get("effort", "medium")
        fb_conn = None
        fb_model = ""
        if setting:
            conn = self.db.get(AIProviderConnection, setting.connection_id) if setting.connection_id else None
            model = setting.model
            effort = setting.effort or effort
            fb_conn = self.db.get(AIProviderConnection, setting.fallback_connection_id) if setting.fallback_connection_id else None
            fb_model = setting.fallback_model
        conn = conn or self._default_connection()
        if not model:
            model = conn.options.get("default_model", "") if conn.options else ""
        catalog = None
        if model:
            catalog = self.db.scalar(select(ModelCatalogEntry).where(ModelCatalogEntry.connection_id == conn.id, ModelCatalogEntry.name == model))
        elif conn.provider != "offline":
            catalog = self.db.scalar(select(ModelCatalogEntry).where(ModelCatalogEntry.connection_id == conn.id).order_by(ModelCatalogEntry.id))
            model = catalog.name if catalog else ""
        if conn.provider == "offline":
            model = "specpilot-rules"
        if effort not in EFFORTS:
            effort = "medium"
        return Resolved(conn, model, effort, fb_conn, fb_model, catalog)

    def is_offline(self, task: str) -> bool:
        return self.resolve(task).connection.provider == "offline"

    # ------------------------------------------------------------------ cost

    def estimate(self, task: str, prompt_chars: int, calls: int = 1) -> dict:
        r = self.resolve(task)
        tin = max(1, prompt_chars // 4)
        tout = int(min(tin, 16000) * OUTPUT_FACTOR[r.effort]) + 500
        pin = r.catalog.price_in_per_mtok if r.catalog and r.catalog.price_in_per_mtok is not None else None
        pout = r.catalog.price_out_per_mtok if r.catalog and r.catalog.price_out_per_mtok is not None else None
        cost = ((tin * (pin or 0)) + (tout * (pout or 0))) / 1e6 * calls
        return {
            "task": task,
            "provider": r.connection.provider,
            "connection": r.connection.name,
            "model": r.model,
            "effort": r.effort,
            "tokens_in": tin * calls,
            "tokens_out": tout * calls,
            "cost_usd": round(cost, 6),
            "price_known": pin is not None,
            "context_window": r.catalog.context_window if r.catalog else 0,
        }

    def spent(self, scope: str) -> float:
        q = select(func.coalesce(func.sum(AICallLog.cost_usd), 0.0))
        if scope == "project":
            q = q.where(AICallLog.project_id == self.project_id)
        elif scope == "run":
            q = q.where(AICallLog.project_id == self.project_id, AICallLog.run_ref == self.run_ref)
        elif scope == "day":
            since = datetime.now(timezone.utc) - timedelta(days=1)
            q = q.where(AICallLog.created_at >= since)
        return float(self.db.scalar(q) or 0.0)

    def budgets(self) -> list[Budget]:
        q = select(Budget).where((Budget.project_id == self.project_id) | (Budget.project_id.is_(None)))
        return list(self.db.scalars(q))

    def check_budget(self, estimate_usd: float) -> None:
        for b in self.budgets():
            if b.scope == "run" and not self.run_ref:
                continue
            used = self.spent(b.scope)
            if used + estimate_usd > b.limit_usd:
                raise BudgetExceeded(f"{b.scope} budget of ${b.limit_usd:.2f} would be exceeded (used ${used:.4f})")
            if used + estimate_usd >= 0.8 * b.limit_usd:
                msg = f"Warning: {b.scope} budget is at {int((used + estimate_usd) / b.limit_usd * 100)} percent"
                if msg not in self.warnings:
                    self.warnings.append(msg)
            if not self.confirmed and estimate_usd > b.confirm_above_usd:
                raise ConfirmationRequired({"cost_usd": estimate_usd, "limit": b.confirm_above_usd})

    # ------------------------------------------------------------------ calls

    def _log(self, task, conn, model, effort, result: ChatResult | None, started, status="ok", error="", fallback=False, catalog=None):
        tin = result.tokens_in if result else 0
        tout = result.tokens_out if result else 0
        pin = catalog.price_in_per_mtok if catalog and catalog.price_in_per_mtok is not None else 0.0
        pout = catalog.price_out_per_mtok if catalog and catalog.price_out_per_mtok is not None else 0.0
        self.db.add(
            AICallLog(
                project_id=self.project_id,
                run_ref=self.run_ref,
                task=task,
                provider=conn.provider,
                model=model,
                effort=effort,
                tokens_in=tin,
                tokens_out=tout,
                cost_usd=(tin * pin + tout * pout) / 1e6,
                duration_ms=int((time.time() - started) * 1000),
                status=status,
                error=mask(error)[:2000],
                used_fallback=fallback,
            )
        )
        self.db.flush()

    def _call(self, task, conn, model, effort, system, prompt, max_tokens, images, catalog, fallback=False) -> ChatResult:
        provider = build_provider(self.db, conn)
        req = ChatRequest(system=system, prompt=prompt, model=model, effort=effort, max_tokens=max_tokens, images=images)
        delay = 2.0
        last: ProviderError | None = None
        for attempt in range(3):
            started = time.time()
            try:
                result = provider.chat(req)
                self._log(task, conn, model, effort, result, started, fallback=fallback, catalog=catalog)
                if not result.effort_applied and effort != "medium":
                    w = f"Effort is not supported by {model}. The setting was ignored."
                    if w not in self.warnings:
                        self.warnings.append(w)
                return result
            except ProviderError as exc:
                last = exc
                self._log(task, conn, model, effort, None, started, status="error", error=str(exc), fallback=fallback, catalog=catalog)
                if not exc.retryable:
                    break
                if attempt < 2:
                    time.sleep(delay)
                    delay *= 2
        raise last or ProviderError("Unknown error")

    def complete(self, task: str, system: str, prompt: str, max_tokens: int = 8000, images: list[bytes] | None = None) -> str:
        r = self.resolve(task)
        if r.connection.provider == "offline":
            raise ProviderError("Offline engine has no model")
        if not r.model:
            raise ProviderError(f"No model selected for {TASKS.get(task, {}).get('label', task)}. Pick one in AI settings.")
        system = mask(system)
        prompt = mask(prompt)
        tin = estimate_tokens(system + prompt)
        if r.catalog and r.catalog.context_window and tin > r.catalog.context_window * 0.9:
            raise ContextTooLarge(f"Input is about {tin} tokens, above the {r.catalog.context_window} token window of {r.model}")
        est = self.estimate(task, len(system) + len(prompt))
        self.check_budget(est["cost_usd"])
        try:
            return self._call(task, r.connection, r.model, r.effort, system, prompt, max_tokens, images or [], r.catalog).text
        except ProviderError as exc:
            fb = r.fallback_connection
            if not fb or not (r.fallback_model or fb.provider == "offline"):
                raise
            fb_provider = build_provider(self.db, fb)
            if fb_provider.paid and not fb.paid_approved:
                raise ProviderError(f"{exc}. The fallback model is paid and not approved, so it was not used.") from exc
            if fb.provider == "offline":
                raise
            fb_cat = self.db.scalar(select(ModelCatalogEntry).where(ModelCatalogEntry.connection_id == fb.id, ModelCatalogEntry.name == r.fallback_model))
            self.warnings.append(f"Primary model failed ({exc}). Used fallback {r.fallback_model}.")
            return self._call(task, fb, r.fallback_model, r.effort, system, prompt, max_tokens, images or [], fb_cat, fallback=True).text

    def complete_json(self, task: str, system: str, prompt: str, offline: Callable[[], Any], max_tokens: int = 16000, images: list[bytes] | None = None) -> Any:
        """Ask for JSON. With the offline engine, run the agent's rule-based ``offline`` function."""
        r = self.resolve(task)
        if r.connection.provider == "offline":
            started = time.time()
            value = offline()
            self._log(task, r.connection, "specpilot-rules", "n/a", ChatResult(text="", tokens_in=0, tokens_out=0), started)
            return value
        text = self.complete(task, system + "\nReturn only valid JSON. No prose.", prompt, max_tokens=max_tokens, images=images)
        try:
            return extract_json(text)
        except ValueError:
            repair = self.complete(task, "You fix JSON. Return only the corrected JSON.", f"Fix this into valid JSON:\n{text[:60000]}", max_tokens=max_tokens)
            return extract_json(repair)

    def context_limit_chars(self, task: str, default: int = 400_000) -> int:
        r = self.resolve(task)
        if r.catalog and r.catalog.context_window:
            return int(r.catalog.context_window * 4 * 0.6)
        return default


def chunk_text(text: str, size: int) -> list[str]:
    """Split text on paragraph borders into chunks under ``size`` characters (map step)."""
    if len(text) <= size:
        return [text]
    chunks, cur = [], []
    length = 0
    for para in text.split("\n\n"):
        if length + len(para) > size and cur:
            chunks.append("\n\n".join(cur))
            cur, length = [], 0
        while len(para) > size:
            chunks.append(para[:size])
            para = para[size:]
        cur.append(para)
        length += len(para) + 2
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


WORD_CONFIDENCE = {"very high": 0.95, "high": 0.85, "medium": 0.6, "moderate": 0.6, "low": 0.35, "very low": 0.15}


def to_confidence(value, default: float = 0.5) -> float:
    """A model's confidence as a number from 0 to 1. Models sometimes answer 'high', '80%' or '0.8'."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        v = float(value)
    else:
        text = str(value or "").strip().lower()
        if text in WORD_CONFIDENCE:
            return WORD_CONFIDENCE[text]
        import re as _re

        m = _re.search(r"-?\d+(?:\.\d+)?", text)
        if not m:
            return default
        v = float(m.group())
        if "%" in text:
            v /= 100
    if v > 1:
        v = v / 100 if v <= 100 else 1.0
    return max(0.0, min(1.0, v))
