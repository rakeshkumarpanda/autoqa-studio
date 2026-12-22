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

from ..ai.layer import AILayer, to_confidence, chunk_text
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


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


def _same(a: dict, b: dict) -> bool:
    return all(_plain(a.get(k, "")) == _plain(b.get(k, "")) for k in ("title", "description"))


def _match(item: dict, rows: list[Requirement], used: set[int]) -> Requirement | None:
    """The requirement this item was before: the same title, or the same place in the source with much the same words."""
    title, ref = _plain(item["title"]), item["source_ref"]
    free = [r for r in rows if r.id not in used]
    same = [r for r in free if title in (_plain(r.title), _plain((r.generated or {}).get("title", "")))]
    if same:
        return min(same, key=lambda r: (r.source_ref != ref, r.status == "draft", r.id))
    words = set(title.split()) | set(_plain(item["description"]).split())
    best, score = None, 0.6
    for r in free:
        if r.status == "rejected" or r.kind != item["kind"] or not ref or r.source_ref != ref:
            continue
        old = r.generated or {"title": r.title, "description": r.description}
        have = set(_plain(old.get("title", "")).split()) | set(_plain(old.get("description", "")).split())
        s = len(words & have) / max(1, len(words | have))
        if s >= score:
            best, score = r, s
    return best


def save_items(db: Session, project: Project, items: list[dict], derived: bool, origin: str = "") -> list[Requirement]:
    """Save generated requirements next to the ones already there.

    An item that is already known updates its own record, so its key and its test cases stay valid.
    Approved, rejected and hand-edited requirements are never overwritten. When the source now says
    something else, the new wording waits in ``proposed`` for a person to accept.
    """
    version = (db.scalar(select(func.max(Requirement.version)).where(Requirement.project_id == project.id)) or 0) + 1
    rows = [r for r in db.scalars(select(Requirement).where(Requirement.project_id == project.id, Requirement.derived.is_(derived)).order_by(Requirement.id))
            if (r.source_ref or "").startswith(EXPLORE_REF) == (origin == "exploration")]
    counters = _next_keys(db, project.id)
    prefix = {"requirement": "REQ", "business_rule": "BR", "pricing_rule": "PR"}
    saved: list[Requirement] = []
    used: set[int] = set()
    from ..ai.sanitize import requirement as _clean_req

    items = [x for x in (_clean_req(it) for it in (items or [])) if x]
    for it in items:
        kind = it.get("kind") if it.get("kind") in prefix else "requirement"
        if kind == "pricing_rule" and project.domain not in ("insurance", "finance", "pricing") and not derived and not it.get("details"):
            kind = "business_rule"
        new = {
            "kind": kind, "module": str(it.get("module", ""))[:200], "feature": str(it.get("feature", ""))[:200],
            "title": str(it.get("title", ""))[:500] or "Untitled", "description": str(it.get("description", "")),
            "source_ref": str(it.get("source_ref", ""))[:500], "details": it.get("details") or {},
            "confidence": to_confidence(it.get("confidence"), 1.0 if not derived else 0.5),
        }
        text = {"title": new["title"], "description": new["description"]}
        old = _match(new, rows, used)
        if old is None:
            counters[kind] += 1
            old = Requirement(project_id=project.id, key=f"{prefix[kind]}-{counters[kind]:03d}", derived=derived, status="draft", version=version, generated=text, proposed={}, **new)
            db.add(old)
            db.flush()
        else:
            now_text = {"title": old.title, "description": old.description}
            edited = bool(old.generated) and not _same(now_text, old.generated)
            if old.status == "draft" and not edited:
                for k, v in new.items():
                    if k != "kind":  # the key starts with the kind, so both stay as they are
                        setattr(old, k, v)
                old.version, old.generated, old.proposed = version, text, {}
            elif old.status != "rejected":
                unchanged = _same(text, now_text) or (old.generated and _same(text, old.generated))
                old.proposed = {} if unchanged else {**text, "details": new["details"], "source_ref": new["source_ref"]}
                if unchanged and new["details"] and not old.details:
                    old.details = new["details"]
        used.add(old.id)
        saved.append(old)
    for r in rows:
        # A draft nobody touched and the source no longer supports is out of date.
        if r.id not in used and r.status == "draft" and (not r.generated or _same({"title": r.title, "description": r.description}, r.generated)):
            db.delete(r)
    db.flush()
    return saved


