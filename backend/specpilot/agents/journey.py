"""Complete the whole user journey on a test environment (plan 7.5, full journey mode).

Exploration maps every screen but stops at buttons that cannot be undone. When the
environment allows it ("Full journey" switch, on for test and QA environments, never
on production), this module goes further: it starts from a screen whose main button
is irreversible (checkout, payment, place order), fills every field, picks a payment
option, presses the forward button and keeps going until it reaches a confirmation
screen. Card fields get the sandbox test card saved for the environment. Every step is
recorded so AutoQA Studio can write an end-to-end manual case and an automated script.

Values are never logged. Card values are recorded only as environment variable names.
"""

from __future__ import annotations

import re
import time
from urllib.parse import urlparse

from ..payments import CARD_ENV, card_field, card_for_env

FORWARD = ["place order", "pay now", "pay", "confirm order", "confirm", "complete", "purchase", "buy now", "buy", "book", "submit", "proceed", "checkout", "continue", "next", "save"]
NEVER = re.compile(r"(?i)\b(back|cancel|close|remove|delete|log ?out|sign ?out|search|clear|reset|edit|change|menu|help|decrease|increase)\b|^\s*[x\u00d7]\s*$")
CARD_OPTION = re.compile(r"(?i)\b(card|credit|debit)\b")
OTHER_OPTION = re.compile(r"(?i)\b(invoice|cash|cod|cash on delivery|bank|transfer|upi|wallet|pay later|net ?banking)\b")
DONE_TEXT = re.compile(r"(?i)thank you|order (has been )?(placed|confirmed|received|number|id)|confirmation|payment (successful|received|complete)|booking (confirmed|reference)|success")
CHOICE_OK = re.compile(r"(?i)agree|accept|terms|consent|confirm")

JOURNEY_JS = r"""
() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const q = v => (window.CSS && CSS.escape) ? CSS.escape(v) : v;
  const unique = (sel) => { try { return document.querySelectorAll(sel).length === 1; } catch (e) { return false; } };
  const cssOf = (el) => {
    for (const a of ['data-testid', 'data-test', 'data-cy', 'data-qa']) {
      const v = el.getAttribute(a); if (v && unique('[' + a + '="' + v + '"]')) return '[' + a + '="' + v + '"]';
    }
    if (el.id && unique('#' + q(el.id))) return '#' + q(el.id);
    const tag = el.tagName.toLowerCase();
    if (el.getAttribute('name') && unique(tag + '[name="' + el.getAttribute('name') + '"]')) return tag + '[name="' + el.getAttribute('name') + '"]';
    const parts = []; let n = el;
    while (n && n.nodeType === 1 && n !== document.body) {
      if (n.id && unique('#' + q(n.id))) { parts.unshift('#' + q(n.id)); break; }
      const t = n.tagName.toLowerCase(); const sib = Array.from(n.parentNode ? n.parentNode.children : []).filter(c => c.tagName === n.tagName);
      parts.unshift(sib.length > 1 ? t + ':nth-of-type(' + (sib.indexOf(n) + 1) + ')' : t);
      n = n.parentElement;
    }
    return parts.join(' > ');
  };
  const labelFor = (el) => {
    if (el.id) { const l = document.querySelector('label[for="' + q(el.id) + '"]'); if (l) return l.innerText.trim(); }
    const p = el.closest('label'); if (p) return (p.textContent || '').replace(/\s+/g, ' ').trim();
    return el.getAttribute('aria-label') || el.getAttribute('placeholder') || '';
  };
  const dialogs = Array.from(document.querySelectorAll('[role=dialog], dialog[open], .modal, [aria-modal=true]')).filter(vis);
  const root = dialogs.length ? dialogs[dialogs.length - 1] : document;
  const fields = Array.from(root.querySelectorAll('input, select, textarea')).filter(vis).filter(el => !['hidden', 'submit', 'button', 'reset', 'file', 'image'].includes((el.type || '').toLowerCase())).map(el => ({
    css: cssOf(el), tag: el.tagName.toLowerCase(), type: (el.type || '').toLowerCase(), name: el.getAttribute('name') || '', id: el.id || '',
    label: labelFor(el).slice(0, 80), placeholder: el.getAttribute('placeholder') || '', autocomplete: el.getAttribute('autocomplete') || '',
    value: el.tagName === 'SELECT' ? (el.selectedIndex > 0 ? el.value : '') : (['checkbox', 'radio'].includes(el.type) ? (el.checked ? 'on' : '') : el.value),
    required: el.required || el.getAttribute('aria-required') === 'true', min: el.getAttribute('min') || '', max: el.getAttribute('max') || '',
    maxlength: el.getAttribute('maxlength') || '', pattern: el.getAttribute('pattern') || '',
    options: el.tagName === 'SELECT' ? Array.from(el.options).map(o => o.text.trim()) : [],
    invalid: el.getAttribute('aria-invalid') === 'true' || (el.matches && el.matches(':invalid')),
  }));
  const buttons = Array.from(root.querySelectorAll('button, [role=button], input[type=submit], a.button, a.btn')).filter(vis).map(el => ({
    css: cssOf(el), text: (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 60),
    pressed: el.getAttribute('aria-pressed'), disabled: !!el.disabled,
  }));
  const errors = Array.from(document.querySelectorAll('[role=alert], .error, .invalid-feedback, .field-error, .error-message')).filter(vis).map(e => (e.innerText || '').trim()).filter(Boolean).slice(0, 10);
  const heading = (Array.from(document.querySelectorAll('h1, h2')).filter(vis)[0] || {}).innerText || '';
  return { fields, buttons, errors, dialog: dialogs.length > 0, heading: heading.trim().slice(0, 120), title: document.title, text: (document.body.innerText || '').slice(0, 3000) };
}
"""


