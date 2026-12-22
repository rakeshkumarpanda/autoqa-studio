"""Exploration agent (plan sections 7.8 and 7.13).

Opens the app in Playwright on an allowlisted test environment only, records
network calls to learn API field names and types, collects locators, fills
forms with valid data and builds page objects in the framework's style.

Safety rules:
* Never runs on a host that is not allowlisted, or that looks like production.
* Never clicks payment, deletion, email, logout or other irreversible actions
  unless the environment allows it.
* Login, OTP and other verification steps use stored test credentials first,
  then pause and ask the person. Values never reach a model or a log, and are
  masked in screenshots.
* Stops after the configured number of failed logins. Never bypasses CAPTCHA.
"""

from __future__ import annotations

import json
import random
import re
import string
import time
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urljoin, urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import runtime
from ..ai.layer import AILayer
from ..audit import record
from ..config import settings
from ..generators.codegen import page_object
from ..generators.naming import camel, words
from ..models import Environment, PageObject, Project, TestAccountRef
from ..security import mask, read_secret

UNSAFE_LINK = re.compile(r"(?i)\b(delete|remove|destroy|unsubscribe|deactivate|close account|log ?out|sign ?out)\b")
IRREVERSIBLE = re.compile(r"(?i)\b(pay|payment|purchase|buy|checkout|place order|confirm order|delete|remove|destroy|cancel (?:policy|order|account|subscription)|transfer|send|email|unsubscribe|close account|deactivate|log ?out|sign ?out|submit claim|bind|issue policy)\b")
RISKY_BUTTON = re.compile(r"(?i)\b(proceed|pay|payment|place order|order|checkout|purchase|buy|book|confirm|submit)\b")
PROD_HINT = re.compile(r"(?i)(^|\.)(prod|production|live|www)\.")

EXTRACT_JS = r"""
() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const labelFor = (el) => {
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) return l.innerText.trim(); }
    const p = el.closest('label');
    if (p) { const c = p.cloneNode(true); c.querySelectorAll('input, select, textarea, option').forEach(n => n.remove()); const t = c.innerText !== undefined ? c.textContent : ''; return (t || '').replace(/\s+/g, ' ').trim(); }
    return el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('title') || '';
  };
  const out = [];
  const nodes = document.querySelectorAll('input, select, textarea, button, a[href], [role=button], [role=link], [role=checkbox], [role=combobox], [role=tab], [role=menuitem], [onclick]');
  nodes.forEach((el, i) => {
    if (!vis(el)) return;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (type === 'hidden') return;
    const role = el.getAttribute('role') || (tag === 'a' ? 'link' : (tag === 'button' || type === 'submit' || type === 'button' ? 'button' : ''));
    out.push({
      idx: i, tag, type, role,
      id: el.id || '', name: el.getAttribute('name') || '',
      testid: el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa') || el.getAttribute('data-cy') || '',
      testattr: el.hasAttribute('data-testid') ? 'data-testid' : el.hasAttribute('data-test') ? 'data-test' : el.hasAttribute('data-qa') ? 'data-qa' : el.hasAttribute('data-cy') ? 'data-cy' : '',
      label: labelFor(el).slice(0, 80),
      text: ((tag === 'input' && !['submit', 'button', 'reset'].includes(type)) || tag === 'select' || tag === 'textarea' ? '' : (el.innerText || el.value || '')).trim().slice(0, 80),
      href: el.getAttribute('href') || '',
      required: el.required || el.getAttribute('aria-required') === 'true',
      pattern: el.getAttribute('pattern') || '', min: el.getAttribute('min') || '', max: el.getAttribute('max') || '', step: el.getAttribute('step') || '',
      minlength: el.getAttribute('minlength') || '', maxlength: el.getAttribute('maxlength') || '',
      autocomplete: el.getAttribute('autocomplete') || '',
      options: tag === 'select' ? Array.from(el.options).slice(0, 30).map(o => o.text.trim()) : [],
      cls: (el.className && typeof el.className === 'string') ? el.className.split(/\s+/).slice(0, 3).join('.') : '',
    });
  });
  return { title: document.title, elements: out, hasPassword: !!document.querySelector('input[type=password]'),
    hasOtp: !!document.querySelector('input[autocomplete=one-time-code], input[name*=otp i], input[id*=otp i], input[name*=verification i]'),
    hasCaptcha: !!document.querySelector('iframe[src*=recaptcha], iframe[src*=hcaptcha], .g-recaptcha, .h-captcha, [class*=captcha i]'),
    text: document.body ? document.body.innerText.slice(0, 3000) : '',
    meta: (() => {
      const txt = (q) => Array.from(document.querySelectorAll(q)).filter(vis).map(e => e.innerText.trim()).filter(Boolean);
      const imgs = Array.from(document.images).filter(vis);
      const tables = Array.from(document.querySelectorAll('table')).filter(vis).map(t => Array.from(t.querySelectorAll('th')).map(h => h.innerText.trim()).filter(Boolean).slice(0, 12));
      // Repeated cards such as products or list items: same class used 3 or more times.
      const counts = {};
      document.querySelectorAll('[class]').forEach(e => { if (!vis(e) || typeof e.className !== 'string') return; const c = e.className.trim().split(/\s+/)[0]; if (c && /card|product|item|tile|row|result|post|listing/i.test(c)) counts[c] = (counts[c] || 0) + 1; });
      const repeated = Object.entries(counts).filter(([, n]) => n >= 3).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([c, n]) => ({ cls: c, count: n }));
      const prices = (document.body ? document.body.innerText : '').match(/(?:[$\u20ac\u00a3\u20b9]|Rs\.?|INR|USD)\s?\d[\d,]*(?:\.\d+)?/g) || [];
      return {
        headings: txt('h1, h2, h3').slice(0, 15).map(t => t.slice(0, 80)),
        images: imgs.length, images_no_alt: imgs.filter(i => !(i.getAttribute('alt') || '').trim()).length,
        tables, repeated, prices: prices.length,
        has_search: !!document.querySelector('input[type=search], input[name*=search i], input[placeholder*=search i], [role=search]'),
        has_nav: !!document.querySelector('nav, [role=navigation], header a'),
        forms: document.querySelectorAll('form').length,
        alerts: txt('[role=alert], .alert, .toast, .error, .success').slice(0, 5),
      };
    })() };
}
"""


