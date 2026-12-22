"""Test design agent (plan sections 7.5 and 8).

Builds test cases for each approved requirement across the coverage set,
using equivalence partitioning, boundary value analysis, decision tables,
state transitions and pairwise combinations.
"""

from __future__ import annotations

import itertools
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.layer import AILayer
from ..field_rules import KIND_NAMES, field_from_text, invalid_values, kind_of, valid_value
from ..models import Project, Requirement, TestCase

CATEGORIES = [
    "Positive", "Negative", "Boundary and edge", "Functional", "Pricing and rating", "Security", "Usability",
    "Accessibility", "Compatibility", "Performance", "Integration and API", "Data integrity",
]

SYSTEM = f"""You are a senior QA engineer designing manual test cases that will later be automated.
Write detailed, executable steps, concrete test data and a precise expected result for each case.
Cover these categories where they apply: {', '.join(CATEGORIES)}.
Use equivalence partitioning, boundary value analysis, decision tables, state transitions and pairwise combinations.
For pricing rules, the documented rate table or formula is the test oracle. Compute expected values from it, never from code.
Security cases follow OWASP Top 10. Accessibility cases follow WCAG 2.1 AA.
Output a JSON array. Each object has keys: requirement_key, module, feature, scenario, title, test_type (one of the categories),
technique, priority (High | Medium | Low), preconditions, test_data, steps (array of {{"action": str, "expected": str}}), expected, automation_candidate (bool)."""


def _numbers(text: str) -> list[float]:
    return [float(n) for n in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)(?!\w|\.\d)", text)][:6]


def _fmt(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


def _case(req: Requirement, test_type: str, title: str, steps: list[tuple[str, str]], expected: str, data: str = "", technique: str = "", priority: str = "Medium", pre: str = "", scenario: str = "", auto: bool = True) -> dict:
    return {
        "requirement_key": req.key, "module": req.module, "feature": req.feature, "scenario": scenario or req.title,
        "title": title, "test_type": test_type, "technique": technique, "priority": priority,
        "preconditions": pre or "User is signed in on the test environment with a role that can use this feature.",
        "test_data": data, "steps": [{"action": a, "expected": e} for a, e in steps], "expected": expected, "automation_candidate": auto,
    }


def _yes(value) -> bool:
    """A model may answer true, "yes", "false" or "no"."""
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "no", "n", "0", "manual", "")
    return bool(value)


def _show(value: str) -> str:
    """A typed value as a reader sees it: quotes, with tabs and new lines spelled out."""
    return json.dumps(value, ensure_ascii=False)


def field_rule_cases(r: Requirement, kind: str, field: dict, opener: str) -> list[dict]:
    """One positive case and one negative case per standard invalid value of the field's data type."""
    label = str(field.get("label") or field.get("name") or "the field").strip()
    kname = KIND_NAMES[kind]
    out = []
    good = valid_value(kind, field)
    if good is not None:
        out.append(_case(r, "Positive", f"{label} accepts a valid {kname}", [
            (opener, "The screen loads"),
            (f"Enter {_show(good)} in {label} and valid values in the other fields", "The value is accepted"),
            ("Submit the form", "No validation message for " + label),
        ], f"{label} accepts {_show(good)} and the form moves on.", data=json.dumps({label: good}, ensure_ascii=False),
            technique=f"Equivalence partitioning (valid class), {kname} field checklist", priority="High", scenario=f"{label} field validation"))
    for x in invalid_values(kind, field):
        if x["value"] is None:
            enter = x["note"] or f"Use input: {x['name']}"
            data = x["name"]
        else:
            enter = f"Enter {_show(x['value'])} in {label}" + (" (leave it empty)" if x["value"] == "" else "")
            data = json.dumps({label: x["value"]}, ensure_ascii=False)
        expected = f"The app rejects the value with a clear message next to {label} and does not move on."
        if x["note"] and x["value"] is not None:
            expected += " Note: " + x["note"]
        prio = "High" if x["name"].startswith(("Blank", "Missing", "Only spaces", "Spaces only")) or kind in ("email", "file") else "Medium"
        out.append(_case(r, "Negative", f"{label}: reject {x['name'][:90]}", [
            (opener, "The screen loads"),
            (enter + ". Fill the other fields with valid values", "The value is entered"),
            ("Submit the form", "A validation message is shown for " + label),
        ], expected, data=data, technique=f"Equivalence partitioning (invalid class), {kname} field checklist", priority=prio,
            scenario=f"{label} field validation", auto=x["auto"]))
    return out


