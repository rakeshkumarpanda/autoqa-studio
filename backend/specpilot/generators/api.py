"""API test generation from a Postman collection (plan 7.9.2).

Every ``{{variable}}`` becomes an environment variable lookup ``PM_<NAME>``.
Non-secret values from the Postman environment become defaults. Secret
values are never written into code.

A collection often passes values from one request to the next, for example the
token of a sign-in. Tests must be able to run alone and in any order, so a test
that needs such a value first sends the request that provides it.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict

from ..ingestion.postman import SENSITIVE, VAR
from .codegen import GenFile, java_dir, java_pkg, test_dir
from .naming import camel, comment_safe, java_str, js_str, pascal, py_str, snake

CREDENTIAL_HEADER = re.compile(r"(?i)authorization|api-?key|token|cookie")


def env_var(name: str) -> str:
    return "PM_" + re.sub(r"[^A-Za-z0-9]", "_", name).upper()


def _parts(s: str) -> list[tuple[bool, str]]:
    out, pos = [], 0
    for m in VAR.finditer(s):
        if m.start() > pos:
            out.append((False, s[pos : m.start()]))
        out.append((True, m.group(1)))
        pos = m.end()
    if pos < len(s):
        out.append((False, s[pos:]))
    return out or [(False, "")]


def _body(r: dict) -> str | None:
    if r["body"] is None or r["body"] == "" or r["body"] == {}:
        return None
    return json.dumps(r["body"]) if isinstance(r["body"], dict) else str(r["body"])


def _is_json(r: dict) -> bool:
    b = _body(r)
    if b is None or isinstance(r["body"], dict):
        return False
    try:
        json.loads(VAR.sub("0", b))
        return True
    except ValueError:
        return False


def _vars_of(r: dict, auth: bool = True) -> set[str]:
    headers = r["headers"] if auth else {k: v for k, v in r["headers"].items() if not CREDENTIAL_HEADER.search(k)}
    return set(VAR.findall(json.dumps([r["url"], headers, r["body"], r.get("basic") if auth else None])))


def _fresh_kind(name: str) -> str:
    n = name.lower()
    if "email" in n:
        return "email"
    if "guid" in n or "uuid" in n:
        return "guid"
    if "isotimestamp" in n:
        return "isoTimestamp"
    if "timestamp" in n:
        return "timestamp"
    return "number" if re.search(r"int|phone|digit|price|number", n) else "text"


class Plan:
    """What each request needs before it can be sent."""

    def __init__(self, collection: dict, environment: dict | None):
        env = environment or {"values": {}, "secrets": []}
        self.requests = collection["requests"]
        self.secrets = set(env.get("secrets", [])) | set(collection.get("secrets", []))
        self.defaults = {**collection.get("variables", {}), **{k: v for k, v in env.get("values", {}).items() if v not in ("", None)}}
        self.fresh = dict(collection.get("fresh", {}))
        self.providers: dict[str, list[int]] = defaultdict(list)
        for i, r in enumerate(self.requests):
            for c in r.get("captures", []):
                self.providers[c["name"]].append(i)
        self.captured = set(self.providers)

    def default(self, name: str) -> str:
        return "" if name in self.secrets or SENSITIVE.search(name) else str(self.defaults.get(name, ""))

    def _direct(self, i: int, auth: bool = True) -> list[int]:
        """The requests that provide values for request i: the closest one before it, or else the first one."""
        out = []
        for name in sorted(_vars_of(self.requests[i], auth) & self.captured):
            others = [p for p in self.providers[name] if p != i]
            before = [p for p in others if p < i]
            pick = before[-1] if before else (others[0] if others else None)
            if pick is not None and pick not in out:
                out.append(pick)
        return sorted(out)

    def needs(self, i: int, auth: bool = True) -> list[int]:
        """The same, without those that another one of them already sends."""
        out = self._direct(i, auth)
        covered = {x for p in out for x in self.all_needs(p, (i,))}
        return sorted(p for p in out if p not in covered)

    def all_needs(self, i: int, seen: tuple = ()) -> list[int]:
        out: list[int] = []
        for p in self._direct(i):
            if p in seen or p == i:
                continue  # two requests that need each other
            for x in [*self.all_needs(p, (*seen, i)), p]:
                if x not in out:
                    out.append(x)
        return out

    def once(self, i: int) -> bool:
        """A sign-in is sent once per file. Anything else, such as a new order, is made fresh for each test."""
        caps = self.requests[i].get("captures", [])
        return bool(caps) and all(re.search(r"(?i)token|auth|session|cookie|jwt|bearer|api_?key", c["name"]) for c in caps)


    def remover(self, i: int) -> int | None:
        """The DELETE request that removes what request i created, when the collection has one."""
        if self.once(i):
            return None
        mine = {c["name"] for c in self.requests[i].get("captures", [])}
        known = {i, *self.all_needs(i)}
        for d, r in enumerate(self.requests):
            if r["method"] == "DELETE" and mine & _vars_of(r) and all(p in known or self.once(p) for p in self._direct(d)):
                return d
        return None

    def removers(self, order: list[int]) -> list[tuple[str, int]]:
        """What to clean up after a test: the saved value that shows it exists, and the request that removes it. Newest first."""
        out = []
        for i in reversed(order):
            d = self.remover(i)
            if d is not None:
                used = _vars_of(self.requests[d])
                out.append((next(c["name"] for c in self.requests[i]["captures"] if c["name"] in used), d))
        return out

    def signs_out(self, i: int) -> list[str]:
        """Sign-in values that stop working after this request."""
        r = self.requests[i]
        if not re.search(r"(?i)log-?_?\s?out|sign-?_?\s?out|revoke", r["name"] + " " + r["url"]):
            return []
        return [c["name"] for p in sorted({p for v in self.providers.values() for p in v}) if self.once(p) for c in self.requests[p]["captures"]]


def _names(plan: "Plan", setup: list[int], make) -> dict[int, str]:
    out, taken = {}, {}
    for i in setup:
        name = make(plan.requests[i]["name"])
        taken[name] = taken.get(name, 0) + 1
        out[i] = f"{name}{taken[name]}" if taken[name] > 1 else name
    return out


# --------------------------------------------------------------------------- languages


class _Lang:
    """How one language writes a value."""

    quote = staticmethod(js_str)

    def __init__(self, plan: Plan):
        self.plan = plan
        self.used: set[str] = set()  # helpers this file needs

    def env(self, name: str, default: str) -> str:
        raise NotImplementedError

    def saved(self, name: str, fallback: str) -> str:
        raise NotImplementedError

    def fresh(self, kind: str) -> str:
        self.used.add("fresh")
        return f"fresh({self.quote(kind)})"

    def fresh_once(self, name: str, kind: str) -> str:
        raise NotImplementedError

    def var(self, name: str) -> str:
        if name.startswith("$"):
            return self.fresh(_fresh_kind(name[1:]))
        if name in self.plan.fresh:
            self.used.add("saved")
            return self.fresh_once(name, self.plan.fresh[name])
        look = self.env(name, self.plan.default(name))
        if name in self.plan.captured:
            self.used.add("saved")
            return self.saved(name, look)
        return look

    def text(self, s: str) -> str:
        return " + ".join(self.var(v) if is_var else self.quote(v) for is_var, v in _parts(s))

    def encode(self, expr: str) -> str:
        raise NotImplementedError

    def basic(self, user: str, password: str) -> str:
        raise NotImplementedError

    def form(self, fields: dict) -> str:
        pieces = []
        for i, (k, v) in enumerate(fields.items()):
            pieces.append(self.quote(("&" if i else "") + re.sub(r"[^\w.\-\[\]]", lambda m: "".join(f"%{b:02X}" for b in m.group(0).encode()), k) + "="))
            pieces.append(self.encode(self.text(str(v))))
        return " + ".join(pieces)

    def headers(self, r: dict, auth: bool = True) -> list[tuple[str, str]]:
        out = [(k, self.text(v)) for k, v in r["headers"].items() if auth or not CREDENTIAL_HEADER.search(k)]
        if auth and r.get("basic"):
            out.append(("Authorization", self.basic(self.text(r["basic"]["user"]), self.text(r["basic"]["password"]))))
        return out

    def body(self, r: dict) -> str | None:
        if _body(r) is None:
            return None
        return self.form(r["body"]) if isinstance(r["body"], dict) else self.text(_body(r))


class _Js(_Lang):
    def env(self, name, default):
        return f"(process.env.{env_var(name)} ?? {js_str(default)})"

    def saved(self, name, fallback):
        return f"(saved[{js_str(name)}] ?? {fallback})"

    def fresh_once(self, name, kind):
        return f"(saved[{js_str(name)}] ??= {self.fresh(kind)})"

    def encode(self, expr):
        return f"encodeURIComponent({expr})"

    def basic(self, user, password):
        return f"'Basic ' + Buffer.from({user} + ':' + {password}).toString('base64')"

    def headers_code(self, r, auth=True):
        return "{ " + ", ".join(f"{js_str(k)}: {v}" for k, v in self.headers(r, auth)) + " }" if self.headers(r, auth) else "{}"

    def data(self, r):
        b = self.body(r)
        return "undefined" if b is None else f"JSON.parse({b})" if _is_json(r) else b

    def path(self, root, path):
        return root + "".join(f"?.[{p if isinstance(p, int) else js_str(p)}]" for p in path)

    def helpers(self, ts: bool) -> str:
        out = ""
        if "saved" in self.used:
            out += "\n/** Values that one request returns and later requests use, for example a sign-in token. */\nconst saved" + (": Record<string, any>" if ts else "") + " = {};\n"
        if "fresh" in self.used:
            t = ": string" if ts else ""
            out += ("\n/** A new value on every call, so repeated runs never send the same email or name twice. */\n"
                    f"function fresh(kind{t}){t} {{\n  const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);\n"
                    "  if (kind === 'email') return `qa.${id}@example.test`;\n  if (kind === 'guid') return 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'.replace(/x/g, () => Math.floor(Math.random() * 16).toString(16));\n"
                    "  if (kind === 'timestamp') return String(Math.floor(Date.now() / 1000));\n  if (kind === 'isoTimestamp') return new Date().toISOString();\n"
                    "  if (kind === 'number') return String(Math.floor(Math.random() * 1000));\n  return `qa${id}`;\n}\n")
        return out


class _Cy(_Js):
    def env(self, name, default):
        return f"(Cypress.env({js_str(env_var(name))}) ?? {js_str(default)})"

    def basic(self, user, password):
        return f"'Basic ' + btoa({user} + ':' + {password})"


class _Py(_Lang):
    quote = staticmethod(py_str)

    def env(self, name, default):
        return f"os.environ.get({py_str(env_var(name))}, {py_str(default)})"

    def saved(self, name, fallback):
        return f"str(SAVED.get({py_str(name)}) or {fallback})"

    def fresh_once(self, name, kind):
        return f"SAVED.setdefault({py_str(name)}, {self.fresh(kind)})"

    def encode(self, expr):
        self.used.add("quote")
        return f"quote({expr}, safe='')"

    def basic(self, user, password):
        self.used.add("base64")
        return f"'Basic ' + base64.b64encode(({user} + ':' + {password}).encode()).decode()"

    def headers_code(self, r, auth=True):
        return "{" + ", ".join(f"{py_str(k)}: {v}" for k, v in self.headers(r, auth)) + "}"

    def helpers(self) -> str:
        out = ""
        if "saved" in self.used:
            out += "\n# Values that one request returns and later requests use, for example a sign-in token.\nSAVED: dict = {}\n"
        if "fresh" in self.used:
            out += ('\n\ndef fresh(kind: str) -> str:\n    """A new value on every call, so repeated runs never send the same email or name twice."""\n'
                    "    unique = uuid.uuid4()\n    values = {\n        'email': f'qa.{unique.hex[:12]}@example.test',\n        'guid': str(unique),\n        'timestamp': str(int(time.time())),\n"
                    "        'isoTimestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),\n        'number': str(unique.int % 1000),\n    }\n    return values.get(kind, f'qa{unique.hex[:12]}')\n")
        return out


class _Java(_Lang):
    quote = staticmethod(java_str)

    def env(self, name, default):
        return f"env({java_str(env_var(name))}, {java_str(default)})"

    def saved(self, name, fallback):
        return f"SAVED.get().getOrDefault({java_str(name)}, {fallback})"

    def fresh_once(self, name, kind):
        return f"SAVED.get().computeIfAbsent({java_str(name)}, k -> {self.fresh(kind)})"

    def encode(self, expr):
        return f"java.net.URLEncoder.encode({expr}, java.nio.charset.StandardCharsets.UTF_8)"

    def basic(self, user, password):
        return f"\"Basic \" + java.util.Base64.getEncoder().encodeToString(({user} + \":\" + {password}).getBytes(java.nio.charset.StandardCharsets.UTF_8))"

    def helpers(self) -> str:
        out = ""
        if "saved" in self.used:
            out += "    /** Values that one request returns and later requests use, for example a sign-in token. Each thread has its own. */\n    private static final ThreadLocal<java.util.Map<String, String>> SAVED = ThreadLocal.withInitial(java.util.HashMap::new);\n\n"
        out += "    private static String env(String name, String fallback) {\n        String v = System.getenv(name);\n        return v == null || v.isEmpty() ? fallback : v;\n    }\n\n"
        if "fresh" in self.used:
            out += ("    /** A new value on every call, so repeated runs never send the same email or name twice. */\n    private static String fresh(String kind) {\n        java.util.UUID id = java.util.UUID.randomUUID();\n"
                    "        String part = id.toString().replace(\"-\", \"\").substring(0, 12);\n        switch (kind) {\n            case \"email\": return \"qa.\" + part + \"@example.test\";\n            case \"guid\": return id.toString();\n"
                    "            case \"timestamp\": return String.valueOf(System.currentTimeMillis() / 1000);\n            case \"isoTimestamp\": return java.time.Instant.now().toString();\n"
                    "            case \"number\": return String.valueOf(Math.floorMod(id.hashCode(), 1000));\n            default: return \"qa\" + part;\n        }\n    }\n\n")
        if "readJson" in self.used:
            out += ("    /** Reads one value from a JSON answer by following the field names in order. */\n    private static String readJson(String body, String... names) {\n        int at = 0;\n        String value = null;\n"
                    "        for (String name : names) {\n            java.util.regex.Matcher m = java.util.regex.Pattern.compile(\"\\\"\" + java.util.regex.Pattern.quote(name) + \"\\\"\\\\s*:\\\\s*(?:\\\"((?:[^\\\"\\\\\\\\]|\\\\\\\\.)*)\\\"|([^,}\\\\]\\\\s]+))?\").matcher(body);\n"
                    "            if (!m.find(at)) return null;\n            at = m.end(0);\n            if (m.group(2) != null && (m.group(2).startsWith(\"{\") || m.group(2).startsWith(\"[\"))) at = m.start(2);\n            value = m.group(1) != null ? m.group(1) : m.group(2);\n        }\n        return value;\n    }\n\n")
        return out


# --------------------------------------------------------------------------- files


def _title(r: dict) -> str:
    return r["method"] + " " + r["name"]


def _guarded(r: dict) -> bool:
    """The request sends credentials, so the same request without them must be refused."""
    return bool(r["auth"]) or any(re.search(r"(?i)authorization|api-?key|token", k) for k in r["headers"])


def _setup_failed(r: dict) -> str:
    return f"Precondition not met: the setup request {r['name']} answered "


def _node_file(plan: Plan, folder: str, idx: list[int], L: _Js, lib: str, ts: bool) -> str:
    """Playwright, Cypress or axios tests for one folder. Returns the code after the imports."""
    kind = "pw" if lib == "playwright-request" else "cy" if lib == "cy-request" else "axios"
    setup = _setup_order(plan, idx)
    names = _names(plan, setup, lambda n: "prepare" + pascal(n, "Request"))
    arg = ("request: APIRequestContext" if ts else "request") if kind == "pw" else ""
    pass_arg = "request" if kind == "pw" else ""

    def options(r, auth=True):
        base = f"method: {js_str(r['method'])}, headers: {L.headers_code(r, auth)}"
        body = "" if L.body(r) is None else L.data(r)
        if kind == "pw":
            return f"await request.fetch({L.text(r['url'])}, {{ {base}{', data: ' + body if body else ''} }})"
        if kind == "cy":
            return f"cy.request({{ method: {js_str(r['method'])}, url: {L.text(r['url'])}, headers: {L.headers_code(r, auth)}{', body: ' + body if body else ''}, failOnStatusCode: false }})"
        return f"await axios.request({{ method: {js_str(r['method'])}, url: {L.text(r['url'])}, headers: {L.headers_code(r, auth)}{', data: ' + body if body else ''}, validateStatus: () => true }})"

    def renew(r, indent):
        """Values the request's own script makes new before each send."""
        if r.get("fresh"):
            L.used.add("saved")
        return [f"{indent}saved[{js_str(n)}] = {L.fresh(k)};" for n, k in (r.get("fresh") or {}).items()]

    def save(r, indent, name="body"):
        lines = []
        if kind == "pw" and any("path" in c for c in r["captures"]) and name == "body":
            lines.append(f"{indent}const body = await res.json();")
        root = {"pw": name, "cy": "(res.body" + (" as any)" if ts else ")"), "axios": "res.data"}[kind]
        for c in r["captures"]:
            L.used.add("saved")
            value = L.path(root, c["path"]) if "path" in c else (f"res.headers()[{js_str(c['header'].lower())}]" if kind == "pw" else f"res.headers[{js_str(c['header'].lower())}]")
            lines.append(f"{indent}saved[{js_str(c['name'])}] = {value};")
        return lines

    prepared = []
    for i in setup:
        r = plan.requests[i]
        first = [f"  if (saved[{js_str(r['captures'][0]['name'])}] !== undefined) return;"] if plan.once(i) else []
        calls = [f"  {'' if kind == 'cy' else 'await '}{names[p]}({pass_arg});" for p in plan.needs(i) if p in names and setup.index(p) < setup.index(i)]
        if kind == "cy":
            inner = [*renew(r, "    "), f"    {options(r)}.then((res) => {{", f"      if (res.status >= 400) throw new Error({js_str(_setup_failed(r))} + res.status);", *save(r, "      "), "    });"]
            if first:
                inner = [f"    if (saved[{js_str(r['captures'][0]['name'])}] !== undefined) return;", *inner]
            body = [*calls, "  cy.wrap(null, { log: false }).then(() => {", *inner, "  });"]
            head = f"function {names[i]}(){': void' if ts else ''} {{"
        else:
            status = "res.status()" if kind == "pw" else "res.status"
            body = [*first, *calls, *renew(r, "  "), f"  const res = {options(r)};", f"  if ({status} >= 400) throw new Error({js_str(_setup_failed(r))} + {status});", *save(r, "  ")]
            head = f"async function {names[i]}({arg}){': Promise<void>' if ts else ''} {{"
        prepared.append(f"/** Sends {comment_safe(r['name'])} first, because the tests below use {', '.join(c['name'] for c in r['captures'])} from its answer. */\n{head}\n" + "\n".join(body) + "\n}")

    blocks = []
    for i in idx:
        r = plan.requests[i]
        for auth in ([True, False] if _guarded(r) else [True]):
            title = js_str(_title(r) + ("" if auth else " without credentials is refused"))
            calls = [f"    {'' if kind == 'cy' else 'await '}{names[p]}({pass_arg});" for p in plan.needs(i, auth)]
            st, keys, limit = r["expect"]["status"], r["expect"]["json_keys"], r["expect"]["max_ms"]
            if kind == "cy":
                if auth:
                    lines = [f"    {options(r)}.then((res) => {{", f"      expect(res.status).to.eq({st});" if st else "      expect(res.status).to.be.within(200, 299);"]
                    lines += [f"      expect(res.body).to.have.property({js_str(k)});" for k in keys]
                    lines += [f"      expect(res.duration).to.be.below({limit});"] if limit else []
                    lines += save(r, "      ") if plan.remover(i) is not None else []
                    lines += [f"      delete saved[{js_str(n)}];" for n in plan.signs_out(i)]
                    lines.append("    });")
                else:
                    lines = [f"    {options(r, False)}.its('status').should('be.oneOf', [401, 403]);"]
                lines = [*renew(r, "    "), *lines]
                if calls or "saved[" in "\n".join(lines):
                    # The values are only known once the setup requests have answered.
                    lines = [*calls, "    cy.wrap(null, { log: false }).then(() => {", *["  " + ln for ln in lines], "    });"]
                blocks.append(f"  it({title}, () => {{\n" + "\n".join(lines) + "\n  });")
                continue
            if kind == "pw":
                lines = [*calls, *renew(r, "    "), *(["    const started = Date.now();"] if limit and auth else []), f"    const res = {options(r, auth)};", *([f"    delete saved[{js_str(n)}];" for n in plan.signs_out(i)] if auth else [])]
                if not auth:
                    lines.append("    expect([401, 403]).toContain(res.status());")
                else:
                    lines.append(f"    expect(res.status()).toBe({st});" if st else "    expect(res.ok()).toBeTruthy();")
                    if keys:
                        lines += ["    const json = await res.json();", *[f"    expect(json).toHaveProperty({js_str(k)});" for k in keys]]
                    lines += [f"    expect(Date.now() - started).toBeLessThan({limit});"] if limit else []
                    lines += save(r, "    ", "json" if keys else "body") if plan.remover(i) is not None else []
                blocks.append(f"  test({title}, async ({{ request }}) => {{\n" + "\n".join(lines) + "\n  });")
            else:
                lines = [*calls, *renew(r, "    "), *(["    const started = Date.now();"] if limit and auth else []), f"    const res = {options(r, auth)};", *([f"    delete saved[{js_str(n)}];" for n in plan.signs_out(i)] if auth else [])]
                if not auth:
                    lines.append("    assert.ok([401, 403].includes(res.status), 'Expected 401 or 403, got ' + res.status);")
                else:
                    lines.append(f"    assert.strictEqual(res.status, {st});" if st else "    assert.ok(res.status >= 200 && res.status < 300, 'Expected 2xx, got ' + res.status);")
                    lines += [f"    assert.ok({js_str(k)} in res.data);" for k in keys]
                    lines += [f"    assert.ok(Date.now() - started < {limit});"] if limit else []
                    lines += save(r, "    ") if plan.remover(i) is not None else []
                blocks.append(f"  it({title}, async () => {{\n" + "\n".join(lines) + "\n  });")
    clean = []
    for name, d in plan.removers(sorted({*setup, *[i for i in idx if plan.remover(i) is not None]})):
        L.used.add("saved")
        clean += [f"    if (saved[{js_str(name)}] !== undefined) {{", f"      {options(plan.requests[d])};", f"      delete saved[{js_str(name)}];", "    }"]
    if clean:
        head = {"pw": "  test.afterEach(async ({ request }) => {", "cy": "  afterEach(() => {", "axios": "  afterEach(async () => {"}[kind]
        if kind == "cy":
            clean = ["    cy.wrap(null, { log: false }).then(() => {", *["  " + c for c in clean], "    });"]
        blocks.insert(0, "  // Removes what the test created, so the next run starts clean.\n" + head + "\n" + "\n".join(clean) + "\n  });")
    block = "test.describe" if kind == "pw" else "describe"
    return L.helpers(ts) + ("\n" + "\n\n".join(prepared) + "\n" if prepared else "") + f"\n{block}({js_str(folder)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"


