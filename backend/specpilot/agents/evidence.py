"""What each test did, read from the files the step recorder wrote during a run.

One record per test case: the steps with the locator variable, the action and the value, every check, the
logs of the browser and a screenshot of the last page. Values of secrets are replaced before anything is kept.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from ..config import settings
from ..models import Project, Result
from ..security import mask_known, mask_secrets
from .defects import case_key

MAX_STEPS, MAX_LOG = 400, 60_000


def folder(project_id: int) -> Path:
    return settings.data_dir / "artifacts" / f"project-{project_id}" / "runs"


def _seen(action: str, value: str) -> str:
    """Say what was typed when it cannot be seen."""
    if action in ("fill", "type") and not value.strip():
        return f"({len(value)} space{'s' if len(value) > 1 else ''})" if value and not value.strip(" ") else "(empty)" if not value else repr(value)
    return value


class Evidence:
    def __init__(self, project: Project, run_id: int, root: Path, secrets: list[str]):
        self.secrets, self.root = secrets, root
        login = (project.settings or {}).get("login_flow") or {}
        self.names: dict = {**{f"LOGIN.{k}": {"label": label, "locator": f"css: {login[k]}"} for k, label in (("user", "User name"), ("password", "Password"), ("submit", "Sign in")) if login.get(k)},
                            **((project.settings or {}).get("element_map") or {})}
        self.work = root / ".autoqa" / "steps"
        self.keep = folder(project.id) / f"run-{run_id}"
        self.base = f"runs/run-{run_id}"
        self.attempts: dict[str, list[dict]] = {}
        self.n = 0

    def begin(self, docker: str | None = None) -> dict[str, str]:
        """Empty the folder for the next attempt. Returns the variables that switch recording on."""
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir(parents=True, exist_ok=True)
        self.n += 1
        path = "/work/.autoqa/steps" if docker else str(self.work)
        return {"AUTOQA_STEPS_DIR": path, "CYPRESS_AUTOQA_STEPS_DIR": path}

    def end(self) -> None:
        for file in sorted(self.work.glob("*.jsonl")):
            rec = self._read(file)
            shot = file.with_suffix(".png")
            if not shot.exists():  # Cypress keeps its pictures in its own folder
                shot = next(iter(self.root.glob(f"**/screenshots/**/autoqa-{file.stem}.png")) if (self.root / "cypress").exists() else iter(()), shot)
            if shot.exists() and shot.stat().st_size:
                self.keep.mkdir(parents=True, exist_ok=True)
                name = f"{re.sub(r'[^A-Za-z0-9_-]', '_', file.stem)}-{self.n}.png"
                shutil.move(str(shot), self.keep / name)
                rec["screenshot"] = f"{self.base}/{name}"
            self.attempts.setdefault(case_key(file.stem) or file.stem, []).append({**rec, "attempt": self.n})
        shutil.rmtree(self.work, ignore_errors=True)

    def _clean(self, text: str) -> str:
        return mask_secrets(mask_known(str(text), self.secrets))

    def _read(self, file: Path) -> dict:
        steps, logs, page = [], [], {}
        first = None
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue  # the test was stopped while it wrote this line
            at = e.get("t") or 0
            first = first or at
            if e.get("kind") == "step" and len(steps) < MAX_STEPS:
                name = str(e.get("element", ""))
                about = self.names.get(name) or {}
                steps.append({"at": round((at - first) / 1000, 1), "element": about.get("name") or name, "label": about.get("label", ""), "locator": about.get("locator") or (f"css: {name}" if re.match(r"[#.\[]", name) else ""),
                              "action": str(e.get("action", "")), "value": _seen(str(e.get("action", "")), self._clean(e.get("value", "")))[:500]})
            elif e.get("kind") == "check" and len(steps) < MAX_STEPS:
                steps.append({"at": round((at - first) / 1000, 1), "element": "", "label": "", "locator": "", "action": "check", "value": self._clean(e.get("text", ""))[:500]})
            elif e.get("kind") == "log":
                time = datetime.fromtimestamp(at / 1000, timezone.utc).strftime("%H:%M:%S") if at else ""
                logs.append(f"{time} [{e.get('level', '')}] {self._clean(e.get('text', ''))}")
            elif e.get("kind") == "page":
                page = e
        return {"steps": steps, "logs": "\n".join(logs)[:MAX_LOG], "page_url": self._clean(page.get("url", ""))[:2000], "screenshot": ""}

    def fill(self, res: Result, outcomes: list[str]) -> None:
        """Give a result the record of its last failed attempt, or of its last attempt when none failed."""
        mine = self.attempts.get(case_key(res.test_name)) or []
        if not mine:
            return
        failed = [i for i, o in enumerate(outcomes) if o == "failed"]
        rec = mine[failed[-1]] if failed and len(mine) == len(outcomes) else mine[-1]
        steps = [dict(s, result="done") for s in rec["steps"]]
        if steps:
            # Nothing is written after the step that failed, so the last one is where the test stopped.
            bad = bool(failed) and res.status not in ("passed", "skipped", "not_verified")
            steps[-1]["result"] = "failed" if bad else "passed" if steps[-1]["action"] == "check" else "done"
            for s in steps[:-1]:
                s["result"] = "passed" if s["action"] == "check" else "done"
        res.steps, res.logs, res.screenshot, res.page_url = steps, rec["logs"], rec["screenshot"], rec["page_url"]