def _value(f: dict, card: dict, sample_value) -> tuple[str, str]:
    """(value, env var name). Card parts come from the saved sandbox card and are recorded by name only."""
    part = card_field(f)
    if part:
        return card.get(part, ""), CARD_ENV[part]
    text = f"{f.get('name', '')} {f.get('label', '')} {f.get('id', '')} {f.get('placeholder', '')}".lower()
    if f.get("type") == "tel" or re.search(r"phone|mobile", text):
        return "5550100" + str(int(time.time()) % 900 + 100), ""
    if re.search(r"reference|account|digits|transaction|utr|cheque|check no", text):
        return "100200300", ""
    if f["tag"] == "select":
        opts = [o for o in f.get("options", []) if o and not re.match(r"(?i)^[-\s]*(select|choose|please)", o)]
        return (opts[0] if opts else ""), ""
    el = {"type": f.get("type", ""), "name": f.get("name", ""), "label": f.get("label", ""), "id": f.get("id", ""), "min": f.get("min", ""), "max": f.get("max", ""), "maxlength": f.get("maxlength", "")}
    return sample_value(el), ""


def _fix_from_error(f: dict, errors: list[str], current: str) -> str | None:
    """Guess a better value from the error message shown for the field."""
    msg = " ".join(errors).lower()
    m = re.search(r"(\d+)\s*(?:to|-)\s*(\d+)\s*digits", msg)
    if m:
        return "1" * int(m.group(1)) if len(current) < int(m.group(1)) else "123456789012345678901234"[: int(m.group(2))]
    if "digit" in msg or "number" in msg:
        return "100200300"
    if "email" in msg:
        return f"specpilot.{int(time.time()) % 100000}@example.test"
    if re.search(r"at least (\d+)", msg):
        return "Test value " * 3
    return None


