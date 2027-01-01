"""Core data model (plan section 12).

Secret values (passwords, keys, tokens, OTPs) are never stored in these tables
in plain text. Secrets live in the ``secrets`` table encrypted, and other
tables only hold a pointer to them.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    client: Mapped[str] = mapped_column(String(200), default="")
    product: Mapped[str] = mapped_column(String(200), default="")
    domain: Mapped[str] = mapped_column(String(50), default="generic")  # generic | insurance
    app_type: Mapped[str] = mapped_column(String(10), default="web")  # web | api | both
    app_url: Mapped[str] = mapped_column(String(500), default="")
    stage: Mapped[str] = mapped_column(String(40), default="inputs")
    template_mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)

    documents: Mapped[list[Document]] = relationship(back_populates="project", cascade="all, delete-orphan")
    repositories: Mapped[list[Repository]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Secret(TimestampMixin, Base):
    """Encrypted secret store. ``ciphertext`` is Fernet encrypted."""

    __tablename__ = "secrets"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    environment_id: Mapped[int | None] = mapped_column(ForeignKey("environments.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(40))  # api_key | vcs_token | password | totp | storage_state | postman_env | username
    name: Mapped[str] = mapped_column(String(200))
    ciphertext: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Environment(TimestampMixin, Base):
    __tablename__ = "environments"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(20), default="test")  # test | qa | staging
    allowlisted: Mapped[bool] = mapped_column(Boolean, default=True)
    otp_method: Mapped[str] = mapped_column(String(20), default="manual")  # manual | totp | mailbox | none
    otp_wait_seconds: Mapped[int] = mapped_column(Integer, default=180)
    max_login_attempts: Mapped[int] = mapped_column(Integer, default=2)
    allow_irreversible: Mapped[bool] = mapped_column(Boolean, default=False)


class TestAccountRef(TimestampMixin, Base):
    """Pointer to test credentials in the secret store. Holds no values."""

    __tablename__ = "test_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    environment_id: Mapped[int] = mapped_column(ForeignKey("environments.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(100))
    username_secret_id: Mapped[int | None] = mapped_column(ForeignKey("secrets.id"), nullable=True)
    password_secret_id: Mapped[int | None] = mapped_column(ForeignKey("secrets.id"), nullable=True)
    totp_secret_id: Mapped[int | None] = mapped_column(ForeignKey("secrets.id"), nullable=True)
    storage_state_secret_id: Mapped[int | None] = mapped_column(ForeignKey("secrets.id"), nullable=True)


class AIProviderConnection(TimestampMixin, Base):
    __tablename__ = "ai_connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    provider: Mapped[str] = mapped_column(String(40))  # see ai.registry.PROVIDERS
    base_url: Mapped[str] = mapped_column(String(500), default="")
    secret_id: Mapped[int | None] = mapped_column(ForeignKey("secrets.id"), nullable=True)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    paid_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="untested")
    last_test: Mapped[dict] = mapped_column(JSON, default=dict)
    catalog_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelCatalogEntry(Base):
    __tablename__ = "model_catalog"
    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("ai_connections.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    context_window: Mapped[int] = mapped_column(Integer, default=0)
    vision: Mapped[bool] = mapped_column(Boolean, default=False)
    tool_use: Mapped[bool] = mapped_column(Boolean, default=False)
    effort_support: Mapped[bool] = mapped_column(Boolean, default=False)
    price_in_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_out_per_mtok: Mapped[float | None] = mapped_column(Float, nullable=True)


class TaskModelSetting(Base):
    __tablename__ = "task_model_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    task: Mapped[str] = mapped_column(String(60))
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("ai_connections.id", ondelete="SET NULL"), nullable=True)
    model: Mapped[str] = mapped_column(String(200), default="")
    effort: Mapped[str] = mapped_column(String(10), default="medium")
    fallback_connection_id: Mapped[int | None] = mapped_column(ForeignKey("ai_connections.id", ondelete="SET NULL"), nullable=True)
    fallback_model: Mapped[str] = mapped_column(String(200), default="")


class AICallLog(TimestampMixin, Base):
    __tablename__ = "ai_call_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    run_ref: Mapped[str] = mapped_column(String(60), default="")
    task: Mapped[str] = mapped_column(String(60))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(200))
    effort: Mapped[str] = mapped_column(String(10))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ok")
    error: Mapped[str] = mapped_column(Text, default="")
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False)


class Budget(Base):
    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    scope: Mapped[str] = mapped_column(String(10))  # project | run | day
    limit_usd: Mapped[float] = mapped_column(Float)
    confirm_above_usd: Mapped[float] = mapped_column(Float, default=1.0)


class VCSAccount(TimestampMixin, Base):
    __tablename__ = "vcs_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))  # github | gitlab | bitbucket | azure
    username: Mapped[str] = mapped_column(String(200), default="")
    host: Mapped[str] = mapped_column(String(200), default="")
    token_secret_id: Mapped[int] = mapped_column(ForeignKey("secrets.id"))
    scopes: Mapped[str] = mapped_column(String(500), default="")


class Repository(TimestampMixin, Base):
    __tablename__ = "repositories"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))  # dev | qa
    provider: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(String(500))
    branch: Mapped[str] = mapped_column(String(200), default="")
    account_id: Mapped[int | None] = mapped_column(ForeignKey("vcs_accounts.id", ondelete="SET NULL"), nullable=True)
    local_path: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(20), default="new")
    index: Mapped[dict] = mapped_column(JSON, default=dict)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship(back_populates="repositories")


class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))  # pdf | docx | xlsx | md | txt
    path: Mapped[str] = mapped_column(String(500))
    sections: Mapped[list] = mapped_column(JSON, default=list)
    role: Mapped[str] = mapped_column(String(30), default="requirements")  # requirements | postman | postman_env | template | rate_table

    project: Mapped[Project] = relationship(back_populates="documents")


class Requirement(TimestampMixin, Base):
    __tablename__ = "requirements"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20), default="requirement")  # requirement | business_rule | pricing_rule
    module: Mapped[str] = mapped_column(String(200), default="")
    feature: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    source_ref: Mapped[str] = mapped_column(String(500), default="")
    derived: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | rejected
    version: Mapped[int] = mapped_column(Integer, default=1)
    details: Mapped[dict] = mapped_column(JSON, default=dict)  # pricing factors, rounding, order
    generated: Mapped[dict] = mapped_column(JSON, default=dict)  # title and description as last generated, to notice hand edits
    proposed: Mapped[dict] = mapped_column(JSON, default=dict)  # newer wording from the source, waiting for a person


class TestCase(TimestampMixin, Base):
    __tablename__ = "test_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(40))
    requirement_key: Mapped[str] = mapped_column(String(40), default="")
    module: Mapped[str] = mapped_column(String(200), default="")
    feature: Mapped[str] = mapped_column(String(200), default="")
    scenario: Mapped[str] = mapped_column(String(500), default="")
    title: Mapped[str] = mapped_column(String(500))
    test_type: Mapped[str] = mapped_column(String(40), default="Positive")
    technique: Mapped[str] = mapped_column(String(60), default="")
    priority: Mapped[str] = mapped_column(String(10), default="Medium")
    preconditions: Mapped[str] = mapped_column(Text, default="")
    test_data: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[list] = mapped_column(JSON, default=list)
    expected: Mapped[str] = mapped_column(Text, default="")
    automation_candidate: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    decision: Mapped[str] = mapped_column(String(20), default="")
    comments: Mapped[str] = mapped_column(Text, default="")
    derived: Mapped[bool] = mapped_column(Boolean, default=False)


class SuspectedDefect(TimestampMixin, Base):
    __tablename__ = "suspected_defects"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(60))
    file: Mapped[str] = mapped_column(String(500), default="")
    line: Mapped[int] = mapped_column(Integer, default=0)
    rule_ref: Mapped[str] = mapped_column(String(200), default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(10), default="Medium")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(20), default="suspected")  # suspected | confirmed | rejected | fixed | reopened
    source: Mapped[str] = mapped_column(String(20), default="code_review")  # code_review | execution
    comments: Mapped[str] = mapped_column(Text, default="")
    match_key: Mapped[str] = mapped_column(String(300), default="")  # recognises the same problem in later runs and reviews
    seen_count: Mapped[int] = mapped_column(Integer, default=1)
    last_seen: Mapped[str] = mapped_column(String(100), default="")
    history: Mapped[list] = mapped_column(JSON, default=list)
    test_case_keys: Mapped[list] = mapped_column(JSON, default=list)  # approved test cases this problem would fail


class FrameworkProfile(TimestampMixin, Base):
    __tablename__ = "framework_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(10))  # repo | wizard
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)


class PageObject(TimestampMixin, Base):
    __tablename__ = "page_objects"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500))
    elements: Mapped[list] = mapped_column(JSON, default=list)
    network: Mapped[list] = mapped_column(JSON, default=list)
    path: Mapped[str] = mapped_column(String(500), default="")
    code: Mapped[str] = mapped_column(Text, default="")
    checks: Mapped[dict] = mapped_column(JSON, default=dict)


class Script(TimestampMixin, Base):
    __tablename__ = "scripts"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))  # web | api | page | support | changed (a file of the existing repository)
    path: Mapped[str] = mapped_column(String(500))
    code: Mapped[str] = mapped_column(Text)
    test_case_keys: Mapped[list] = mapped_column(JSON, default=list)
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | in_pr


class Run(TimestampMixin, Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    environment_id: Mapped[int | None] = mapped_column(ForeignKey("environments.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    reruns: Mapped[int] = mapped_column(Integer, default=3)
    command: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    log: Mapped[str] = mapped_column(Text, default="")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Result(Base):
    __tablename__ = "results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    test_name: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20))  # passed | failed | flaky | blocked | skipped | needs_human
    attempts: Mapped[list] = mapped_column(JSON, default=list)
    classification: Mapped[str] = mapped_column(String(40), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    message: Mapped[str] = mapped_column(Text, default="")
    fixed: Mapped[bool] = mapped_column(Boolean, default=False)
    fix_note: Mapped[str] = mapped_column(Text, default="")
    triage_status: Mapped[str] = mapped_column(String(20), default="open")  # open | confirmed | quarantined | resolved
    steps: Mapped[list] = mapped_column(JSON, default=list)  # what the test did: element, action, value, checks
    logs: Mapped[str] = mapped_column(Text, default="")
    screenshot: Mapped[str] = mapped_column(String(300), default="")  # last page, below the artifacts folder
    page_url: Mapped[str] = mapped_column(Text, default="")


class RuntimePrompt(TimestampMixin, Base):
    """A pause waiting for a person to type a credential or OTP. Never stores the value."""

    __tablename__ = "runtime_prompts"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    run_ref: Mapped[str] = mapped_column(String(60), default="")
    site: Mapped[str] = mapped_column(String(500))
    environment: Mapped[str] = mapped_column(String(100), default="")
    field_type: Mapped[str] = mapped_column(String(30))  # username | password | otp | security_answer
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | answered | timeout | cancelled
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=180)
    save_requested: Mapped[bool] = mapped_column(Boolean, default=False)


class ReviewImport(TimestampMixin, Base):
    __tablename__ = "review_imports"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    gate: Mapped[str] = mapped_column(String(5))
    filename: Mapped[str] = mapped_column(String(300))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class AuditEvent(TimestampMixin, Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    actor: Mapped[str] = mapped_column(String(60), default="user")
    action: Mapped[str] = mapped_column(String(100))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Job(TimestampMixin, Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | running | done | failed | waiting
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