def offline_cases(project: Project, reqs: list[Requirement]) -> list[dict]:
    cases: list[dict] = []
    open_step = f"Open the {{feature}} screen{' at ' + project.app_url if project.app_url else ''}"
    journeys = (getattr(project, "settings", None) or {}).get("journeys") or []
    seen_fields: set[tuple] = set()
    for r in reqs:
        jidx = (r.details or {}).get("journey") if isinstance(getattr(r, "details", None), dict) else None
        if jidx is not None and 0 <= jidx < len(journeys):
            j = journeys[jidx]
            steps = []
            for st in j.get("steps", []):
                a = st.get("action")
                if a == "goto":
                    steps.append((f"Open {st.get('path')}", "The screen loads (sign in first if asked)"))
                elif a == "fill":
                    steps.append((f"Enter {st.get('label') or 'the field'}: " + (f"the sandbox test card value from {st['env']}" if st.get("env") else str(st.get("value", ""))), "The value is accepted"))
                elif a == "select":
                    steps.append((f"Choose {st.get('value')} in {st.get('label') or 'the list'}", "The option is selected"))
                elif a == "check":
                    steps.append((f"Tick {st.get('label') or 'the box'}", "The box is ticked"))
                elif a == "click":
                    steps.append((f"Click {st.get('label') or 'the button'}", "The app moves to the next step"))
            cases.append(_case(r, "Functional", f"End-to-end: {r.title[:110]}", steps,
                               f"The flow completes and the confirmation screen shows '{j.get('final_heading') or j.get('final_path')}'. The new record (for example the order) is created once.",
                               data="Test account, sample shipping data, sandbox test card from the environment", technique="End-to-end scenario (use case testing)", priority="High",
                               pre="Full journey is on for the test environment. The test account and sandbox card are saved.", scenario="Full journey"))
            continue
        feat = r.feature or r.module or "feature"
        opener = open_step.format(feature=feat)
        det = r.details if isinstance(getattr(r, "details", None), dict) else {}
        if det.get("field_rules") and det.get("field"):
            key = ((r.module or "").lower(), str(det["field"].get("label", "")).lower(), det["field_rules"])
            if key not in seen_fields:
                seen_fields.add(key)
                cases += field_rule_cases(r, det["field_rules"], det["field"], opener)
            continue
        doc_field = field_from_text(r.title, r.description or "") if not r.derived else None
        if doc_field:
            kind = kind_of(doc_field)
            key = ((r.module or "").lower(), doc_field["label"].lower(), kind)
            if key not in seen_fields:
                seen_fields.add(key)
                cases += field_rule_cases(r, kind, doc_field, opener)
        text = f"{r.title} {r.description}"
        low = text.lower()
        cases.append(_case(r, "Positive", f"Verify {r.title[:110]}", [
            (opener, "The screen loads without errors"),
            ("Enter valid data that meets the rule", "Fields accept the values"),
            ("Submit the form or trigger the action", "The action completes"),
        ], f"The system behaves as stated: {r.description[:300]}", data="Valid values for every mandatory field", technique="Equivalence partitioning (valid class)", priority="High"))
        if re.search(r"\b(must|required|mandatory|shall|only|cannot|not allowed|at least|at most|invalid|reject)\b", low):
            cases.append(_case(r, "Negative", f"Reject input that breaks: {r.title[:100]}", [
                (opener, "The screen loads"),
                ("Enter data that violates the rule (wrong format, missing required value or out of range)", "The field shows a validation message"),
                ("Try to submit", "Submission is blocked"),
            ], "The system rejects the input with a clear error message and saves nothing.", data="Invalid class values: empty, wrong type, wrong format", technique="Equivalence partitioning (invalid class)", priority="High"))
        nums = _numbers(text)
        # Boundary tests only make sense for a limit, not for any number in the text (counts, ids, years).
        is_limit = re.search(r"\b(between|at least|at most|minimum|maximum|min|max|characters?|range|limit|limits|up to|no more than|no less than|less than|more than|greater than|below|above|exceed|exceeds|cap|capped|floor)\b", low) or re.search(r"\d\s*(?:to|-|\u2013)\s*\d", low)
        if nums and is_limit:
            lo, hi = min(nums), max(nums)
            values = sorted({lo - 1, lo, lo + 1, hi - 1, hi, hi + 1} if lo != hi else {lo - 1, lo, lo + 1})
            # One number is a one-sided limit: "below 1 is rejected" means 1 and above are fine.
            lower_only = lo == hi and re.search(r"\b(below|at least|minimum|min|no less than|greater than|more than|positive|or more)\b", low)
            for v in values:
                if lo != hi:
                    inside = lo <= v <= hi
                elif lower_only:
                    inside = v >= lo
                else:
                    inside = v <= lo
                cases.append(_case(r, "Boundary and edge", f"Boundary value {_fmt(v)} for {r.title[:90]}", [
                    (opener, "The screen loads"),
                    (f"Enter the value {_fmt(v)} in the field governed by this rule", "The value is accepted into the field"),
                    ("Submit", "The system validates the value"),
                ], ("The value is accepted." if inside else "The value is rejected with a range message."), data=f"Value: {_fmt(v)} (limits found: {_fmt(lo)} to {_fmt(hi)})", technique="Boundary value analysis", priority="High" if v in (lo, hi) else "Medium"))
        if re.search(r"\b(if|when|unless|and|or)\b", low) and r.kind == "business_rule":
            conds = [c.strip() for c in re.split(r"\b(?:and|or)\b", re.sub(r"^.*?\b(?:if|when)\b", "", text, flags=re.I)) if c.strip()][:3]
            if len(conds) >= 2:
                for combo in itertools.product([True, False], repeat=len(conds)):
                    label = ", ".join(f"{c[:40]} = {'Yes' if v else 'No'}" for c, v in zip(conds, combo))
                    cases.append(_case(r, "Functional", f"Decision table: {label}"[:200], [
                        (opener, "The screen loads"),
                        (f"Set up data so that: {label}", "Data is in place"),
                        ("Run the action", "The rule is evaluated"),
                    ], "The outcome matches the rule for this combination of conditions.", data=label, technique="Decision table"))
        if re.search(r"\b(status|state|approve|submit|draft|cancel|reject|pending|issued|active|expired)\b", low):
            cases.append(_case(r, "Functional", f"State transitions for {r.title[:100]}", [
                (opener, "The record is in its starting state"),
                ("Move the record through each allowed transition", "Each transition succeeds and the status updates"),
                ("Try a transition that is not allowed", "The system blocks it"),
            ], "Only allowed state transitions succeed and each change is shown on screen and in history.", technique="State transition"))
        if r.kind == "pricing_rule":
            details = r.details or {}
            factors = details.get("table") or []
            if factors and len(factors) > 1:
                header = factors[0]
                rows = factors[1:13]
                exp_cols = [i for i, h in enumerate(header) if re.match(r"(?i)\s*expected", str(h))]
                for row in (factors[1:51] if exp_cols else []):
                    inputs = ", ".join(f"{h}={v}" for i, (h, v) in enumerate(zip(header, row)) if i not in exp_cols)
                    expected = ", ".join(f"{header[i]} {row[i]}" for i in exp_cols if i < len(row))
                    cases.append(_case(r, "Pricing and rating", f"Worked example: {inputs} gives {expected}"[:200], [
                        (opener, "The quote screen loads"),
                        (f"Enter: {inputs}", "Values are accepted"),
                        ("Calculate the premium", f"The screen shows {expected}"),
                    ], f"The result equals the worked example from the rate manual: {expected}. The rate manual is the test oracle, not the code.", data=json.dumps(dict(zip(header, row))), technique="Calculation oracle (rate manual worked example)", priority="High"))
                for row in ([] if exp_cols else rows):
                    cases.append(_case(r, "Pricing and rating", f"Rate row {' / '.join(row[:3])}"[:200], [
                        (opener, "The quote screen loads"),
                        (f"Enter risk details matching: {', '.join(f'{h}={v}' for h, v in zip(header, row))}", "Values are accepted"),
                        ("Calculate the premium", "A premium is shown"),
                    ], "The premium equals the value computed from the rate table row, with documented rounding.", data=json.dumps(dict(zip(header, row))), technique="Pairwise and table driven", priority="High"))
            cases.append(_case(r, "Pricing and rating", f"Rounding and minimum premium for {r.title[:90]}", [
                (opener, "The quote screen loads"),
                ("Enter inputs that produce a premium with three or more decimal places", "Premium is calculated"),
                ("Enter inputs that produce a premium below the minimum premium", "Premium is calculated"),
            ], "Rounding follows the documented rule and the minimum premium is applied when the calculated value is lower.", technique="Boundary value analysis", priority="High"))
            cases.append(_case(r, "Pricing and rating", f"Order of operations for {r.title[:90]}", [
                (opener, "The quote screen loads"),
                ("Enter inputs with a discount, a loading and tax all applying", "Premium is calculated"),
                ("Compare each line of the premium breakdown with a manual calculation", "Each line matches"),
            ], "Discounts, loadings and taxes are applied in the documented order, and the total matches the manual calculation.", technique="Calculation oracle", priority="High"))
    # Screen level checks (security, usability, accessibility) belong to screens, not to an end-to-end journey.
    screen_reqs = [r for r in reqs if not (isinstance(getattr(r, "details", None), dict) and "journey" in r.details)]
    modules = sorted({(r.module or "General", r.feature or r.module or "General", r.key) for r in screen_reqs}, key=lambda x: x[0])
    done: set[str] = set()
    for module, feature, key in modules:
        if module in done:
            continue
        done.add(module)
        anchor = next(r for r in reqs if r.key == key)
        opener = f"Open the {feature} screen"
        cross = [
            ("Security", "Access without signing in is blocked", [("Sign out", "Session ends"), (f"Go straight to the {feature} URL", "Redirected to sign in")], "Unauthenticated access is refused and no data is shown.", "OWASP A01 Broken access control", "High"),
            ("Security", "User without permission cannot use the feature", [("Sign in as a user with a lower role", "Signed in"), (opener, "Access denied or the action is hidden")], "The server refuses the action with HTTP 403 and the UI hides it.", "OWASP A01 Broken access control", "High"),
            ("Security", "SQL injection input is handled safely", [(opener, "Screen loads"), ("Enter ' OR '1'='1 -- in each text field and submit", "Input is rejected or stored as plain text")], "No database error, no extra data shown, and input is treated as text.", "OWASP A03 Injection", "High"),
            ("Security", "Script input is encoded on display", [(opener, "Screen loads"), ("Enter <script>alert(1)</script> in each text field, save and reopen", "Text is shown as typed")], "No script runs. The value is shown encoded.", "OWASP A03 Injection (XSS)", "High"),
            ("Security", "Session expires and sensitive data is protected", [("Sign in and stay idle past the session timeout", "Session expires"), ("Check responses and page source for passwords, tokens or full card numbers", "None found")], "Session ends on timeout and sensitive data is masked or absent.", "OWASP A02 and A07", "Medium"),
            ("Usability", "Labels, help text and error messages are clear", [(opener, "Screen loads"), ("Check each field label and trigger each validation message", "Messages say what is wrong and how to fix it")], "Every field has a clear label and every error explains the fix.", "Heuristic review", "Low"),
            ("Usability", "Field order and navigation follow the task", [(opener, "Screen loads"), ("Complete the task using only the visible navigation", "The flow is logical")], "Fields follow a logical order and the user can finish without dead ends.", "Heuristic review", "Low"),
            ("Accessibility", "Keyboard only use", [(opener, "Screen loads"), ("Use Tab, Shift+Tab, Enter and Space to complete the task", "Focus is visible and order is logical")], "The task can be completed with the keyboard only and focus is always visible.", "WCAG 2.1.1 and 2.4.7", "Medium"),
            ("Accessibility", "Labels and contrast", [(opener, "Screen loads"), ("Check with a screen reader and a contrast checker", "Each control is announced with its label")], "All inputs have accessible names and text contrast is at least 4.5:1.", "WCAG 1.3.1, 1.4.3 and 4.1.2", "Medium"),
            ("Compatibility", "Supported browsers and screen sizes", [(opener + " in Chrome, Firefox, Edge and Safari", "Screen loads in each"), ("Repeat at 1920x1080, 1366x768, tablet and mobile widths", "Layout adapts")], "The feature works and lays out correctly in each supported browser and size.", "Pairwise (browser x size)", "Medium"),
            ("Performance", "Response time of the main action", [(opener, "Screen loads"), ("Run the main action five times and record the response time", "Times are recorded")], "The page loads within 3 seconds and the main API responds within 2 seconds at the 90th percentile.", "Basic response-time check", "Low"),
            ("Data integrity", "Saved values match across screens and APIs", [(opener, "Screen loads"), ("Save a record with known values", "Saved"), ("Open the record in its view screen, list, export and API response", "Values are shown")], "The values are identical everywhere, including decimals, dates and special characters.", "Cross-check", "High"),
        ]
        if project.app_type in ("api", "both"):
            cross.append(("Integration and API", "API status codes, schema and errors", [("Call the API with a valid request", "HTTP 200 or 201"), ("Call with missing fields, a bad token and an unknown id", "HTTP 400, 401 and 404")], "Status codes, response schema and error bodies match the contract.", "Contract testing", "High"))
        for test_type, title, steps, expected, technique, prio in cross:
            cases.append(_case(anchor, test_type, f"{module}: {title}", steps, expected, technique=technique, priority=prio, scenario=f"{module} {test_type.lower()} checks", auto=test_type not in ("Usability",)))
    return cases