def change_notes(saved: list[Requirement]) -> list[str]:
    n = sum(1 for r in saved if r.proposed)
    return [f"{n} requirement(s) you approved or edited now read differently in the source. Your wording was kept. Open the Requirements tab to compare."] if n else []


from ..field_rules import KIND_NAMES, invalid_values, kind_of  # noqa: E402

EXPLORE_REF = "exploration: "

SYSTEM_EXPLORE = """You are a senior QA analyst. There are no requirement documents.
You get a summary of every screen that an automated browser explored in the application: fields with their HTML rules, buttons, links and API calls.
Act as a senior QA lead with 15 years of experience. List every testable requirement and business rule you can justify from the screens:
page purpose and content, mandatory and optional fields, formats, ranges and lengths, choices, search, sorting, filtering, pagination,
cart and checkout calculations, navigation, access control, form submission, error handling, empty states, data persistence and API behaviour.
Aim for at least 10 items per screen when the screen supports them.
Describe behaviour in business terms. Only state what the observed screens support. These are DERIVED, so give a confidence from 0 to 1.
Use the page URL given for each screen as source_ref, prefixed with "exploration: ".
Output a JSON array of objects with keys: kind (requirement | business_rule), module, feature, title, description, source_ref, confidence."""


def _page_title(page) -> str:
    name = (page.name or "").strip()
    # "Products | PracticeCart" -> "Products": the site name adds nothing to a requirement.
    name = re.split(r"\s+[|\u2013\u2014-]\s+", name)[0].strip() if re.search(r"\s[|\u2013\u2014-]\s", name) else name
    return name.replace("Page", " page").strip() or page.url


def _clean_label(text: str) -> tuple[str, bool]:
    """Collapse whitespace and read a trailing asterisk as 'required'."""
    t = re.sub(r"\s+", " ", text or "").strip()
    star = t.endswith("*")
    return t.rstrip("* ").strip(), star


CART_WORDS = re.compile(r"(?i)\b(cart|basket|bag)\b")
CHECKOUT_WORDS = re.compile(r"(?i)\b(checkout|place order|payment|shipping|delivery address)\b")
AUTH_WORDS = re.compile(r"(?i)\b(log ?in|sign ?in)\b")
REGISTER_WORDS = re.compile(r"(?i)\b(register|sign ?up|create account)\b")
SORT_WORDS = re.compile(r"(?i)\b(sort|order by)\b")
FILTER_WORDS = re.compile(r"(?i)\b(filter|category|categories|brand)\b")
QTY_WORDS = re.compile(r"(?i)\b(qty|quantity)\b")
PAGINATION_WORDS = re.compile(r"(?i)^(next|previous|prev|\d{1,3})$")


