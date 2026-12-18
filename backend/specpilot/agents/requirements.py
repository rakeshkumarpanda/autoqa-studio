"""Requirements agent (plan section 7.4).

With documents it extracts requirements, business rules and calculations.
Without documents it derives them from code for the chosen client and
product. Every derived item is labelled DERIVED with a confidence score and
code references, and must pass gate G1 before test design uses it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai.layer import AILayer, chunk_text
from ..ingestion.code_index import SearchIndex, read_snippet
from ..ingestion.documents import sections_to_text
from ..ingestion.scoping import scope_filter, summarize_rating_file
from ..models import Document, Project, Repository, Requirement

MODAL = re.compile(r"\b(shall|must|should|will|is required to|are required to|needs? to|may not|cannot|can not|is not allowed|only if|at least|at most|no more than|not exceed)\b", re.I)
CALC = re.compile(r"(=|\bpercent\b|%|\brate\b|\bfactor\b|\bpremium\b|\bdiscount\b|\btax\b|\bround(ed|ing)?\b|\bmultipl|\bsum\b|\btotal\b|\bmin(imum)?\b|\bmax(imum)?\b)", re.I)
RULE_ID = re.compile(r"\b((?:BR|REQ|FR|NFR|RULE|US|R)[-_ ]?\d+(?:\.\d+)*)\b", re.I)

SYSTEM_DOCS = """You are a senior business analyst for software testing.
Extract every testable requirement, business rule and pricing or calculation rule from the document text.
Keep the source reference given in [source: ...] for each item.
For pricing rules, capture factors, rate tables, rounding, minimums and the order of operations in "details".
Output a JSON array of objects with keys: kind (requirement | business_rule | pricing_rule), module, feature, title, description, source_ref, details (object)."""

SYSTEM_CODE = """You are a senior business analyst reverse engineering a codebase for one client and product.
Derive the business requirements, business rules and pricing calculations the code implements.
Describe behaviour in business terms, not code terms. Cite file and line numbers in source_ref.
Give a confidence from 0 to 1. The code may contain bugs, so describe what it does, not what it should do.
For pricing, list factors, rate tables, rounding and order of operations in "details".
Output a JSON array of objects with keys: kind (requirement | business_rule | pricing_rule), module, feature, title, description, source_ref, confidence, details (object)."""


def _sentences(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n(?=\s*(?:[-*\u2022]|\d+[.)]))|\n{2,}", text)
    return [p.strip(" -*\u2022\t\n") for p in parts if p and len(p.strip()) > 15]


def _title(sentence: str) -> str:
    s = re.sub(r"\s+", " ", sentence).strip()
    return s if len(s) <= 140 else s[:137].rsplit(" ", 1)[0] + "..."


def offline_from_documents(docs: list[Document]) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for doc in docs:
        module = Path(doc.filename).stem.replace("_", " ").replace("-", " ").title()
        for sec in doc.sections:
            feature = sec["heading"]
            for sent in _sentences(sec["text"]):
                # Plain statements of a calculation ("The minimum premium is 300") are rules too.
                stated_calc = bool(CALC.search(sent)) and bool(re.search(r"\d", sent)) and bool(re.search(r"\b(is|are|costs?|equals?)\b", sent, re.I))
                if not MODAL.search(sent) and not stated_calc:
                    continue
                key = sent.lower()[:120]
                if key in seen:
                    continue
                seen.add(key)
                is_calc = bool(CALC.search(sent)) and bool(re.search(r"\d", sent))
                kind = "pricing_rule" if is_calc else ("business_rule" if re.search(r"\b(if|when|unless|only|must not|cannot|at least|at most|not exceed)\b", sent, re.I) else "requirement")
                rid = RULE_ID.search(sent)
                items.append({
                    "kind": kind, "module": module, "feature": feature, "title": _title(sent), "description": sent,
                    "source_ref": sec["ref"] + (f" ({rid.group(1)})" if rid else ""), "details": {},
                })
            for table in sec.get("tables", []):
                if len(table) < 2:
                    continue
                header = [h.lower() for h in table[0]]
                is_rate = any(re.search(r"rate|factor|premium|discount|loading|tax|price", h) for h in header)
                is_rule = any(re.search(r"rule|condition|requirement|description", h) for h in header)
                if is_rate:
                    items.append({
                        "kind": "pricing_rule", "module": module, "feature": feature,
                        "title": f"Rate table: {feature}", "description": f"Apply the rate table '{feature}' with columns {', '.join(table[0])}.",
                        "source_ref": sec["ref"], "details": {"table": table[:200]},
                    })
                elif is_rule:
                    for row in table[1:]:
                        text = " ".join(c for c in row if c)
                        if len(text) < 10:
                            continue
                        items.append({
                            "kind": "business_rule", "module": module, "feature": feature, "title": _title(text), "description": text,
                            "source_ref": sec["ref"], "details": {"row": dict(zip(table[0], row))},
                        })
    return items


VALIDATION_THROW = re.compile(r"(throw\s+new\s+\w+|raise\s+\w+|return\s+(?:false|error|Err)|errors?\.add|addError|reject)\s*\(?\s*([\"'][^\"']{4,160}[\"'])?", re.I)
COND = re.compile(r"\bif\s*\(?\s*(.{3,160}?)\)?\s*[:{]?\s*$")
CONST_RATE = re.compile(r"(?i)\b([A-Z_][A-Z0-9_]*(?:RATE|FACTOR|DISCOUNT|LOADING|TAX|MIN_PREMIUM|MAX_\w+|MIN_\w+|LIMIT)\w*)\s*[:=]\s*([\d.]+)")
CALC_METHOD = re.compile(r"(?i)^(calc|calculate|compute|rate|price|premium|apply|get)(\w*)(premium|rate|factor|discount|tax|price|total|amount|fee)")
VALID_METHOD = re.compile(r"(?i)^(validate|check|verify|ensure|assert|is[A-Z]\w*valid|can[A-Z])")


def offline_from_code(repo_root: Path, index: dict, predicate, rating_files: list[str]) -> list[dict]:
    items: list[dict] = []
    for f in index.get("files", []):
        if not predicate(f["path"]) or f["lang"] not in {"python", "java", "kotlin", "javascript", "typescript", "csharp", "go", "ruby", "php", "scala"}:
            continue
        if re.search(r"(?i)(^|/)(test|tests|spec|__tests__|mock|mocks)(/|$)|\.(spec|test)\.", f["path"]):
            continue
        try:
            lines = (repo_root / f["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        module = f["path"].split("/")[-2] if "/" in f["path"] else "Core"
        for sym in f["symbols"]:
            name = sym["name"]
            body = lines[sym["line"] - 1 : sym.get("end", sym["line"])]
            if CALC_METHOD.match(name):
                ops = [ln.strip() for ln in body if re.search(r"[*/+\-]\s*[\w(]", ln) and "=" in ln][:8]
                consts = [m.group(0) for ln in body for m in CONST_RATE.finditer(ln)][:8]
                rounding = [ln.strip() for ln in body if re.search(r"(?i)round|setScale|ceil|floor|toFixed", ln)][:3]
                items.append({
                    "kind": "pricing_rule", "module": module, "feature": sym.get("owner") or module,
                    "title": f"Calculation in {name}", "description": f"The system calculates {' '.join(re.sub(r'([a-z])([A-Z])', r'\1 \2', name).split()).lower()} using the steps listed in details.",
                    "source_ref": f"{f['path']}:{sym['line']}", "confidence": 0.55,
                    "details": {"operations": ops, "constants": consts, "rounding": rounding},
                })
            for offset, ln in enumerate(body):
                m = VALIDATION_THROW.search(ln)
                if not m:
                    continue
                cond = ""
                for back in range(offset, max(-1, offset - 4), -1):
                    cm = COND.search(body[back].strip())
                    if cm:
                        cond = cm.group(1).strip()
                        break
                msg = (m.group(2) or "").strip("\"'")
                if not cond and not msg:
                    continue
                desc = f"When {cond}, the system rejects the input" + (f" with the message '{msg}'." if msg else ".")
                items.append({
                    "kind": "business_rule", "module": module, "feature": sym.get("owner") or module,
                    "title": _title(msg or f"Validation in {name}: {cond}"), "description": desc,
                    "source_ref": f"{f['path']}:{sym['line'] + offset}", "confidence": 0.6 if msg else 0.45, "details": {"condition": cond},
                })
            if VALID_METHOD.match(name) and not any(i["source_ref"].startswith(f"{f['path']}:") and name in i["title"] for i in items):
                items.append({
                    "kind": "requirement", "module": module, "feature": sym.get("owner") or module,
                    "title": f"Validation step: {' '.join(re.sub(r'([a-z])([A-Z])', r'\1 \2', name).split())}",
                    "description": f"The system runs the {name} check before continuing.",
                    "source_ref": f"{f['path']}:{sym['line']}", "confidence": 0.4, "details": {},
                })
        for i, ln in enumerate(lines, start=1):
            for m in CONST_RATE.finditer(ln):
                items.append({
                    "kind": "pricing_rule", "module": module, "feature": "Constants",
                    "title": f"{m.group(1)} is {m.group(2)}", "description": f"The constant {m.group(1)} has the value {m.group(2)}.",
                    "source_ref": f"{f['path']}:{i}", "confidence": 0.7, "details": {"name": m.group(1), "value": m.group(2)},
                })
    for rel in rating_files:
        if not predicate(rel):
            continue
        items.append({
            "kind": "pricing_rule", "module": "Rating", "feature": Path(rel).stem,
            "title": f"Rate table {Path(rel).name}", "description": f"Rates are read from {rel}. This table is the test oracle.",
            "source_ref": rel, "confidence": 0.8, "details": {"preview": summarize_rating_file(repo_root, rel)[:3000]},
        })
    # De-duplicate by title and file.
    out, seen = [], set()
    for it in items:
        k = (it["title"].lower(), it["source_ref"].split(":")[0])
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out


def _next_keys(db: Session, project_id: int) -> dict[str, int]:
    counts = {"requirement": 0, "business_rule": 0, "pricing_rule": 0}
    prefix = {"requirement": "REQ", "business_rule": "BR", "pricing_rule": "PR"}
    for kind in counts:
        keys = db.scalars(select(Requirement.key).where(Requirement.project_id == project_id, Requirement.kind == kind))
        nums = [int(k.split("-")[-1]) for k in keys if k.split("-")[-1].isdigit() and k.startswith(prefix[kind])]
        counts[kind] = max(nums or [0])
    return counts


def save_items(db: Session, project: Project, items: list[dict], derived: bool, origin: str = "") -> list[Requirement]:
    version = (db.scalar(select(func.max(Requirement.version)).where(Requirement.project_id == project.id)) or 0) + 1
    # Replace earlier drafts of the same origin. Approved and rejected items stay.
    for old in db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.status == "draft", Requirement.derived.is_(derived))):
        from_explore = (old.source_ref or "").startswith(EXPLORE_REF)
        if from_explore == (origin == "exploration"):
            db.delete(old)
    db.flush()
    counters = _next_keys(db, project.id)
    prefix = {"requirement": "REQ", "business_rule": "BR", "pricing_rule": "PR"}
    saved = []
    for it in items:
        kind = it.get("kind") if it.get("kind") in prefix else "requirement"
        if kind == "pricing_rule" and project.domain not in ("insurance", "finance", "pricing") and not derived and not it.get("details"):
            kind = "business_rule"
        counters[kind] += 1
        req = Requirement(
            project_id=project.id, key=f"{prefix[kind]}-{counters[kind]:03d}", kind=kind,
            module=str(it.get("module", ""))[:200], feature=str(it.get("feature", ""))[:200],
            title=str(it.get("title", ""))[:500] or "Untitled", description=str(it.get("description", "")),
            source_ref=str(it.get("source_ref", ""))[:500], derived=derived,
            confidence=float(it.get("confidence", 1.0 if not derived else 0.5)),
            status="draft", version=version, details=it.get("details") or {},
        )
        db.add(req)
        saved.append(req)
    db.flush()
    return saved


EXPLORE_REF = "exploration: "

SYSTEM_EXPLORE = """You are a senior QA analyst. There are no requirement documents.
You get a summary of every screen that an automated browser explored in the application: fields with their HTML rules, buttons, links and API calls.
Infer the testable behaviour a user and a tester would expect: page purpose, mandatory fields, formats and ranges, choices, navigation, form submission, error handling and API behaviour.
Describe behaviour in business terms. Only state what the observed screens support. These are DERIVED, so give a confidence from 0 to 1.
Use the page URL given for each screen as source_ref, prefixed with "exploration: ".
Output a JSON array of objects with keys: kind (requirement | business_rule), module, feature, title, description, source_ref, confidence."""


def _page_title(page) -> str:
    return (page.name or "").replace("Page", " page").strip() or page.url


def offline_from_exploration(pages: list) -> list[dict]:
    """Rule-based requirements from explored screens: what each field, button and API call implies."""
    items: list[dict] = []
    seen_api: set[str] = set()
    for pg in pages:
        module = _page_title(pg)
        ref = f"{EXPLORE_REF}{pg.url}"
        els = pg.elements or []
        fields = [e for e in els if e.get("kind") in ("input", "textarea", "select") and e.get("data_type") not in ("submit", "button", "hidden")]
        actions = [e for e in els if e.get("kind") == "button" and (e.get("label") or "").strip()]
        links = [e for e in els if e.get("kind") == "link" and (e.get("label") or "").strip()]

        def add(kind, feature, title, desc, conf):
            items.append({"kind": kind, "module": module, "feature": feature, "title": title, "description": desc, "source_ref": ref, "confidence": conf})

        add("requirement", "Page load", f"{module} opens and shows its controls",
            f"The screen at {pg.url} loads without errors and shows {len(fields)} input field(s) and {len(actions)} action button(s).", 0.8)
        for f in fields:
            label = (f.get("label") or f.get("name") or "field").strip()[:80]
            if f.get("sensitive"):
                add("business_rule", label, f"{label} hides what the user types", f"The {label} field masks its value on screen.", 0.7)
                continue
            if f.get("required"):
                add("business_rule", label, f"{label} is mandatory", f"The form cannot be submitted while {label} is empty. A clear message is shown.", 0.8)
            dt = f.get("data_type", "")
            if dt in ("email", "url", "tel", "number", "date"):
                add("business_rule", label, f"{label} accepts only a valid {dt}", f"An invalid {dt} in {label} is rejected with a message.", 0.7)
            if f.get("min") or f.get("max"):
                add("business_rule", label, f"{label} must be between {f.get('min') or 'no minimum'} and {f.get('max') or 'no maximum'}",
                    f"Values below the minimum or above the maximum are rejected. The boundary values themselves are accepted.", 0.75)
            if f.get("maxlength"):
                add("business_rule", label, f"{label} allows at most {f['maxlength']} characters", f"Typing more than {f['maxlength']} characters in {label} is not possible or is rejected.", 0.75)
            if f.get("pattern"):
                add("business_rule", label, f"{label} must match the expected format", f"Input that does not match the pattern {f['pattern']} is rejected.", 0.7)
            opts = [o for o in (f.get("options") or []) if str(o).strip()]
            if f.get("kind") == "select" and opts:
                shown = ", ".join(str(o) for o in opts[:12])
                add("business_rule", label, f"{label} offers the listed choices", f"The {label} list offers: {shown}. Each choice can be selected.", 0.7)
        if fields and actions:
            main = next((a for a in actions if not a.get("irreversible")), actions[0])
            add("requirement", "Form submission", f"{module} form submits with valid data",
                f"Filling every field with valid data and clicking {main.get('label')} completes the action and shows a result or confirmation.", 0.7)
            add("requirement", "Error handling", f"{module} form shows errors for invalid data",
                "Submitting with missing or invalid values does not complete the action and shows which field to fix.", 0.65)
        for a in actions:
            if a.get("irreversible"):
                add("business_rule", "Safety", f"{a.get('label')} asks before an irreversible action",
                    f"Clicking {a.get('label')} asks the user to confirm, because the action cannot be undone.", 0.5)
        if links:
            add("requirement", "Navigation", f"Links on {module} open the right screens",
                "Each link opens its target screen: " + ", ".join(l.get("label", "")[:40] for l in links[:10]) + ".", 0.6)
        for call in pg.network or []:
            path = re.sub(r"^https?://[^/]+", "", call.get("url", "")) or "/"
            key = f"{call.get('method', 'GET')} {path}"
            if key in seen_api:
                continue
            seen_api.add(key)
            fields_in = ", ".join(list((call.get("request_fields") or {}).keys())[:10])
            add("requirement", "API", f"API {key} responds successfully",
                f"The {key} call made by {module} returns a success status" + (f" and accepts the fields {fields_in}." if fields_in else "."), 0.6)
    return items


def run_from_exploration(db: Session, project: Project, ai: AILayer, progress=lambda p, m="": None) -> dict:
    from ..models import PageObject

    pages = list(db.scalars(select(PageObject).where(PageObject.project_id == project.id).order_by(PageObject.id)))
    if not pages:
        raise ValueError("Explore the application first. Open the Exploration tab and click Start exploration.")
    progress(20, f"Reading {len(pages)} explored screen(s)")
    items: list[dict] | None = None
    if not ai.is_offline("test_design"):
        summary = []
        for pg in pages:
            els = [{k: e.get(k) for k in ("label", "kind", "data_type", "required", "min", "max", "maxlength", "pattern", "options", "irreversible") if e.get(k)}
                   for e in (pg.elements or []) if not e.get("sensitive")]
            calls = [{"method": c.get("method"), "url": c.get("url"), "fields": list((c.get("request_fields") or {}).keys())} for c in (pg.network or [])]
            summary.append(json.dumps({"page": _page_title(pg), "url": pg.url, "elements": els, "api_calls": calls})[:12000])
        found: list[dict] = []
        for chunk in chunk_text("\n".join(summary), ai.context_limit_chars("test_design", 120_000)):
            result = ai.complete_json("test_design", SYSTEM_EXPLORE, f"Domain: {project.domain}. App: {project.app_url}\n\n{chunk}", offline=lambda: None)
            if result is None:
                found = []
                break
            found.extend(result if isinstance(result, list) else result.get("items", []))
        items = found or None
    if items is None:
        items = offline_from_exploration(pages)
    for it in items:
        ref = str(it.get("source_ref", ""))
        if not ref.startswith(EXPLORE_REF):
            it["source_ref"] = EXPLORE_REF + (ref or project.app_url)
    progress(80, "Saving requirements")
    saved = save_items(db, project, items, derived=True, origin="exploration")
    return {"count": len(saved), "warnings": ai.warnings}


def run_from_documents(db: Session, project: Project, ai: AILayer, progress=lambda p, m="": None) -> dict:
    docs = list(db.scalars(select(Document).where(Document.project_id == project.id, Document.role.in_(["requirements", "rate_table"]))))
    if not docs:
        raise ValueError("Upload at least one requirement document first")
    text = "\n\n".join(f"# Document: {d.filename}\n{sections_to_text(d.sections)}" for d in docs)
    chunks = chunk_text(text, ai.context_limit_chars("document_extraction", 120_000))
    items: list[dict] = []
    for i, chunk in enumerate(chunks):
        progress(10 + int(70 * i / max(1, len(chunks))), f"Reading part {i + 1} of {len(chunks)}")
        task = "pricing_extraction" if project.domain == "insurance" and CALC.search(chunk) else "document_extraction"
        scope = f"Client: {project.client or 'any'}. Product: {project.product or 'any'}. Domain: {project.domain}."
        result = ai.complete_json(task, SYSTEM_DOCS, f"{scope}\n\n{chunk}", offline=lambda: None)
        if result is None:
            items = offline_from_documents(docs)
            break
        items.extend(result if isinstance(result, list) else result.get("items", []))
    saved = save_items(db, project, items, derived=False)
    return {"count": len(saved), "warnings": ai.warnings}


def run_from_code(db: Session, project: Project, ai: AILayer, progress=lambda p, m="": None) -> dict:
    repo = db.scalar(select(Repository).where(Repository.project_id == project.id, Repository.role == "dev", Repository.status == "indexed"))
    if not repo:
        raise ValueError("Connect and index the dev repo first")
    root = Path(repo.local_path)
    index = repo.index or {}
    predicate = scope_filter(index.get("scope", {}), project.client, project.product)
    rating = index.get("scope", {}).get("rating_files", [])
    if ai.is_offline("requirements_from_code"):
        items = offline_from_code(root, index, predicate, rating)
        ai.complete_json("requirements_from_code", "", "", offline=lambda: None)
    else:
        search = SearchIndex(root)
        queries = ["validate rule check reject error", "calculate premium rate factor discount tax round", "status workflow approve submit", "permission role access", "limit minimum maximum required"]
        snippets: list[str] = []
        seen: set[tuple] = set()
        for q in queries:
            for hit in search.search(q, limit=12, path_filter=predicate):
                k = (hit["path"], hit["start"])
                if k in seen:
                    continue
                seen.add(k)
                snippets.append(f"### {hit['path']} lines {hit['start']}-{hit['end']}\n{read_snippet(root, hit['path'], hit['start'], hit['end'])}")
        for rel in rating:
            if predicate(rel):
                snippets.append(f"### Rate table {rel}\n{summarize_rating_file(root, rel)}")
        chunks = chunk_text("\n\n".join(snippets), ai.context_limit_chars("requirements_from_code", 150_000))
        items = []
        for i, chunk in enumerate(chunks):
            progress(10 + int(70 * i / max(1, len(chunks))), f"Deriving from code part {i + 1} of {len(chunks)}")
            scope = f"Client: {project.client or 'all'}. Product: {project.product or 'all'}. Domain: {project.domain}."
            result = ai.complete_json("requirements_from_code", SYSTEM_CODE, f"{scope}\n\n{chunk}", offline=lambda: [])
            items.extend(result if isinstance(result, list) else result.get("items", []))
    saved = save_items(db, project, items, derived=True)
    return {"count": len(saved), "warnings": ai.warnings}
