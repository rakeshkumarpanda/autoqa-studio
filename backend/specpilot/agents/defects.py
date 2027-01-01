"""One record per defect, however often it is found.

A run or a code review that finds the same problem again updates the record it already has:
- suspected and confirmed defects stay as they are, with fresh evidence
- a defect that was fixed and is back becomes "reopened"
- a defect a person rejected stays rejected
An open defect whose test passes, or whose code no longer has the problem, becomes "fixed".
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Project, SuspectedDefect, now

OPEN = ("suspected", "confirmed", "reopened")


def case_key(test_name: str) -> str:
    """The test case a test belongs to. Each tool writes it its own way: TC-0012, tc_0012, "tc 0012", tc0012."""
    m = re.search(r"(?i)(?<![a-z])tc[-_ ]?(\d{3,})", test_name or "")
    return f"TC-{m.group(1)}" if m else ""


def test_key(test_name: str) -> str:
    """What stays the same about a test from run to run."""
    return case_key(test_name) or re.sub(r"\s+", " ", (test_name or "").split("::")[-1]).strip().lower()[:180]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", (text or "").lower()))


class Register:
    """The defects of one project from one source (execution or code_review)."""

    def __init__(self, db: Session, project: Project, source: str, seen_in: str):
        self.db, self.project, self.source, self.seen_in = db, project, source, seen_in
        everything = list(db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project.id).order_by(SuspectedDefect.id)))
        self.rows = [d for d in everything if d.source == source]
        self._last = max([int(m.group(1)) for d in everything if (m := re.search(r"(\d+)$", d.key or ""))], default=0)
        self.touched: set[int] = set()

    def find(self, match_key: str) -> SuspectedDefect | None:
        """The record for this problem. A project may hold copies from older versions: a person's decision wins."""
        hits = [d for d in self.rows if d.match_key == match_key]
        rank = {"rejected": 0, "confirmed": 1, "reopened": 2, "fixed": 3, "suspected": 4}
        return min(hits, key=lambda d: (rank.get(d.status, 5), d.id), default=None)

    def find_similar(self, file: str, title: str) -> SuspectedDefect | None:
        """A finding an AI worded differently this time."""
        want, best, score = _words(title), None, 0.6
        for d in self.rows:
            if d.id in self.touched or d.file != file:
                continue
            have = _words(d.title)
            s = len(want & have) / max(1, len(want | have))
            if s >= score:
                best, score = d, s
        return best

    def report(self, match_key: str, existing: SuspectedDefect | None = None, **fields) -> SuspectedDefect:
        d = existing or self.find(match_key)
        if d is None:
            self._last += 1
            d = SuspectedDefect(project_id=self.project.id, key=f"SD-{self._last:04d}", source=self.source, match_key=match_key[:300], status="suspected", history=[], seen_count=0, **fields)
            self.db.add(d)
            self.rows.append(d)
            self._note(d, "Found")
        else:
            d.match_key = match_key[:300]
            for k in ("file", "line", "evidence", "test_case_keys"):
                if k in fields:
                    setattr(d, k, fields[k])
            if d.status == "fixed":
                d.status = "reopened"
                self._note(d, "Reopened")
        d.seen_count = (d.seen_count or 0) + 1
        d.last_seen = self.seen_in[:100]
        self.db.flush()
        self.touched.add(d.id)
        return d

    def fixed(self, d: SuspectedDefect) -> None:
        if d.status in OPEN and d.id not in self.touched:
            d.status = "fixed"
            self._note(d, "Fixed")

    def _note(self, d: SuspectedDefect, what: str) -> None:
        d.history = [*(d.history or []), {"event": what, "in": self.seen_in, "at": now().isoformat(timespec="seconds")}][-50:]