def launch_browser(p):
    """Start Chromium from Playwright, SPECPILOT_BROWSER_PATH or a system Chrome."""
    kwargs = {"headless": settings.headless}
    candidates = [settings.browser_path] if settings.browser_path else []
    candidates += ["", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]
    last = None
    for exe in candidates:
        try:
            if exe:
                if not Path(exe).exists():
                    continue
                return p.chromium.launch(executable_path=exe, **kwargs)
            return p.chromium.launch(**kwargs)
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(f"No browser available. Run 'playwright install chromium' or set SPECPILOT_BROWSER_PATH. ({last})")


def is_allowed(url: str, envs: list[Environment]) -> tuple[bool, str, Environment | None]:
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False, "URL has no host", None
    for blocked in settings.blocked_hosts:
        if blocked and host.startswith(blocked):
            return False, f"Host {host} matches the production block list ({blocked})", None
    if PROD_HINT.search(host + ".") and not any(host == (urlparse(e.base_url).hostname or "") for e in envs if e.allowlisted):
        return False, f"Host {host} looks like production", None
    for e in envs:
        eh = (urlparse(e.base_url).hostname or "").lower()
        if e.allowlisted and e.kind in ("test", "qa", "staging", "dev", "uat") and (host == eh or host.endswith("." + eh)):
            return True, "", e
    return False, f"Host {host} is not on this project's environment allowlist. Add it as a test, QA or staging environment first.", None


def _number(text) -> Decimal | None:
    try:
        n = Decimal(str(text).strip())
    except (InvalidOperation, ValueError):
        return None
    return n if n.is_finite() else None


def number_sample(el: dict) -> str:
    """A value near the middle of the allowed range that also fits the field's step.

    Browsers treat a number field without a step as whole numbers only, counted from min.
    """
    lo, hi = _number(el.get("min") or ""), _number(el.get("max") or "")
    raw = str(el.get("step") or "").strip().lower()
    step = _number(raw)
    if raw == "any":
        step = Decimal("0.01")
    elif step is None or step <= 0:
        step = Decimal(1)
    base = lo if lo is not None else Decimal(0)
    if lo is None:
        lo = min(Decimal(1), hi) if hi is not None else Decimal(1)
        if hi is not None and hi < 1:
            lo = hi - 100 * step
    if hi is None:
        hi = lo + max(Decimal(99), 100 * step)
    value = base + ((lo + hi) / 2 - base) // step * step
    if value < lo:
        value += step
    if value > hi:
        value = lo
    return f"{value.normalize():f}"