def complete_journeys(ex, page, pages_out: list[dict], env, risky_button) -> list[dict]:
    """Run the full journey from each screen with an irreversible main button. Returns recorded journeys."""
    from .exploration import EXTRACT_JS, sample_value

    if not env.allow_irreversible:
        return []
    card = card_for_env(ex.db, env.id)
    def data_fields(p: dict) -> int:
        return sum(1 for e in p["elements"] if e.get("kind") in ("input", "select", "textarea") and e.get("data_type") not in ("search", "checkbox", "radio") and not e.get("sensitive"))

    def has_forward(p: dict) -> bool:
        return any(e.get("kind") == "button" and _forward([{"text": e.get("label", ""), "css": "x", "disabled": False, "pressed": None}], {}) for e in p["elements"])

    # Screens with an irreversible main button (checkout, pay) first, then multi-field forms with Next, Continue or Submit.
    risky = [p for p in pages_out if any(e.get("kind") == "button" and e.get("irreversible") and risky_button.search(e.get("label", "")) for e in p["elements"])]
    forms = [p for p in pages_out if p not in risky and data_fields(p) >= 2 and has_forward(p) and not any(e.get("sensitive") for e in p["elements"])]
    starts = risky + forms
    journeys: list[dict] = []
    for entry in starts[:3]:
        steps: list[dict] = []
        notes: list[str] = []
        screens = [entry["name"]]
        try:
            for st in entry.get("setup") or []:
                page.goto(_abs(page, entry["url"], st["path"]), wait_until="domcontentloaded", timeout=30000)
                _settle(page)
                steps.append({"action": "goto", "path": st["path"]})
                if page.locator(st["css"]).count():
                    el = page.locator(st["css"]).first
                    try:
                        label = (el.get_attribute("aria-label") or el.inner_text() or "").strip()
                    except Exception:  # noqa: BLE001
                        label = ""
                    label = label if len(label) > 1 else (st.get("label") or "the setup button")
                    el.click(timeout=5000)
                    _settle(page)
                    steps.append({"action": "click", "css": st["css"], "label": label[:60]})
            page.goto(entry["url"], wait_until="domcontentloaded", timeout=30000)
            _settle(page)
            steps.append({"action": "goto", "path": _path(entry["url"])})
            clicked: dict[str, int] = {}
            final = None
            for _round in range(10):
                state = page.evaluate(JOURNEY_JS)
                url_before = page.url
                # 1. Fill what is empty.
                for f in state["fields"]:
                    if f["value"] or f["type"] == "search" or re.search(r"(?i)search", f["label"] + f["name"]):
                        continue
                    if f["type"] == "password" or f["autocomplete"] == "one-time-code":
                        continue  # never invent secrets
                    if f["type"] in ("checkbox", "radio"):
                        if f["required"] or CHOICE_OK.search(f["label"]) or f["type"] == "radio":
                            page.locator(f["css"]).first.check(timeout=3000)
                            steps.append({"action": "check", "css": f["css"], "label": f["label"]})
                        continue
                    value, env_var = _value(f, card, sample_value)
                    if env_var and not value:
                        notes.append("A card field needs the sandbox test card. Add it under Set test account on the Inputs tab.")
                        raise StopIteration
                    if not value:
                        continue
                    if f["tag"] == "select":
                        page.locator(f["css"]).first.select_option(label=value, timeout=3000)
                        steps.append({"action": "select", "css": f["css"], "value": value, "label": f["label"]})
                    else:
                        page.locator(f["css"]).first.fill(value, timeout=3000)
                        steps.append({"action": "fill", "css": f["css"], **({"env": env_var} if env_var else {"value": value}), "label": f["label"]})
                # 2. Pick a payment or delivery option when a choice group is waiting.
                choices = [b for b in state["buttons"] if b["pressed"] == "false" and not b["disabled"]]
                if choices and not any(b["pressed"] == "true" for b in state["buttons"]):
                    pick = next((b for b in choices if (CARD_OPTION if card else OTHER_OPTION).search(b["text"])), None) or next((b for b in choices if OTHER_OPTION.search(b["text"])), None) or choices[0]
                    if clicked.get(pick["css"], 0) < 1:
                        page.locator(pick["css"]).first.click(timeout=5000)
                        clicked[pick["css"]] = 1
                        steps.append({"action": "click", "css": pick["css"], "label": f"Choose '{pick['text']}'"})
                        _settle(page)
                        continue
                # 3. Press the forward button.
                btn = _forward(state["buttons"], clicked)
                if btn is None:
                    final = state
                    break
                clicked[btn["css"]] = clicked.get(btn["css"], 0) + 1
                page.locator(btn["css"]).first.click(timeout=8000)
                steps.append({"action": "click", "css": btn["css"], "label": btn["text"]})
                _settle(page, extra=1.0)
                after = page.evaluate(JOURNEY_JS)
                if _path(page.url) != _path(url_before):
                    screens.append(after["heading"] or after["title"])
                    if DONE_TEXT.search(after["text"][:1500]) or _forward(after["buttons"], {}) is None:
                        final = after
                        break
                    continue
                if after["errors"]:
                    # The app rejected something. Fix the fields it flagged once, then try again.
                    fixed = False
                    for f in after["fields"]:
                        if f["invalid"] or (f["value"] == "" and f["required"]):
                            better = _fix_from_error(f, after["errors"], f["value"])
                            if better and not card_field(f):
                                page.locator(f["css"]).first.fill(better, timeout=3000)
                                _replace_fill(steps, f["css"], better, f["label"])
                                fixed = True
                    if not fixed or clicked[btn["css"]] > 2:
                        notes.append("Stopped: the app showed " + "; ".join(after["errors"])[:200])
                        final = after
                        break
            if final is None:
                final = page.evaluate(JOURNEY_JS)
        except StopIteration:
            final = page.evaluate(JOURNEY_JS)
        except Exception as exc:  # noqa: BLE001 - one failed journey must not stop exploration
            notes.append(f"Journey stopped: {str(exc)[:200]}")
            try:
                final = page.evaluate(JOURNEY_JS)
            except Exception:  # noqa: BLE001
                final = {"heading": "", "title": "", "text": ""}
        done = bool(DONE_TEXT.search((final.get("text") or "")[:1500])) and _path(page.url) != _path(entry["url"])
        j = {
            "name": f"Complete the journey from {entry['name']} to {final.get('heading') or final.get('title') or 'the end'}",
            "start": entry["url"], "steps": steps, "final_path": _path(page.url), "final_heading": final.get("heading", ""),
            "completed": done, "screens": screens, "notes": notes,
        }
        journeys.append(j)
        ex.notes.extend(notes)
        if done:
            ex.created_data.append({"page": page.url, "action": "Full journey: " + j["name"], "values": {}})
            if page.url not in [p["url"] for p in pages_out] and _path(page.url) not in [_path(p["url"]) for p in pages_out]:
                try:
                    info = page.evaluate(EXTRACT_JS)
                    keep = ex.fill_forms
                    ex.fill_forms = False
                    shot = ex._capture_page(page, info, env)
                    ex.fill_forms = keep
                    shot["setup"] = []
                    shot["journey_end"] = True  # reached only by completing the journey
                    pages_out.append(shot)
                except Exception:  # noqa: BLE001
                    pass
    return journeys


def _forward(buttons: list[dict], clicked: dict) -> dict | None:
    cands = [b for b in buttons if not b["disabled"] and b["text"] and not NEVER.search(b["text"]) and b["pressed"] is None and clicked.get(b["css"], 0) < 3]
    for word in FORWARD:
        for b in cands:
            if re.search(r"(?i)\b" + re.escape(word) + r"\b", b["text"]):
                return b
    return None


def _replace_fill(steps: list[dict], css: str, value: str, label: str) -> None:
    for s in steps:
        if s.get("action") == "fill" and s.get("css") == css and "env" not in s:
            s["value"] = value
            return
    steps.append({"action": "fill", "css": css, "value": value, "label": label})


def _settle(page, extra: float = 0.3) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=10000)
    except Exception:  # noqa: BLE001 - busy pages never go idle
        pass
    time.sleep(extra)


def _path(url: str) -> str:
    u = urlparse(url)
    return (u.path or "/") + (("?" + u.query) if u.query and not re.search(r"(?i)order|id=", u.query) else "")


def _abs(page, base: str, path: str) -> str:
    if path.startswith("http"):
        return path
    u = urlparse(base)
    return f"{u.scheme}://{u.netloc}{path}"