def _setup_order(plan: Plan, idx: list[int]) -> list[int]:
    out: list[int] = []
    for i in idx:
        for p in plan.all_needs(i):
            if p not in out:
                out.append(p)
    return out


def _python_file(plan: Plan, idx: list[int], lib: str) -> str:
    L = _Py(plan)
    pw = lib == "playwright-request"
    client = "httpx" if lib == "httpx" else "requests"
    setup = _setup_order(plan, idx)
    names = _names(plan, setup, lambda n: "prepare_" + snake(n, "request"))
    status = "res.status" if pw else "res.status_code"

    def send(r, auth=True):
        b = L.body(r)
        kw = ""
        if b is not None:
            as_json = _is_json(r)
            name = "data" if pw or not as_json else "json"
            if client == "httpx" and not pw and not as_json:
                name = "content"
            kw = f", {name}=" + (f"json.loads({b})" if as_json else b)
        if pw:
            return f"api.fetch({L.text(r['url'])}, method={py_str(r['method'])}, headers={L.headers_code(r, auth)}{kw})"
        return f"{client}.request({py_str(r['method'])}, {L.text(r['url'])}, headers={L.headers_code(r, auth)}{kw}, timeout=60)"

    def renew(r):
        if r.get("fresh"):
            L.used.add("saved")
        return [f"    SAVED[{py_str(n)}] = {L.fresh(k)}" for n, k in (r.get("fresh") or {}).items()]

    def save(r):
        return [f"    SAVED[{py_str(c['name'])}] = " + ("res.json()" + "".join(f"[{p if isinstance(p, int) else py_str(p)}]" for p in c["path"]) if "path" in c else f"res.headers.get({py_str(c['header'].lower() if pw else c['header'])})") for c in r["captures"]]

    prepared = []
    for i in setup:
        r = plan.requests[i]
        L.used.add("saved")
        lines = [f"    if SAVED.get({py_str(r['captures'][0]['name'])}):", "        return"] if plan.once(i) else []
        lines += [f"    {names[p]}({'api' if pw else ''})" for p in plan.needs(i) if p in names and setup.index(p) < setup.index(i)]
        lines += [*renew(r), f"    res = {send(r)}", f"    assert {status} < 400, f{py_str(_setup_failed(r).replace('{', '(').replace('}', ')') + '{' + status + '}')}"]
        lines += save(r)
        prepared.append(f"def {names[i]}({'api' if pw else ''}) -> None:\n    \"\"\"Send {comment_safe(r['name'])} first, because the tests below use {', '.join(c['name'] for c in r['captures'])} from its answer.\"\"\"\n" + "\n".join(lines))
    blocks, taken = [], {}
    for i in idx:
        r = plan.requests[i]
        for auth in ([True, False] if _guarded(r) else [True]):
            name = f"test_{snake(_title(r))[:80]}" + ("" if auth else "_without_credentials")
            taken[name] = taken.get(name, 0) + 1
            name += f"_{taken[name]}" if taken[name] > 1 else ""
            limit = r["expect"]["max_ms"] if auth else None
            lines = [f"    {names[p]}({'api' if pw else ''})" for p in plan.needs(i, auth)]
            lines += renew(r)
            lines += ["    started = time.time()"] if limit else []
            lines.append(f"    res = {send(r, auth)}")
            lines += [f"    SAVED.pop({py_str(n)}, None)" for n in plan.signs_out(i)] if auth else []
            st = r["expect"]["status"]
            if not auth:
                lines.append(f"    assert {status} in (401, 403), {status}")
            else:
                lines.append(f"    assert {status} == {st}, {status}" if st else f"    assert 200 <= {status} < 300, {status}")
                if r["expect"]["json_keys"]:
                    lines += ["    body = res.json()", *[f"    assert {py_str(k)} in body" for k in r["expect"]["json_keys"]]]
                lines += [f"    assert (time.time() - started) * 1000 < {limit}"] if limit else []
                lines += save(r) if plan.remover(i) is not None else []
            blocks.append(f"def {name}({'api' if pw else ''}) -> None:\n    \"\"\"{comment_safe(r['folder'] + ' / ' + r['name'])}{'' if auth else ': refused without credentials'}\"\"\"\n" + "\n".join(lines))
    clean = []
    for name, d in plan.removers(sorted({*setup, *[i for i in idx if plan.remover(i) is not None]})):
        L.used.add("saved")
        clean += [f"    if SAVED.get({py_str(name)}):", f"        {send(plan.requests[d])}", f"        SAVED.pop({py_str(name)})"]
    if clean:
        prepared.insert(0, f"@pytest.fixture(autouse=True)\ndef clean_up({'api' if pw else ''}):\n    \"\"\"Remove what the test created, so the next run starts clean.\"\"\"\n    yield\n" + "\n".join(clean))
    code = L.helpers() + "\n\n" + "\n\n\n".join(prepared + blocks) + "\n"
    head = "".join(f"import {m}\n" for m in ("base64", "json", "os", "time", "uuid") if re.search(rf"\b{m}\.", code))
    head += "from urllib.parse import quote\n" if "quote" in L.used else ""
    if pw:
        head += ("\nimport pytest\nfrom playwright.sync_api import Playwright\n\n\n@pytest.fixture\ndef api(playwright: Playwright):\n    ctx = playwright.request.new_context()\n    yield ctx\n    ctx.dispose()\n")
    else:
        head += f"\nimport {client}\n" if client == "httpx" else ""
        head += ("" if client == "httpx" else "\n") + ("import pytest\n" if clean else "") + ("import requests\n" if client == "requests" else "")
    return head + code