def sample_value(el: dict) -> str:
    t, name = el.get("type", ""), f"{el.get('name', '')} {el.get('label', '')} {el.get('id', '')}".lower()
    stamp = time.strftime("%m%d%H%M")
    if t == "email" or "email" in name:
        return f"specpilot.{stamp}@example.test"
    if t in ("tel",) or re.search(r"phone|mobile|tel", name):
        return "5550100" + str(random.randint(100, 999))
    if re.search(r"reference|account no|transaction|utr|digits", name):
        return "100200300"
    if t == "number" or re.search(r"age|amount|qty|quantity|count|number|sum", name):
        return number_sample(el)
    if t == "date" or "date" in name or "dob" in name:
        d = date.today() - timedelta(days=365 * 30) if re.search(r"birth|dob", name) else date.today() + timedelta(days=7)
        return d.isoformat()
    if t == "url" or "website" in name:
        return "https://example.test"
    if re.search(r"zip|postal|pin ?code", name):
        return "12345"
    if re.search(r"user ?_?name|user ?_?id|login ?_?(name|id)|nick ?_?name", name):
        return "testuser"
    if re.search(r"first", name):
        return "Test"
    if re.search(r"last|surname", name):
        return "User"
    if re.search(r"name", name):
        return "Test User"
    if re.search(r"city", name):
        return "Springfield"
    if re.search(r"address|street", name):
        return "1 Test Street"
    max_len = int(el["maxlength"]) if el.get("maxlength", "").isdigit() else 20
    base = "Test " + "".join(random.choices(string.ascii_letters, k=6))
    return base[: max(1, max_len)]


def data_type(el: dict) -> str:
    if el["tag"] == "select":
        return "select"
    if el["tag"] == "textarea":
        return "text"
    if el["tag"] in ("button", "a"):
        return el.get("role") or "button"
    return el.get("type") or "text"


def kind_of(el: dict) -> str:
    if el["tag"] in ("input",) and el.get("type") in ("submit", "button", "reset", "image"):
        return "button"
    if el["tag"] == "a" or el.get("role") == "link":
        return "link"
    if el["tag"] == "button" or el.get("role") in ("button", "menuitem", "tab"):
        return "button"
    if el.get("role") in ("checkbox", "combobox"):
        return "input"
    return el["tag"] if el["tag"] in ("input", "select", "textarea") else "button"


def candidate_locators(el: dict) -> list[dict]:
    cands = []
    if el.get("testid"):
        cands.append({"strategy": "testid", "value": el["testid"]} if el.get("testattr") == "data-testid" else {"strategy": "css", "value": f"[{el['testattr']}=\"{el['testid']}\"]"})
    if el.get("id") and not re.search(r"\d{3,}|[a-f0-9]{8,}|^(ember|react|mui|radix|:r)", el["id"], re.I):
        cands.append({"strategy": "id", "value": el["id"]})
    if el.get("name") and el["tag"] in ("input", "select", "textarea"):
        cands.append({"strategy": "name", "value": el["name"]})
    if kind_of(el) in ("button", "link") and (el.get("text") or el.get("label")):
        cands.append({"strategy": "role", "role": "link" if kind_of(el) == "link" else "button", "name": (el.get("text") or el.get("label"))[:60], "value": (el.get("text") or el.get("label"))[:60]})
    if el.get("label") and el["tag"] in ("input", "select", "textarea"):
        cands.append({"strategy": "label", "value": el["label"][:60]})
    if el.get("cls"):
        cands.append({"strategy": "css", "value": f"{el['tag']}.{el['cls']}"})
    return cands


def to_playwright_selector(loc: dict) -> str:
    s, v = loc["strategy"], loc["value"]
    if s == "testid":
        return f"[data-testid=\"{v}\"]"
    if s == "id":
        return f"[id=\"{v}\"]"
    if s == "name":
        return f"[name=\"{v}\"]"
    if s == "role":
        return f"role={loc.get('role', 'button')}[name=\"{loc.get('name', v)}\"]"
    if s == "label":
        return f"internal:label=\"{v}\"i"
    if s == "xpath":
        return f"xpath={v}"
    return v


def _element_name(el: dict) -> str:
    base = el.get("label") or el.get("text") or el.get("name") or el.get("id") or el.get("testid") or el["tag"]
    base = " ".join(words(base)[:5]) or el["tag"]
    suffix = {"button": "Button", "link": "Link", "select": "Select"}.get(kind_of(el), "")
    if suffix and not base.lower().endswith(suffix.lower()):
        base = f"{base} {suffix}"
    return camel(base)