def offline_from_exploration(pages: list, login_flow: dict | None = None) -> list[dict]:
    """Requirements a senior QA engineer would list for each explored screen.

    Every item is DERIVED from what the browser saw: fields and their HTML rules,
    buttons, links, lists, tables, images, search, prices and API calls.
    """
    items: list[dict] = []
    seen_titles: set[str] = set()
    seen_api: set[str] = set()
    seen_links: set[str] = set()
    seen_actions: set[str] = set()
    seen_components: set[str] = set()

    def add(module, kind, feature, title, desc, conf, ref, details=None):
        t = title.strip()
        if t.lower() in seen_titles:
            return
        seen_titles.add(t.lower())
        item = {"kind": kind, "module": module, "feature": feature, "title": t[:300], "description": desc, "source_ref": ref, "confidence": conf}
        if details:
            item["details"] = details
        items.append(item)

    for pg in pages:
        module = _page_title(pg)
        ref = f"{EXPLORE_REF}{pg.url}"
        checks = pg.checks or {}
        meta = checks.get("meta") or {}
        text = checks.get("page_text") or ""
        els = pg.elements or []
        fields = [e for e in els if e.get("kind") in ("input", "textarea", "select") and e.get("data_type") not in ("submit", "button", "hidden")]
        actions = [e for e in els if e.get("kind") == "button" and (e.get("label") or "").strip()]
        links = [e for e in els if e.get("kind") == "link" and (e.get("label") or "").strip()]
        a = lambda kind, feature, title, desc, conf=0.7: add(module, kind, feature, title, desc, conf, ref)  # noqa: E731
        for e in fields + actions + links:
            e["label"], star = _clean_label(e.get("label") or e.get("name") or "")
            if star and e in fields:
                e["required"] = True
        button_text = " ".join(b.get("label", "") for b in actions)
        data_fields = [f for f in fields if f.get("data_type") != "search" and not re.search(r"(?i)search|sort|filter|category|status", f.get("label", ""))]
        is_form = any(f.get("required") for f in fields) or (bool(meta.get("forms")) and len(data_fields) >= 2)

        # Page level
        a("requirement", "Page load", f"{module} opens and shows its controls",
          f"The screen at {pg.url} loads without errors and shows its input fields, buttons and links.", 0.85)
        if checks.get("title"):
            a("requirement", "Page load", f"{module} shows the browser title \"{checks['title'][:60]}\"", "The browser tab title matches the screen so users can tell tabs apart.", 0.6)
        for h in (meta.get("headings") or [])[:6]:
            a("requirement", "Content", f"{module} shows the heading \"{h[:60]}\"", f"The heading \"{h}\" is visible and spelled correctly.", 0.6)
        if login_flow and (login_flow.get("user") and not AUTH_WORDS.search(module)):
            a("business_rule", "Access control", f"{module} needs a signed-in user",
              "Opening this screen without signing in sends the user to the sign-in page. After signing in the user returns to this screen.", 0.6)
        if meta.get("images"):
            a("requirement", "Content", f"All images on {module} load",
              "No image is broken. Each image keeps its proportions on desktop and mobile widths.", 0.65)
            a("business_rule", "Accessibility", f"Images on {module} have alternative text",
              "Each meaningful image has alt text for screen readers." + (" Some images had none during exploration." if meta.get("images_no_alt") else ""), 0.6)

        # Lists, catalog, prices
        for rep in (meta.get("repeated") or [])[:2]:
            a("requirement", "Listing", f"{module} lists its {rep['cls'].replace('-', ' ')} items with complete details",
              "Each item in the list shows its name, image and key details such as price or status. No item is cut off or duplicated.", 0.65)
        if meta.get("prices"):
            a("business_rule", "Pricing", f"Prices on {module} use one currency format",
              "All prices show the same currency symbol, thousand separators and two decimals where used.", 0.6)
        search_label = next((f.get("label", "") for f in fields if f.get("data_type") == "search" or re.search(r"(?i)search", f.get("label", ""))), "search")
        if meta.get("has_search") and f"search:{search_label}" not in seen_components:
            seen_components.add(f"search:{search_label}")
            a("requirement", "Search", f"Search on {module} returns matching results",
              "Searching for a known item shows only matching items. Search is not case sensitive and ignores leading and trailing spaces.", 0.7)
            a("business_rule", "Search", f"Search on {module} handles no results and empty input",
              "A term with no match shows a clear no-results message. An empty search shows all items or a hint, never an error.", 0.65)
        if SORT_WORDS.search(text) or any(SORT_WORDS.search(f.get("label", "")) for f in fields):
            a("requirement", "Sorting", f"Sorting on {module} orders the list correctly",
              "Each sort option (for example price low to high, high to low, name A to Z) reorders the items correctly and keeps the choice after a refresh.", 0.6)
        if FILTER_WORDS.search(text):
            a("requirement", "Filtering", f"Filters on {module} narrow the list",
              "Choosing a filter shows only matching items. Clearing it brings all items back. Combined filters apply together.", 0.55)
        if any(PAGINATION_WORDS.match((l.get("label") or "").strip()) for l in links + actions):
            a("requirement", "Pagination", f"Pagination on {module} moves between pages",
              "Next and previous move one page. The first page has no previous and the last page has no next. Items are not repeated across pages.", 0.6)
        for headers in (meta.get("tables") or [])[:2]:
            if headers:
                a("requirement", "Table", f"Table on {module} shows the columns {', '.join(headers[:6])}",
                  "Column headers are shown in this order and every row has a value for each column.", 0.6)

        # Shopping flows
        if re.search(r"(?i)add to (cart|basket|bag)", button_text):
            a("requirement", "Cart", f"Add to cart from {module} updates the cart",
              "Adding an item increases the cart count by one and the cart shows the item with its price and quantity 1.", 0.7)
            a("business_rule", "Cart", "Adding the same item twice increases its quantity",
              "Adding an item already in the cart raises its quantity instead of adding a second line.", 0.55)
        if CART_WORDS.search(module) or (CART_WORDS.search(text) and meta.get("tables")):
            a("business_rule", "Cart", "Cart total equals the sum of line totals",
              "Each line total equals unit price times quantity. The cart total equals the sum of line totals plus any shown tax or shipping.", 0.65)
            a("requirement", "Cart", "An empty cart shows an empty state",
              "With no items the cart shows an empty message and a way back to shopping, and checkout is not possible.", 0.55)
        if re.search(r"(?i)\bremove\b", button_text) and CART_WORDS.search(text):
            a("requirement", "Cart", "Removing an item updates the cart",
              "Removing an item takes it out of the cart, lowers the count and recalculates the total.", 0.65)
        if QTY_WORDS.search(text):
            a("business_rule", "Cart", "Quantity accepts only positive whole numbers",
              "Quantity below 1, decimals and text are rejected. Changing the quantity updates the line total at once.", 0.6)
        if CHECKOUT_WORDS.search(text):
            a("requirement", "Checkout", "Checkout needs the mandatory details before placing an order",
              "Checkout does not continue until the required address and contact details are valid. The order summary matches the cart.", 0.55)
        if REGISTER_WORDS.search(text) and fields:
            a("business_rule", "Registration", f"Registration on {module} rejects an existing email",
              "Registering with an email that already has an account shows a clear message and does not create a second account.", 0.55)

        # Fields
        for f in fields:
            label = (f.get("label") or f.get("name") or "field").strip()[:80]
            if f.get("sensitive"):
                a("business_rule", label, f"{label} hides what the user types", f"The {label} field masks its value and the value is never shown in the address bar or page source.", 0.7)
                continue
            dt = f.get("data_type", "")
            if f.get("required"):
                a("business_rule", label, f"{label} is mandatory", f"The form cannot be submitted while {label} is empty. A clear message points to the field.", 0.85)
            elif is_form and f.get("kind") != "select" and dt not in ("search", "checkbox", "radio"):
                a("business_rule", label, f"{label} is optional", f"The form can be submitted with {label} left empty.", 0.5)
            if dt in ("email", "url", "tel", "number", "date"):
                a("business_rule", label, f"{label} accepts only a valid {dt}", f"An invalid {dt} in {label} is rejected with a message. A valid {dt} is accepted.", 0.75)
            fkind = kind_of(f)
            if fkind:
                vals = invalid_values(fkind, f)
                add(module, "business_rule", label, f"{label} rejects invalid {KIND_NAMES[fkind]} values",
                    f"The {label} field rejects each standard invalid {KIND_NAMES[fkind]} input with a clear message: "
                    + "; ".join(x["name"] for x in vals) + ".", 0.75, ref,
                    {"field_rules": fkind, "field": {k: f.get(k) for k in ("label", "name", "data_type", "kind", "required", "maxlength", "minlength", "min", "max", "step", "placeholder") if f.get(k) not in (None, "")}})
            if f.get("min") or f.get("max"):
                a("business_rule", label, f"{label} must be between {f.get('min') or 'no minimum'} and {f.get('max') or 'no maximum'}",
                  "Values just below the minimum and just above the maximum are rejected. The boundary values themselves are accepted.", 0.8)
            if f.get("maxlength"):
                a("business_rule", label, f"{label} allows at most {f['maxlength']} characters", f"More than {f['maxlength']} characters cannot be entered or are rejected.", 0.75)
            if f.get("minlength"):
                a("business_rule", label, f"{label} needs at least {f['minlength']} characters", f"Fewer than {f['minlength']} characters are rejected with a message.", 0.75)
            if f.get("pattern"):
                a("business_rule", label, f"{label} must match the expected format", f"Input that does not match the pattern {f['pattern']} is rejected.", 0.7)
            if f.get("kind") in ("input", "textarea") and dt in ("text", "search", "textarea", ""):
                a("business_rule", label, f"{label} handles spaces and special characters safely",
                  "Leading and trailing spaces are trimmed. Quotes, angle brackets and emoji are stored and shown exactly as typed, never run as code.", 0.55)
            opts = [o for o in (f.get("options") or []) if str(o).strip()]
            if f.get("kind") == "select" and opts:
                a("business_rule", label, f"{label} offers the listed choices", f"The {label} list offers: {', '.join(str(o) for o in opts[:15])}. Each choice can be selected.", 0.75)
            if dt in ("checkbox", "radio"):
                a("business_rule", label, f"{label} can be switched on and off", f"Selecting {label} changes the related behaviour and the choice is kept on submit.", 0.5)

        # Actions and navigation
        if is_form and actions:
            main = next((b for b in actions if not b.get("irreversible")), actions[0])
            a("requirement", "Form submission", f"{module} form submits with valid data",
              f"Filling every field with valid data and clicking {main.get('label')} completes the action and shows a result or confirmation.", 0.75)
            a("requirement", "Error handling", f"{module} form shows errors for invalid data",
              "Submitting with missing or invalid values does not complete the action, keeps the entered values and shows which field to fix.", 0.7)
            a("business_rule", "Error handling", f"{module} form blocks double submission",
              f"Clicking {main.get('label')} twice quickly does not create two records or two orders.", 0.5)
        for b in actions[:20]:
            lbl = b.get("label", "").strip()[:60]
            if lbl.lower() in seen_actions or re.match(r"^\w\s", lbl) or any(lbl.lower() == f.get("label", "").lower() for f in fields) or lbl.lower() in ("search", "go", "ok"):
                continue
            seen_actions.add(lbl.lower())
            if b.get("irreversible"):
                a("business_rule", "Safety", f"{lbl} asks before an irreversible action", f"Clicking {lbl} asks the user to confirm, because the action cannot be undone.", 0.55)
            elif not (is_form and b is actions[0]):
                a("requirement", "Actions", f"{lbl} does its job", f"Clicking {lbl} performs its action and gives visible feedback such as a new screen, a message or an updated count.", 0.55)
        for l in links[:20]:
            lbl = l.get("label", "").strip()[:60]
            key = re.sub(r"\s*\(\d+\)$", "", lbl).lower()
            if lbl and not PAGINATION_WORDS.match(lbl) and key not in seen_links:
                seen_links.add(key)
                a("requirement", "Navigation", f"Link \"{lbl}\" opens the right screen", f"Clicking {lbl} opens its target screen without errors. The browser back button returns here.", 0.55)

        # API
        for call in pg.network or []:
            path = re.sub(r"^https?://[^/]+", "", call.get("url", "")) or "/"
            path = re.sub(r"/\d+(?=/|$)", "/{id}", path)
            key = f"{call.get('method', 'GET')} {path}"
            if key in seen_api:
                continue
            seen_api.add(key)
            fields_in = ", ".join(list((call.get("request_fields") or {}).keys())[:10])
            add(module, "requirement", "API", f"API {key} responds successfully",
                f"The {key} call made by {module} returns a success status" + (f" and accepts the fields {fields_in}." if fields_in else "."), 0.6, ref)
            if call.get("method", "GET") in ("POST", "PUT", "PATCH"):
                add(module, "business_rule", "API", f"API {key} rejects invalid input",
                    "A request with missing or wrongly typed fields returns a 4xx status with an error message and changes no data.", 0.55, ref)
            add(module, "business_rule", "API", f"API {key} needs authentication",
                "The call without a valid session or token returns 401 or 403 and no data.", 0.5, ref)

    # Whole application
    if pages:
        home = _page_title(pages[0])
        ref = f"{EXPLORE_REF}{pages[0].url}"
        if login_flow and login_flow.get("user"):
            add("Sign in", "requirement", "Authentication", "Sign in works with valid credentials",
                "A valid username and password open the application. The user stays signed in while moving between screens.", 0.85, ref)
            add("Sign in", "business_rule", "Authentication", "Sign in rejects wrong credentials",
                "A wrong password or unknown user shows a message that does not say which of the two was wrong. The user stays on the sign-in screen.", 0.8, ref)
            add("Sign in", "business_rule", "Authentication", "Sign in fields are mandatory",
                "Submitting with an empty username or password shows a message and does not sign in.", 0.8, ref)
            add("Sign in", "requirement", "Authentication", "Sign out ends the session",
                "After signing out, the browser back button and saved links do not show signed-in screens.", 0.7, ref)
        if len(pages) > 1:
            add(home, "requirement", "Navigation", "Main navigation reaches every explored screen",
                "From the first screen a user can reach each of these screens through menus or links: " + ", ".join(_page_title(p) for p in pages[:15]) + ".", 0.65, ref)
        add(home, "requirement", "Navigation", "Refreshing any screen keeps the user on that screen",
            "Pressing refresh or opening the screen address directly shows the same screen, not an error page.", 0.55, ref)
        add(home, "requirement", "Navigation", "An unknown address shows a friendly not-found page",
            "Opening an address that does not exist shows a not-found message with a way back.", 0.5, ref)
    return items


