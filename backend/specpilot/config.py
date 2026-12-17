"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _list(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return default
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("SPECPILOT_DATA_DIR", "./data")).resolve())
    database_url: str = os.environ.get("SPECPILOT_DATABASE_URL", "")
    secret_key: str = os.environ.get("SPECPILOT_SECRET_KEY", "")
    public_url: str = os.environ.get("SPECPILOT_PUBLIC_URL", "http://localhost:8000")
    # Hosts the exploration and execution agents must never touch (section 11.4).
    blocked_hosts: list[str] = field(
        default_factory=lambda: _list(os.environ.get("SPECPILOT_BLOCKED_HOSTS"), ["prod.", "production.", "www."])
    )
    browser_path: str = os.environ.get("SPECPILOT_BROWSER_PATH", "")
    headless: bool = os.environ.get("SPECPILOT_HEADLESS", "1") != "0"
    # Allow file:// repo URLs (demo and air-gapped installs only).
    allow_local_repos: bool = os.environ.get("SPECPILOT_ALLOW_LOCAL_REPOS", "0") == "1"
    # Max workers for background jobs.
    job_workers: int = int(os.environ.get("SPECPILOT_JOB_WORKERS", "4"))

    def __post_init__(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for sub in ("uploads", "repos", "exports", "workspaces", "artifacts"):
            (self.data_dir / sub).mkdir(exist_ok=True)
        if not self.database_url:
            self.database_url = f"sqlite:///{self.data_dir / 'specpilot.db'}"

    def oauth(self, provider: str) -> tuple[str, str]:
        key = provider.upper()
        return (
            os.environ.get(f"SPECPILOT_{key}_CLIENT_ID", ""),
            os.environ.get(f"SPECPILOT_{key}_CLIENT_SECRET", ""),
        )


settings = Settings()