def _infer_json_types(obj, prefix="") -> dict:
    out = {}
    if isinstance(obj, dict):
        for k, v in list(obj.items())[:100]:
            key = f"{prefix}.{k}" if prefix else k
            if isinstance(v, (dict, list)):
                out.update(_infer_json_types(v, key))
            else:
                out[key] = type(v).__name__ if v is not None else "null"
    elif isinstance(obj, list) and obj:
        out.update(_infer_json_types(obj[0], prefix + "[]"))
    return out



CSS_OF_JS = """el => {
  const q = v => (window.CSS && CSS.escape) ? CSS.escape(v) : v;
  const t = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-cy');
  if (t) return '[data-testid="' + t + '"]'.replace('data-testid', el.hasAttribute('data-testid') ? 'data-testid' : (el.hasAttribute('data-test') ? 'data-test' : 'data-cy'));
  if (el.id) return '#' + q(el.id);
  const tag = el.tagName.toLowerCase();
  if (el.getAttribute('name')) return tag + '[name="' + el.getAttribute('name') + '"]';
  if (el.getAttribute('type')) return tag + '[type="' + el.getAttribute('type') + '"]';
  return tag;
}"""


def css_of(locator) -> str:
    """A plain CSS selector for an element, usable by Playwright, Selenium and Cypress."""
    try:
        return locator.evaluate(CSS_OF_JS)
    except Exception:  # noqa: BLE001
        return ""

