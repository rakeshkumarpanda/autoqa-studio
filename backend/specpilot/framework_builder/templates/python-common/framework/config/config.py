"""One typed, read-only configuration for the whole framework.

Values are read in this order. The first one found wins.
  1. Environment variables, including ones set on the command line (ENV=qa BROWSER=firefox pytest)
  2. .env in the project root (your local secrets, never committed)
  3. environments/<ENV>.env (shared settings per environment)
  4. The defaults below
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _parse_env_file(file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not file.exists():
        return values
    for raw in file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


@dataclass(frozen=True)
class Config:
    env: str
    base_url: str
    browser: str
    headless: bool
    grid_url: str
    timeout_ms: int
    retries: int
    username: str
    password: str
    report_dir: str
    report_single_file: bool

    @property
    def timeout_seconds(self) -> float:
        return self.timeout_ms / 1000


def _merged(env_name: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    merged.update(_parse_env_file(ROOT / "environments" / f"{env_name}.env"))
    merged.update(_parse_env_file(ROOT / ".env"))
    merged.update({k: v for k, v in os.environ.items()})
    return merged


_ENV_NAME = os.getenv("ENV") or os.getenv("TEST_ENV") or "qa"
_SETTINGS = _merged(_ENV_NAME)


def _load() -> Config:
    env_name = _ENV_NAME
    merged = _SETTINGS

    def text(key: str, default: str = "") -> str:
        return merged.get(key, default) or default

    def number(key: str, default: int) -> int:
        try:
            return int(merged.get(key, ""))
        except ValueError:
            return default

    def flag(key: str, default: bool) -> bool:
        value = merged.get(key, "")
        return default if value == "" else value.strip().lower() in ("1", "true", "yes", "on")

    in_ci = flag("CI", False)
    return Config(
        env=env_name,
        base_url=text("BASE_URL"),
        browser=text("BROWSER", "chromium").lower(),
        headless=flag("HEADLESS", True),
        grid_url=text("GRID_URL"),
        timeout_ms=number("TIMEOUT_MS", 30_000),
        retries=number("RETRIES", 1 if in_ci else 0),
        username=text("TEST_USERNAME"),
        password=text("TEST_PASSWORD"),
        report_dir=text("REPORT_DIR", "reports"),
        report_single_file=flag("REPORT_SINGLE_FILE", False),
    )


config = _load()


def masked() -> dict:
    """The settings with secrets hidden, safe to log or show in the report."""
    return {k: ("********" if re.search(r"pass|token|secret|key", k, re.I) and v else v) for k, v in asdict(config).items()}


def setting(key: str, default: str = "") -> str:
    """Reads any other setting by name, for keys of your own such as SAMPLE_APP_URL. Same order as the config."""
    return _SETTINGS.get(key, "") or default


def require_setting(name: str) -> str:
    """Stops early with a clear message when a required setting is missing."""
    value = getattr(config, name, "")
    if value in ("", None):
        raise RuntimeError(f"Missing setting {name}. Add it to environments/{config.env}.env, to .env, or as an environment variable.")
    return str(value)
