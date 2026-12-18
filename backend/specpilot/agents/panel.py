"""A panel of three AI tester agents that compete and challenge each other.

Round 1, propose: each agent looks at the same input from its own angle and
proposes items that are not yet on the list.
Round 2, challenge: each agent reviews what the other agents proposed. It adds
anything they all missed and votes to reject items that are wrong, duplicated
or not testable, with a reason.
Merge: an item stays unless at least two agents reject it. Items from the rule
engine (the floor) always stay, so the panel can only add coverage.

The panel works for any application. Nothing in it is specific to one site or
domain: the agents only see the screens, rules and documents of the project.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from ..ai.layer import AILayer

PERSONAS: list[dict] = [
    {
        "id": "functional",
        "name": "Functional analyst",
        "brief": "You make sure every feature does what the business expects: happy paths, business rules, calculations, "
                 "workflows and state changes, data saved and shown correctly across screens, integrations and API contracts.",
    },
    {
        "id": "adversarial",
        "name": "Adversarial tester",
        "brief": "You try to break the application: empty, invalid, extreme and malicious input, boundaries, wrong order of steps, "
                 "double clicks, back button, refresh, expired sessions, two tabs at once, missing permissions and the OWASP Top 10.",
    },
    {
        "id": "user",
        "name": "User advocate",
        "brief": "You test as real people use the product: usability, clear error messages, empty and loading states, accessibility "
                 "(WCAG 2.1 AA), keyboard use, mobile and browser differences, performance as users feel it, consistency and wording.",
    },
]

ROUND1 = """{brief}
You are one of three senior testers on a panel. The others have different specialities, and you compete to find what they miss.
Study the input and propose {what} that are NOT already on the list below. Be specific to what the input shows.
Do not repeat or reword items already listed. Quality over quantity, but leave nothing important out.
Return a JSON array of objects with keys: {keys}."""

ROUND2 = """{brief}
You are reviewing the proposals of the other two testers on your panel.
1. Reject any proposal that is wrong for this application, a duplicate of another item, or not testable. Give a short reason.
2. Add {what} that all of you still missed.
Return a JSON object: {{"reject": [{{"id": "<id>", "reason": "..."}}], "add": [<objects with keys: {keys}>]}}."""


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", (text or "").lower()).strip()


def run_panel(
    ai: AILayer,
    task: str,
    what: str,
    keys: str,
    context: str,
    floor: list[dict],
    title_of: Callable[[dict], str] = lambda x: str(x.get("title", "")),
    progress: Callable[[int, str], None] = lambda p, m="": None,
    max_listed: int = 400,
) -> tuple[list[dict], dict]:
    """Return floor plus the panel's surviving items, and a short report of who found what."""
    if ai.is_offline(task):
        return floor, {"used": False, "reason": "No AI is connected, so only the rule engine ran."}
    known = {_norm(title_of(x)) for x in floor}
    listed = "\n".join(f"- {title_of(x)}" for x in floor[:max_listed])
    proposals: list[dict] = []
    report: dict[str, Any] = {"used": True, "agents": {}}
    for i, persona in enumerate(PERSONAS):
        progress(i, f"{persona['name']} is proposing {what}")
        system = ROUND1.format(brief=persona["brief"], what=what, keys=keys)
        try:
            got = ai.complete_json(task, system, f"{context}\n\nAlready on the list:\n{listed or '- (nothing yet)'}", offline=lambda: [])
        except Exception as exc:  # noqa: BLE001 - one agent failing must not stop the others
            ai.warnings.append(f"{persona['name']} could not answer: {str(exc)[:200]}")
            got = []
        items = got if isinstance(got, list) else (got or {}).get("items", [])
        kept = 0
        for it in items:
            if not isinstance(it, dict):
                continue
            n = _norm(title_of(it))
            if not n or n in known:
                continue
            known.add(n)
            it["_id"] = f"{persona['id']}-{len(proposals) + 1}"
            it["_by"] = persona["id"]
            proposals.append(it)
            kept += 1
        report["agents"][persona["id"]] = {"name": persona["name"], "proposed": kept, "added_in_review": 0, "rejected_votes": 0}

    votes: dict[str, list[str]] = {}
    for i, persona in enumerate(PERSONAS):
        others = [p for p in proposals if p["_by"] != persona["id"]]
        if not others:
            continue
        progress(3 + i, f"{persona['name']} is challenging the other agents")
        listing = json.dumps([{"id": p["_id"], "title": title_of(p), "detail": str(p.get("description") or p.get("expected") or "")[:200]} for p in others])[:60000]
        system = ROUND2.format(brief=persona["brief"], what=what, keys=keys)
        try:
            got = ai.complete_json(task, system, f"{context}\n\nProposals from the other testers:\n{listing}\n\nAlso already covered:\n{listed[:20000]}", offline=lambda: {})
        except Exception as exc:  # noqa: BLE001
            ai.warnings.append(f"{persona['name']} could not review: {str(exc)[:200]}")
            got = {}
        got = got if isinstance(got, dict) else {}
        for r in got.get("reject", []) or []:
            if isinstance(r, dict) and r.get("id"):
                votes.setdefault(str(r["id"]), []).append(f"{persona['name']}: {str(r.get('reason', ''))[:200]}")
                report["agents"][persona["id"]]["rejected_votes"] += 1
        for it in got.get("add", []) or []:
            if not isinstance(it, dict):
                continue
            n = _norm(title_of(it))
            if not n or n in known:
                continue
            known.add(n)
            it["_id"] = f"{persona['id']}-r{len(proposals) + 1}"
            it["_by"] = persona["id"]
            proposals.append(it)
            report["agents"][persona["id"]]["added_in_review"] += 1

    survivors, dropped = [], []
    for p in proposals:
        reasons = votes.get(p["_id"], [])
        if len(reasons) >= 2:
            dropped.append({"title": title_of(p), "by": p["_by"], "reasons": reasons})
            continue
        p["panel_agent"] = next(x["name"] for x in PERSONAS if x["id"] == p["_by"])
        p.pop("_id", None)
        p.pop("_by", None)
        survivors.append(p)
    report.update({"floor": len(floor), "proposed": len(proposals), "kept": len(survivors), "dropped": len(dropped), "dropped_items": dropped[:30]})
    return floor + survivors, report