def _java_file(plan: Plan, folder: str, idx: list[int], lib: str, profile: dict) -> str:
    L = _Java(plan)
    pkg, junit = java_pkg(profile), profile.get("runner") == "junit5"
    setup = _setup_order(plan, idx)
    names = _names(plan, setup, lambda n: "prepare" + pascal(n, "Request"))
    raises = " throws Exception" if lib not in ("rest-assured", "playwright-request") else ""

    def send(r, auth=True):
        """Lines that leave the answer in res."""
        b, hdr = L.body(r), L.headers(r, auth)
        if lib == "rest-assured":
            chain = ["io.restassured.response.Response res = given()"]
            chain += [f".contentType({v})" if k.lower() == "content-type" else f".header({java_str(k)}, {v})" for k, v in hdr]
            chain += [f".body({b})"] if b is not None else []
            chain.append(f".when().request({java_str(r['method'])}, {L.text(r['url'])});")
            return ["\n            ".join(chain)]
        if lib == "playwright-request":
            opts = f"RequestOptions.create().setMethod({java_str(r['method'])})" + "".join(f".setHeader({java_str(k)}, {v})" for k, v in hdr) + (f".setData({b})" if b is not None else "")
            return [f"APIResponse res = api.get().fetch({L.text(r['url'])}, {opts});"]
        pub = f"HttpRequest.BodyPublishers.ofString({b})" if b is not None else "HttpRequest.BodyPublishers.noBody()"
        hdrs = "".join(f".header({java_str(k)}, {v})" for k, v in hdr if k.lower() not in ("host", "content-length", "connection"))
        return [f"HttpResponse<String> res = http.send(HttpRequest.newBuilder(URI.create({L.text(r['url'])})){hdrs}.method({java_str(r['method'])}, {pub}).build(), HttpResponse.BodyHandlers.ofString());"]

    status = {"rest-assured": "res.statusCode()", "playwright-request": "res.status()"}.get(lib, "res.statusCode()")
    body = {"rest-assured": "res.asString()", "playwright-request": "res.text()"}.get(lib, "res.body()")

    def equal(expected, actual):
        return f"assertEquals({expected}, {actual});" if junit else f"assertEquals({actual}, {expected});"

    def renew(r):
        if r.get("fresh"):
            L.used.add("saved")
        return [f"SAVED.get().put({java_str(n)}, {L.fresh(k)});" for n, k in (r.get("fresh") or {}).items()]

    def save(r):
        lines = []
        for n, c in enumerate(r["captures"], start=1):
            if "path" in c:
                L.used.add("readJson")
                value = f"readJson({body}, {', '.join(java_str(str(p)) for p in c['path'] if not isinstance(p, int)) or java_str(c['name'])})"
            elif lib == "rest-assured":
                value = f"res.getHeader({java_str(c['header'])})"
            elif lib == "playwright-request":
                value = f"res.headers().get({java_str(c['header'].lower())})"
            else:
                value = f"res.headers().firstValue({java_str(c['header'])}).orElse(null)"
            lines += [f"String value{n} = {value};", f"assertNotNull(value{n}, {java_str('Precondition not met: the setup request ' + r['name'] + ' did not return ' + c['name'])});", f"SAVED.get().put({java_str(c['name'])}, value{n});"]
        return lines

    prepared = []
    for i in setup:
        r = plan.requests[i]
        L.used.add("saved")
        lines = [f"if (SAVED.get().containsKey({java_str(r['captures'][0]['name'])})) return;"] if plan.once(i) else []
        lines += [f"{names[p]}();" for p in plan.needs(i) if p in names and setup.index(p) < setup.index(i)]
        lines += [*renew(r), *send(r), f"assertTrue({status} < 400, {java_str(_setup_failed(r))} + {status});"]
        lines += save(r)
        prepared.append(f"    /** Sends {comment_safe(r['name'])} first, because the tests below use {', '.join(c['name'] for c in r['captures'])} from its answer. */\n    private void {names[i]}(){raises} {{\n        " + "\n        ".join(lines) + "\n    }")
    methods, taken = [], {}
    for i in idx:
        r = plan.requests[i]
        for auth in ([True, False] if _guarded(r) else [True]):
            name = camel(_title(r))[:80] + ("" if auth else "WithoutCredentials")
            taken[name] = taken.get(name, 0) + 1
            name += str(taken[name]) if taken[name] > 1 else ""
            limit, st = (r["expect"]["max_ms"] if auth else None), r["expect"]["status"]
            lines = [f"{names[p]}();" for p in plan.needs(i, auth)]
            lines += renew(r)
            lines += ["long started = System.currentTimeMillis();"] if limit else []
            lines += send(r, auth)
            lines += [f"SAVED.get().remove({java_str(n)});" for n in plan.signs_out(i)] if auth else []
            if not auth:
                lines.append(f"assertTrue({status} == 401 || {status} == 403, \"Expected 401 or 403, got \" + {status});")
            else:
                lines.append(equal(st, status) if st else f"assertTrue({status} >= 200 && {status} < 300, \"Expected 2xx, got \" + {status});")
                lines += [f"assertTrue({body}.contains({java_str(chr(34) + k + chr(34))}), {java_str('The answer should have ' + k)});" for k in r["expect"]["json_keys"]]
                lines += [f"assertTrue(System.currentTimeMillis() - started < {limit}, \"Slower than {limit} ms\");"] if limit else []
                lines += save(r) if plan.remover(i) is not None else []
            methods.append(f"    @Test\n    public void {name}(){raises} {{\n        " + "\n        ".join(lines) + "\n    }")
    clean = []
    for name, d in plan.removers(sorted({*setup, *[i for i in idx if plan.remover(i) is not None]})):
        L.used.add("saved")
        clean += [f"if (SAVED.get().containsKey({java_str(name)})) {{", *["    " + ln.split(" res = ", 1)[1] for ln in send(plan.requests[d])], f"    SAVED.get().remove({java_str(name)});", "}"]
    before, after = ("@BeforeEach", "@AfterEach") if junit else ("@BeforeMethod", "@AfterMethod(alwaysRun = true)")
    if clean:
        methods.insert(0, f"    /** Removes what the test created, so the next run starts clean. */\n    {after}\n    public void cleanUp(){raises} {{\n        " + "\n        ".join(clean) + "\n    }" if lib != "playwright-request" else "")
    asserts = "import static org.junit.jupiter.api.Assertions.*;\nimport org.junit.jupiter.api.*;\n" if junit else "import static org.testng.Assert.*;\nimport org.testng.annotations.*;\n"
    fields = ""
    if lib == "rest-assured":
        imports = "import static io.restassured.RestAssured.given;\n" + asserts
    elif lib == "playwright-request":
        imports = "import com.microsoft.playwright.*;\nimport com.microsoft.playwright.options.RequestOptions;\n" + asserts
        tidy = ("try {\n            // Remove what the test created, so the next run starts clean.\n            " + "\n            ".join(clean) + "\n        } finally {\n            api.get().dispose();\n            playwright.get().close();\n        }") if clean else "api.get().dispose();\n        playwright.get().close();"
        fields = (f"    // Each thread has its own, because tests can run in parallel.\n    private final ThreadLocal<Playwright> playwright = new ThreadLocal<>();\n    private final ThreadLocal<APIRequestContext> api = new ThreadLocal<>();\n\n    {before}\n    public void setUpApi() {{\n        playwright.set(Playwright.create());\n        api.set(playwright.get().request().newContext());\n    }}\n\n"
                  f"    {after}\n    public void tearDownApi() {{\n        {tidy}\n    }}\n\n")
    else:
        imports = "import java.net.URI;\nimport java.net.http.HttpClient;\nimport java.net.http.HttpRequest;\nimport java.net.http.HttpResponse;\n" + asserts
        fields = "    private final HttpClient http = HttpClient.newHttpClient();\n\n"
    return (f"package {pkg}.api;\n\n{imports}\n/** {comment_safe(folder)}: generated from the Postman collection by AutoQA Studio. */\npublic class {pascal(folder, 'Api')}ApiTest {{\n"
            f"{fields}{L.helpers()}" + "\n\n".join(m for m in prepared + methods if m) + "\n}\n")