class Explorer:
    def __init__(self, db: Session, project: Project, ai: AILayer, max_pages: int = 10, fill_forms: bool = True, submit_forms: bool = False, progress=lambda p, m="": None):
        self.db = db
        self.project = project
        self.ai = ai
        self.max_pages = max_pages
        self.fill_forms = fill_forms
        self.submit_forms = submit_forms
        self.progress = progress
        self.envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
        self.network: list[dict] = []
        self.created_data: list[dict] = []
        self.typed_secrets: list[str] = []
        self.login_attempts = 0
        self.login_flow: dict = {}
        self.notes: list[str] = []
        self.journeys: list[dict] = []
        self.state_actions: list[dict] = []  # clicks that changed app state, replayed by screens that need it
        self.artifacts = settings.data_dir / "artifacts" / f"project-{project.id}"
        self.artifacts.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- browser

    def _launch(self, p):
        return launch_browser(p)

    def _account(self, env: Environment) -> TestAccountRef | None:
        return self.db.scalar(select(TestAccountRef).where(TestAccountRef.environment_id == env.id))

    def _on_request(self, req):
        if req.resource_type not in ("xhr", "fetch"):
            return
        body = None
        try:
            raw = req.post_data or ""
            body = json.loads(raw) if raw.strip().startswith(("{", "[")) else raw
        except (ValueError, TypeError):
            body = None
        self.network.append({"method": req.method, "url": req.url.split("?")[0], "request_fields": _infer_json_types(body) if isinstance(body, (dict, list)) else {}, "raw": mask(json.dumps(body) if isinstance(body, (dict, list)) else str(body or ""))[:2000], "status": None, "response_fields": {}})

    def _on_response(self, res):
        if res.request.resource_type not in ("xhr", "fetch"):
            return
        for entry in reversed(self.network):
            if entry["url"] == res.url.split("?")[0] and entry["status"] is None:
                entry["status"] = res.status
                try:
                    if "json" in (res.headers.get("content-type") or ""):
                        entry["response_fields"] = _infer_json_types(res.json())
                except Exception:  # noqa: BLE001
                    pass
                break

    # ------------------------------------------------------------- verification steps

    def _ask(self, env: Environment, site: str, field: str, reason: str) -> str | None:
        prompt = runtime.create(self.db, self.project.id, site, field, reason, environment=env.name, run_ref="exploration", timeout=env.otp_wait_seconds)
        self.db.commit()
        self.progress(-1, f"Waiting for you to enter the {field} for {site}")
        value = runtime.wait_for(prompt.id, env.otp_wait_seconds)
        if value:
            self.typed_secrets.append(value)
        return value

    def _handle_verification(self, page, env: Environment, info: dict) -> str:
        """Return 'ok', 'blocked' or 'stop'."""
        site = urlparse(page.url).hostname or page.url
        if info.get("hasCaptcha"):
            self.notes.append(f"CAPTCHA found on {page.url}. AutoQA Studio never bypasses CAPTCHA. Ask the team to turn it off or allowlist the runner on the test environment.")
            return "stop"
        acct = self._account(env)
        if info.get("hasPassword"):
            if self.login_attempts >= env.max_login_attempts:
                self.notes.append(f"Stopped after {self.login_attempts} failed login attempts to avoid locking the account.")
                return "stop"
            user = read_secret(self.db, acct.username_secret_id) if acct else None
            pwd = read_secret(self.db, acct.password_secret_id) if acct else None
            if not user:
                user = self._ask(env, site, "username", "The exploration agent reached a login page.")
            if user and not pwd:
                pwd = self._ask(env, site, "password", "The exploration agent reached a login page.")
            if not user or not pwd:
                self.notes.append(f"Login on {page.url} is Blocked: no credentials were given in time.")
                return "blocked"
            self.typed_secrets += [user, pwd]
            user_box = page.locator("input[type=email], input[autocomplete=username], input[name*=user i], input[name*=email i], input[name*=login i], input[id*=user i], input[id*=email i], input[type=text]").first
            user_box.fill(user)
            pwd_box = page.locator("input[type=password]").first
            pwd_box.fill(pwd)
            self.login_attempts += 1
            submit = page.locator("button[type=submit], input[type=submit], button:has-text('Sign in'), button:has-text('Log in'), button:has-text('Login')").first
            self.login_flow.update({"login_path": urlparse(page.url).path or "/", "user": css_of(user_box), "password": css_of(pwd_box), "submit": css_of(submit)})
            submit.click()
            self._wait_form_gone(page, "input[type=password]")
            record(self.db, "exploration_login", self.project.id, actor="agent", site=site, environment=env.name, attempt=self.login_attempts)
            return "ok"
        if info.get("hasOtp") or re.search(r"(?i)/(mfa|2fa|otp|verify|verification)", page.url):
            code = None
            if env.otp_method == "totp" and acct and acct.totp_secret_id:
                import pyotp

                code = pyotp.TOTP(read_secret(self.db, acct.totp_secret_id)).now()
            elif env.otp_method in ("manual", "mailbox"):
                code = self._ask(env, site, "otp", "The site asked for a one-time verification code.")
            if not code:
                self.notes.append(f"OTP step on {page.url} is Blocked: needs human input.")
                return "blocked"
            self.typed_secrets.append(code)
            otp_box = page.locator("input[autocomplete=one-time-code], input[name*=otp i], input[id*=otp i], input[name*=code i], input[name*=verification i]").first
            otp_btn = page.locator("button[type=submit], input[type=submit], button:has-text('Verify'), button:has-text('Continue')").first
            self.login_flow.update({"otp_path": urlparse(page.url).path, "otp": css_of(otp_box), "otp_submit": css_of(otp_btn)})
            otp_box.fill(code)
            otp_btn.click()
            self._wait_form_gone(page, "input[autocomplete=one-time-code], input[name*=otp i], input[id*=otp i], input[name*=code i], input[name*=verification i]")
            record(self.db, "exploration_otp", self.project.id, actor="agent", site=site, environment=env.name)
            return "ok"
        return "ok"

    # ------------------------------------------------------------- main loop

    def run(self, start_url: str, profile: dict) -> dict:
        from playwright.sync_api import sync_playwright

        allowed, why, env = is_allowed(start_url, self.envs)
        if not allowed or env is None:
            raise PermissionError(why)
        record(self.db, "exploration_started", self.project.id, actor="agent", url=start_url, environment=env.name)
        pages_out: list[dict] = []
        with sync_playwright() as p:
            browser = self._launch(p)
            ctx_kwargs: dict = {"ignore_https_errors": True, "viewport": {"width": 1366, "height": 900}}
            acct = self._account(env)
            state = read_secret(self.db, acct.storage_state_secret_id) if acct and acct.storage_state_secret_id else None
            if state:
                ctx_kwargs["storage_state"] = json.loads(state)
            context = browser.new_context(**ctx_kwargs)
            context.on("request", self._on_request)
            context.on("response", self._on_response)
            page = context.new_page()
            queue = [start_url]
            seen: set[str] = set()
            origin = urlparse(start_url).netloc
            start_path = urlparse(start_url).path
            scope = start_path if start_path.endswith("/") else start_path.rsplit("/", 1)[0] + "/"
            templates: dict[str, int] = {}
            signatures: set[str] = set()
            captured: set[str] = set()

            def page_key(u: str) -> str:
                base, _, frag = u.partition("#")
                # Keep hash routes such as #/cart, drop plain anchors such as #top.
                return base.rstrip("/") + ("#" + frag if frag.startswith(("/", "!")) else "")

            def enqueue(nxt: str) -> None:
                pu = urlparse(nxt)
                if pu.netloc != origin or not nxt.startswith("http") or re.search(r"\.(pdf|zip|png|jpe?g|gif|svg|docx?|xlsx?|csv)$", pu.path, re.I):
                    return
                if not (pu.path + "/").startswith(scope) and not pu.path.startswith(scope):
                    return
                if re.search(r"(?i)log-?out|sign-?out", nxt):
                    return
                k = page_key(nxt)
                if k in seen or k in (page_key(q) for q in queue):
                    return
                # Sort, filter, search and paging links show the same screen with other data.
                if pu.query and re.fullmatch(r"(?i)((sort|order|category|cat|filter|q|query|search|page|limit|view|status|brand|min|max|price)[^=]*=[^&]*&?)+", pu.query):
                    if any(page_key(x).split("?")[0] == k.split("?")[0] for x in list(seen) + queue):
                        return
                tpl = re.sub(r"\d+", "{n}", k)
                if templates.get(tpl, 0) >= 2:
                    return  # same screen with another id, two samples are enough
                templates[tpl] = templates.get(tpl, 0) + 1
                queue.append(nxt)
            while queue and len(pages_out) < self.max_pages:
                url = queue.pop(0)
                key = page_key(url)
                if key in seen:
                    continue
                seen.add(key)
                ok, why, _ = is_allowed(url, self.envs)
                if not ok:
                    self.notes.append(f"Skipped {url}: {why}")
                    continue
                self.progress(10 + int(80 * len(pages_out) / self.max_pages), f"Exploring {url}")
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_load_state("networkidle", timeout=15000)
                except Exception as exc:  # noqa: BLE001
                    self.notes.append(f"Could not open {url}: {str(exc)[:200]}")
                    continue
                info = page.evaluate(EXTRACT_JS)
                if info.get("hasPassword") or info.get("hasOtp") or info.get("hasCaptcha"):
                    state_ = self._handle_verification(page, env, info)
                    if state_ == "stop":
                        break
                    if state_ == "ok":
                        info = page.evaluate(EXTRACT_JS)
                        if info.get("hasPassword") and self.login_attempts:
                            if self.login_attempts >= env.max_login_attempts:
                                self.notes.append("Login did not succeed. Stopped to avoid locking the account.")
                                break
                            seen.discard(key)
                            queue.insert(0, url)
                            continue
                landed = page_key(page.url)
                if landed in captured:
                    continue  # a redirect or a link brought us back to a screen we already have
                sig = "|".join(sorted(f"{e['tag']}:{e.get('label') or e.get('text') or e.get('name')}" for e in info["elements"])) + "|" + (info.get("title") or "") + "|" + "|".join((info.get("meta") or {}).get("headings") or [])
                if sig in signatures:
                    continue
                signatures.add(sig)
                captured.add(landed)
                seen.add(landed)
                page_entry = self._capture_page(page, info, env)
                page_entry["setup"] = list(self.state_actions)
                pages_out.append(page_entry)
                if page_key(page.url) != landed:
                    try:
                        page.goto(page_entry["url"], wait_until="domcontentloaded", timeout=30000)
                        page.wait_for_load_state("networkidle", timeout=10000)
                    except Exception:  # noqa: BLE001
                        pass
                for el in info["elements"]:
                    if el["tag"] == "a" and el.get("href") and not el["href"].startswith(("javascript:", "mailto:", "tel:")) and not UNSAFE_LINK.search(el.get("text", "") + " " + el["href"]):
                        enqueue(urljoin(page.url, el["href"]))
                self._discover_by_click(page, info, enqueue)
            if env.allow_irreversible and pages_out:
                from .journey import complete_journeys

                self.progress(92, "Completing the full journey (Full journey is on for this environment)")
                self.journeys = complete_journeys(self, page, pages_out, env, RISKY_BUTTON)
            context.close()
            browser.close()
        # Optional AI naming pass. Values are never sent, only element metadata.
        saved = self._save(pages_out, profile)
        if self.login_flow.get("user") and self.login_flow.get("password"):
            settings = dict(self.project.settings or {})
            settings["login_flow"] = self.login_flow
            self.project.settings = settings
        if self.journeys:
            settings = dict(self.project.settings or {})
            settings["journeys"] = self.journeys
            self.project.settings = settings
        record(self.db, "exploration_finished", self.project.id, actor="agent", pages=len(saved), created_data=len(self.created_data))
        return {"pages": len(saved), "network_calls": len(self.network), "login_flow": bool(self.login_flow), "notes": self.notes, "created_data": self.created_data, "journeys": [{"name": j["name"], "steps": len(j["steps"]), "completed": j["completed"]} for j in self.journeys], "warnings": self.ai.warnings}

    @staticmethod
    def _wait_form_gone(page, selector: str) -> None:
        """Many sites check the login with a request and redirect after a short delay. Wait for that."""
        try:
            page.locator(selector).first.wait_for(state="hidden", timeout=20000)
        except Exception:  # noqa: BLE001 - the caller checks whether the form is still there
            pass
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:  # noqa: BLE001
            pass

    def _discover_by_click(self, page, info: dict, enqueue) -> None:
        """Single-page apps route with buttons and menus. Click safe ones and keep any new screen URL."""
        here = page.url
        tried = 0
        for el in info["elements"]:
            if tried >= 15:
                break
            if el["tag"] == "a" and el.get("href") and not el["href"].startswith(("#", "javascript:")):
                continue
            if el["tag"] in ("input", "select", "textarea") or el.get("type") in ("submit", "reset"):
                continue
            label = (el.get("text") or el.get("label") or "").strip()
            if not label or IRREVERSIBLE.search(label) or re.search(r"(?i)log-?out|sign-?out|delete|remove|clear", label):
                continue
            cands = candidate_locators(el)
            if not cands:
                continue
            tried += 1
            loc = page.locator(to_playwright_selector(cands[0])).first
            css = css_of(loc)
            try:
                loc.click(timeout=3000)
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:  # noqa: BLE001
                continue
            if page.url != here:
                enqueue(page.url)
                try:
                    page.goto(here, wait_until="domcontentloaded", timeout=20000)
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:  # noqa: BLE001
                    return
            else:
                # A click that stays on the screen can change app state (add to cart, select a plan).
                # Keep it as a setup step: screens that need that state replay it in the tests.
                if css and not re.search(r"(?i)menu|toggle|user|account|profile|close|cancel|help|theme|language|decrease|minus", label + " " + css):
                    step = {"path": re.sub(r"^https?://[^/]+", "", here) or "/", "css": css}
                    if step not in self.state_actions:
                        self.state_actions.append(step)
                        self.state_actions = self.state_actions[-3:]
                try:
                    page.keyboard.press("Escape")
                except Exception:  # noqa: BLE001
                    pass

    def _capture_page(self, page, info: dict, env: Environment) -> dict:
        start_url = page.url  # filling a filter or sort box can change the address
        elements = []
        for el in info["elements"]:
            loc = None
            for cand in candidate_locators(el):
                try:
                    if page.locator(to_playwright_selector(cand)).count() == 1:
                        loc = cand
                        break
                except Exception:  # noqa: BLE001
                    continue
            if not loc:
                cands = candidate_locators(el)
                loc = cands[0] if cands else {"strategy": "css", "value": f"{el['tag']} >> nth={el['idx']}"}
                loc["unique"] = False
            item = {
                "name": _element_name(el), "label": el.get("label") or el.get("text", ""), "kind": kind_of(el), "data_type": data_type(el),
                "required": bool(el.get("required")), "pattern": el.get("pattern", ""), "min": el.get("min", ""), "max": el.get("max", ""), "step": el.get("step", ""),
                "maxlength": el.get("maxlength", ""), "minlength": el.get("minlength", ""), "options": el.get("options", []), "locator": loc,
                "sensitive": el.get("type") == "password" or el.get("autocomplete") == "one-time-code",
                "irreversible": kind_of(el) in ("button", "link") and bool(IRREVERSIBLE.search(el.get("text", "") + " " + el.get("label", ""))),
            }
            if item["kind"] in ("input", "textarea") and not item["sensitive"]:
                item["sample"] = sample_value(el)
            elif item["kind"] == "select" and item["options"]:
                item["sample"] = item["options"][1] if len(item["options"]) > 1 else item["options"][0]
            elements.append(item)
        before = len(self.network)
        if self.fill_forms:
            for item in elements:
                if item["kind"] in ("input", "textarea") and not item["sensitive"] and item["data_type"] not in ("checkbox", "radio", "file", "submit", "button") and item.get("sample"):
                    try:
                        page.locator(to_playwright_selector(item["locator"])).first.fill(item["sample"], timeout=3000)
                    except Exception:  # noqa: BLE001
                        item["fill_error"] = True
                elif item["kind"] == "select" and item.get("sample"):
                    try:
                        page.locator(to_playwright_selector(item["locator"])).first.select_option(label=item["sample"], timeout=3000)
                    except Exception:  # noqa: BLE001
                        item["fill_error"] = True
            if self.submit_forms:
                btn = next((e for e in elements if e["kind"] == "button" and not e["irreversible"] and re.search(r"(?i)save|submit|continue|next|calculate|quote|search|create|add", e["label"])), None)
                if btn and (not btn["irreversible"] or env.allow_irreversible):
                    try:
                        page.locator(to_playwright_selector(btn["locator"])).first.click(timeout=5000)
                        page.wait_for_load_state("networkidle", timeout=15000)
                        self.created_data.append({"page": page.url, "action": btn["label"], "values": {e["name"]: e.get("sample") for e in elements if e.get("sample")}})
                    except Exception as exc:  # noqa: BLE001
                        self.notes.append(f"Submit on {page.url} failed: {str(exc)[:150]}")
        # Map fields to API names by matching filled values in request bodies.
        calls = self.network[before:]
        for item in elements:
            if not item.get("sample"):
                continue
            for c in calls:
                if item["sample"] and item["sample"] in c.get("raw", ""):
                    m = re.search(r'"([\w.\-]+)"\s*:\s*"?' + re.escape(item["sample"]), c["raw"])
                    if m:
                        item["api_name"] = m.group(1)
                        item["api_type"] = c["request_fields"].get(m.group(1), "")
                        break
        shot = self.artifacts / f"page-{int(time.time() * 1000)}.png"
        try:
            masks = [page.locator("input[type=password]"), page.locator("input[autocomplete=one-time-code]")]
            page.screenshot(path=str(shot), full_page=True, mask=masks)
        except Exception:  # noqa: BLE001
            shot = None
        title = info.get("title") or urlparse(page.url).path.strip("/").split("/")[-1] or "Home"
        if re.search(r"\s[|\u2013\u2014-]\s", title):
            title = re.split(r"\s+[|\u2013\u2014-]\s+", title)[0].strip() or title  # drop the site name suffix
        return {"name": title, "url": start_url, "elements": elements, "network": calls[:50], "screenshot": str(shot) if shot else "", "page_text": mask(info.get("text", ""))[:1500], "meta": info.get("meta") or {}, "title": info.get("title", "")}

    def _save(self, pages: list[dict], profile: dict) -> list[PageObject]:
        prof = profile or {"tool": "playwright", "language": "typescript", "runner": "playwright-test", "build_tool": "npm"}
        if not self.ai.is_offline("exploration") and pages:
            meta = [{"page": p["name"], "url": p["url"], "elements": [{k: e.get(k) for k in ("name", "label", "kind", "data_type")} for e in p["elements"]]} for p in pages]
            try:
                better = self.ai.complete_json(
                    "exploration",
                    "You name page objects and UI elements for test automation. Use short, clear business names.",
                    "Rename each page and element. Keep the order. Return JSON array of {page, page_name, elements: [name]}.\n" + json.dumps(meta)[:100000],
                    offline=lambda: None,
                )
                for p, b in zip(pages, better or []):
                    p["name"] = b.get("page_name") or p["name"]
                    for e, n in zip(p["elements"], b.get("elements", [])):
                        if isinstance(n, str) and n.strip():
                            e["name"] = camel(n)
            except Exception as exc:  # noqa: BLE001
                self.ai.warnings.append(f"AI naming skipped: {exc}")
        saved = []
        names_seen: dict[str, int] = {}
        for p in pages:
            base = p["name"]
            names_seen[base] = names_seen.get(base, 0) + 1
            if names_seen[base] > 1:
                p["name"] = f"{base} {names_seen[base]}"
            gen = page_object(p["name"], p["url"], p["elements"], prof, setup=p.get("setup"))
            unique_count = sum(1 for e in p["elements"] if e["locator"].get("unique", True))
            existing = self.db.scalar(select(PageObject).where(PageObject.project_id == self.project.id, PageObject.url == p["url"]))
            po = existing or PageObject(project_id=self.project.id, name=p["name"], url=p["url"])
            po.name, po.elements, po.network, po.path, po.code = p["name"], p["elements"], p["network"], gen.path, gen.code
            po.checks = {"total": len(p["elements"]), "unique": unique_count, "screenshot": p.get("screenshot", ""), "page_text": p.get("page_text", ""), "meta": p.get("meta", {}), "title": p.get("title", ""), "setup": p.get("setup") or [], "journey_end": bool(p.get("journey_end"))}
            self.db.add(po)
            saved.append(po)
        self.db.flush()
        return saved


def regenerate(db: Session, project: Project, profile: dict) -> int:
    n = 0
    for po in db.scalars(select(PageObject).where(PageObject.project_id == project.id)):
        gen = page_object(po.name, po.url, po.elements, profile, setup=(po.checks or {}).get("setup"))
        po.path, po.code = gen.path, gen.code
        n += 1
    db.flush()
    return n