def generate(db: Session, project: Project, ai: AILayer, keys: list[str] | None = None, progress=lambda p, m="": None) -> dict:
    q = select(Requirement).where(Requirement.project_id == project.id, Requirement.status == "approved")
    reqs = list(db.scalars(q))
    if keys:
        reqs = [r for r in reqs if r.key in keys]
    pending_derived = db.scalar(select(Requirement).where(Requirement.project_id == project.id, Requirement.derived.is_(True), Requirement.status == "draft"))
    if not reqs:
        raise ValueError("No approved requirements. Approve requirements at gate G1 first.")
    cases: list[dict] = []
    panel_report: dict = {"used": False}
    context = f"App type: {project.app_type}. Domain: {project.domain}. Client: {project.client}. Product: {project.product}. URL: {project.app_url or 'not given'}."
    if ai.is_offline("test_design"):
        ai.complete_json("test_design", "", "", offline=lambda: None)
        cases = offline_cases(project, reqs)
    elif (project.settings or {}).get("agent_panel", True):
        from .panel import run_panel

        # The rule-based design is the floor. The panel of three agents adds what it misses.
        floor_all = offline_cases(project, reqs)
        batch = 12
        totals = {"proposed": 0, "kept": 0, "dropped": 0, "agents": {}}
        for i in range(0, len(reqs), batch):
            part = reqs[i : i + batch]
            keys_part = {r.key for r in part}
            floor = [c for c in floor_all if c["requirement_key"] in keys_part]
            payload = [{"key": r.key, "kind": r.kind, "module": r.module, "feature": r.feature, "title": r.title, "description": r.description, "derived": r.derived, "details": r.details} for r in part]
            done = 10 + int(80 * i / len(reqs))
            got, rep = run_panel(
                ai, "test_design", "test cases", "requirement_key, module, feature, scenario, title, test_type (one of: " + ", ".join(CATEGORIES) + "), technique, priority (High | Medium | Low), preconditions, test_data, steps (array of {action, expected}), expected, automation_candidate (bool)",
                f"{context}\nRequirements:\n{json.dumps(payload, indent=1)}", floor, progress=lambda j, m="", d=done: progress(d, f"{part[0].key} to {part[-1].key}: {m}"),
            )
            cases.extend(got)
            for k in ("proposed", "kept", "dropped"):
                totals[k] += rep.get(k, 0)
            for aid, a in (rep.get("agents") or {}).items():
                t = totals["agents"].setdefault(aid, {"name": a["name"], "proposed": 0, "added_in_review": 0, "rejected_votes": 0})
                for k in ("proposed", "added_in_review", "rejected_votes"):
                    t[k] += a.get(k, 0)
        panel_report = {"used": True, **totals}
    else:
        batch = 8
        for i in range(0, len(reqs), batch):
            part = reqs[i : i + batch]
            progress(10 + int(80 * i / len(reqs)), f"Designing tests for {part[0].key} to {part[-1].key}")
            payload = [{"key": r.key, "kind": r.kind, "module": r.module, "feature": r.feature, "title": r.title, "description": r.description, "derived": r.derived, "details": r.details} for r in part]
            result = ai.complete_json("test_design", SYSTEM, f"{context}\nRequirements:\n{json.dumps(payload, indent=1)}", offline=lambda: None)
            if result is None:
                cases = offline_cases(project, reqs)
                break
            cases.extend(result if isinstance(result, list) else (result.get("cases", []) if isinstance(result, dict) else []))
    # Every case, from the rule engine or an AI, is cleaned to the stored shape first.
    from ..ai.sanitize import test_case as _clean_case

    cases = [x for x in (_clean_case(c, tuple(CATEGORIES)) for c in (cases if isinstance(cases, list) else [])) if x]
    # Replace earlier draft cases for these requirements. Reviewed cases stay.
    keys_set = {r.key for r in reqs}
    for old in db.scalars(select(TestCase).where(TestCase.project_id == project.id, TestCase.decision == "")):
        if old.requirement_key in keys_set:
            db.delete(old)
    db.flush()
    # A reviewed case that is still there is not created again, so pressing Generate twice adds no copies.
    def _norm(t: str) -> str:
        return re.sub(r"\W+", " ", (t or "").lower()).strip()
    kept = {(k, _norm(t)) for k, t in db.execute(select(TestCase.requirement_key, TestCase.title).where(TestCase.project_id == project.id))}
    cases = [c for c in cases if (str(c.get("requirement_key", "")), _norm(str(c.get("title", "")))) not in kept]
    existing = [int(k.split("-")[-1]) for k in db.scalars(select(TestCase.key).where(TestCase.project_id == project.id)) if k.split("-")[-1].isdigit()]
    n = max(existing or [0])
    derived_keys = {r.key for r in reqs if r.derived}
    for c in cases:
        n += 1
        test_type = c.get("test_type") if c.get("test_type") in CATEGORIES else "Functional"
        steps = c.get("steps") or []
        if steps and isinstance(steps[0], str):
            steps = [{"action": s, "expected": ""} for s in steps]
        db.add(TestCase(
            project_id=project.id, key=f"TC-{n:04d}", requirement_key=str(c.get("requirement_key", "")), module=str(c.get("module", ""))[:200],
            feature=str(c.get("feature", ""))[:200], scenario=str(c.get("scenario", ""))[:500], title=str(c.get("title", ""))[:500] or "Untitled",
            test_type=test_type, technique=str(c.get("technique", ""))[:60], priority=str(c.get("priority") or "").strip().capitalize() if str(c.get("priority") or "").strip().capitalize() in ("High", "Medium", "Low") else "Medium",
            preconditions=str(c.get("preconditions", "")), test_data=c["test_data"] if isinstance(c.get("test_data"), str) else json.dumps(c.get("test_data", "")),
            steps=steps, expected=str(c.get("expected", "")), automation_candidate=_yes(c.get("automation_candidate", True)),
            derived=str(c.get("requirement_key", "")) in derived_keys,
            **({"comments": f"Found by the {c['panel_agent']} agent"} if c.get("panel_agent") else {}),
        ))
    db.flush()
    return {"count": len(cases), "panel": panel_report, "warnings": ai.warnings + (["Some derived requirements are still waiting for G1 approval and were not used."] if pending_derived else [])}