def api_tests(collection: dict, environment: dict | None, profile: dict) -> list[GenFile]:
    plan = Plan(collection, environment)
    lib = profile.get("api_library") or ("playwright-request" if profile.get("tool") == "playwright" else "")
    lang = profile.get("language", "typescript")
    ts = lang == "typescript"
    ext = "ts" if ts else "js"
    groups: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(plan.requests):
        groups[r["folder"]].append(i)
    used = sorted({v for r in plan.requests for v in _vars_of(r) if not v.startswith("$") and v not in plan.fresh})
    files = [GenFile("api.env.example", "# Postman variables. Secret values must come from your secret store.\n"
                     + "".join(f"{env_var(v)}={plan.default(v)}{'' if v not in plan.captured else '  # filled during the run from an earlier answer'}\n" for v in used))]
    for folder, idx in groups.items():
        slug = snake(folder).replace("_", "-")
        if lang == "java":
            files.append(GenFile(f"{java_dir(profile, 'api')}/{pascal(folder, 'Api')}ApiTest.java", _java_file(plan, folder, idx, lib, profile), "api"))
        elif lang == "python":
            files.append(GenFile(f"tests/api/test_{snake(folder)}.py", _python_file(plan, idx, lib), "api"))
        elif lib == "cy-request":
            files.append(GenFile(f"cypress/e2e/api/{slug}.cy.{ext}", _node_file(plan, folder, idx, _Cy(plan), lib, ts).lstrip("\n"), "api"))
        elif lib == "playwright-request":
            body = _node_file(plan, folder, idx, _Js(plan), lib, ts)
            types = "import type { APIRequestContext } from '@playwright/test';\n" if ts and "APIRequestContext" in body else ""
            head = f"import {{ test, expect }} from '@playwright/test';\n{types}" if ts else "const { test, expect } = require('@playwright/test');"
            files.append(GenFile(f"{test_dir(profile)}/api/{slug}.spec.{ext}", f"{head.rstrip()}\n{body}", "api"))
        else:  # axios or supertest with mocha or jest
            head = "import assert from 'node:assert';\nimport axios from 'axios';" if ts else "const assert = require('node:assert');\nconst axios = require('axios');"
            if lib == "supertest":
                head += "\n// SuperTest is installed for in-process servers. These tests target a deployed test environment, so they use axios."
            suffix = "test" if profile.get("runner") == "jest" else "spec"
            files.append(GenFile(f"tests/api/{slug}.{suffix}.{ext}", f"{head}\n{_node_file(plan, folder, idx, _Js(plan), lib, ts)}", "api"))
    return files