def journey_requirements(journeys: list[dict]) -> list[dict]:
    """One end-to-end requirement for each journey recorded with Full journey on."""
    out = []
    for i, j in enumerate(journeys):
        if not j.get("completed"):
            continue
        actions = [s.get("label") for s in j.get("steps", []) if s.get("action") in ("click", "select", "check") and s.get("label")]
        out.append({
            "kind": "requirement", "module": "End-to-end", "feature": "End-to-end journey", "title": j.get("name", f"Full journey {i + 1}"),
            "description": ("A signed-in user can complete the whole flow through " + " > ".join(j.get("screens") or []) +
                            f" and reach '{j.get('final_heading') or j.get('final_path')}'. Key actions: " + "; ".join(actions[:12]) + "."),
            "source_ref": f"{EXPLORE_REF}journey {i + 1}", "confidence": 0.9, "details": {"journey": i},
        })
    return out


def run_from_exploration(db: Session, project: Project, ai: AILayer, progress=lambda p, m="": None) -> dict:
    from ..models import PageObject

    pages = list(db.scalars(select(PageObject).where(PageObject.project_id == project.id).order_by(PageObject.id)))
    if not pages:
        raise ValueError("Explore the application first. Open the Exploration tab and click Start exploration.")
    progress(20, f"Reading {len(pages)} explored screen(s)")
    base = offline_from_exploration(pages, (project.settings or {}).get("login_flow"))
    base += journey_requirements((project.settings or {}).get("journeys") or [])
    report: dict = {"used": False}
    if not ai.is_offline("test_design"):
        summary = []
        for pg in pages:
            els = [{k: e.get(k) for k in ("label", "kind", "data_type", "required", "min", "max", "minlength", "maxlength", "pattern", "options", "irreversible") if e.get(k)}
                   for e in (pg.elements or []) if not e.get("sensitive")]
            calls = [{"method": c.get("method"), "url": c.get("url"), "fields": list((c.get("request_fields") or {}).keys())} for c in (pg.network or [])]
            meta = (pg.checks or {}).get("meta") or {}
            summary.append(json.dumps({"page": _page_title(pg), "url": pg.url, "title": (pg.checks or {}).get("title", ""), "page_text": ((pg.checks or {}).get("page_text") or "")[:800],
                                       "layout": meta, "elements": els, "api_calls": calls})[:14000])
        context = f"Domain: {project.domain}. App: {project.app_url}. Screens explored by a browser:\n" + "\n".join(summary)[: ai.context_limit_chars("test_design", 120_000)]
        if (project.settings or {}).get("agent_panel", True):
            from .panel import run_panel

            items, report = run_panel(ai, "test_design", "testable requirements and business rules", "kind (requirement | business_rule), module, feature, title, description, source_ref, confidence",
                                      context, base, progress=lambda i, m="": progress(25 + i * 9, m))
        else:
            found = ai.complete_json("test_design", SYSTEM_EXPLORE, context, offline=lambda: None) or []
            found = found if isinstance(found, list) else (found.get("items", []) if isinstance(found, dict) else [])
            known = {str(it.get("title", "")).strip().lower() for it in base}
            items = base + [it for it in found if isinstance(it, dict) and str(it.get("title", "")).strip().lower() not in known]
    else:
        items = base
    for it in items:
        ref = str(it.get("source_ref", ""))
        if not ref.startswith(EXPLORE_REF):
            it["source_ref"] = EXPLORE_REF + (ref or project.app_url)
    progress(80, "Saving requirements")
    saved = save_items(db, project, items, derived=True, origin="exploration")
    return {"count": len(saved), "warnings": ai.warnings + change_notes(saved), "panel": report}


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
    return {"count": len(saved), "warnings": ai.warnings + change_notes(saved)}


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
            items.extend(result if isinstance(result, list) else (result.get("items", []) if isinstance(result, dict) else []))
    saved = save_items(db, project, items, derived=True)
    return {"count": len(saved), "warnings": ai.warnings + change_notes(saved)}
