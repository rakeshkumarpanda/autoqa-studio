"""API test generation from a Postman collection (plan 7.9.2).

Every ``{{variable}}`` becomes an environment variable lookup ``PM_<NAME>``.
Non-secret values from the Postman environment become defaults. Secret
values are never written into code.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict

from ..ingestion.postman import VAR
from .codegen import GenFile, java_dir, java_pkg, test_dir
from .naming import camel, comment_safe, java_str, js_str, pascal, py_str, snake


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


def _expr(s: str, lang: str, defaults: dict, secrets: set) -> str:
    pieces = []
    for is_var, v in _parts(s):
        if not is_var:
            pieces.append({"py": py_str, "java": java_str}.get(lang, js_str)(v))
            continue
        d = "" if v in secrets else str(defaults.get(v, ""))
        if lang == "py":
            pieces.append(f"os.environ.get({py_str(env_var(v))}, {py_str(d)})")
        elif lang == "java":
            pieces.append(f"env({java_str(env_var(v))}, {java_str(d)})")
        elif lang == "cy":
            pieces.append(f"(Cypress.env({js_str(env_var(v))}) ?? {js_str(d)})")
        else:
            pieces.append(f"(process.env.{env_var(v)} ?? {js_str(d)})")
    return " + ".join(pieces)


def _body(r: dict) -> str | None:
    if r["body"] is None or r["body"] == "":
        return None
    if isinstance(r["body"], dict):
        return json.dumps(r["body"])
    return str(r["body"])


def _is_json(r: dict) -> bool:
    b = _body(r)
    if b is None:
        return False
    try:
        json.loads(VAR.sub("0", b))
        return True
    except ValueError:
        return False


def api_tests(collection: dict, environment: dict | None, profile: dict) -> list[GenFile]:
    env = environment or {"values": {}, "secrets": []}
    defaults = {**collection.get("variables", {}), **env.get("values", {})}
    secrets = set(env.get("secrets", []))
    lib = profile.get("api_library") or ("playwright-request" if profile.get("tool") == "playwright" else "")
    lang = profile.get("language", "typescript")
    tool = profile.get("tool")
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in collection["requests"]:
        groups[r["folder"]].append(r)
    files: list[GenFile] = []
    used = sorted({v for r in collection["requests"] for v in VAR.findall(json.dumps(r))})
    files.append(GenFile("api.env.example", "# Postman variables. Secret values must come from your secret store.\n" + "\n".join(f"{env_var(v)}={'' if v in secrets else defaults.get(v, '')}" for v in used) + "\n"))
    for folder, reqs in groups.items():
        name = pascal(folder, "Api")
        if lib == "playwright-request" and lang in ("typescript", "javascript") or lib == "cy-request":
            cy = lib == "cy-request"
            blocks = []
            for r in reqs:
                url = _expr(r["url"], "cy" if cy else "js", defaults, secrets)
                hdr = "{ " + ", ".join(f"{js_str(k)}: {_expr(v, 'cy' if cy else 'js', defaults, secrets)}" for k, v in r["headers"].items()) + " }"
                body = _body(r)
                data = (f"JSON.parse({_expr(body, 'cy' if cy else 'js', defaults, secrets)})" if _is_json(r) else _expr(body, "cy" if cy else "js", defaults, secrets)) if body else "undefined"
                st = r["expect"]["status"]
                if cy:
                    lines = [f"    cy.request({{ method: {js_str(r['method'])}, url: {url}, headers: {hdr}, body: {data}, failOnStatusCode: false }}).then((res) => {{"]
                    lines.append(f"      expect(res.status).to.eq({st});" if st else "      expect(res.status).to.be.within(200, 299);")
                    for k in r["expect"]["json_keys"]:
                        lines.append(f"      expect(res.body).to.have.property({js_str(k)});")
                    if r["expect"]["max_ms"]:
                        lines.append(f"      expect(res.duration).to.be.below({r['expect']['max_ms']});")
                    lines.append("    });")
                    blocks.append(f"  it({js_str(r['method'] + ' ' + r['name'])}, () => {{\n" + "\n".join(lines) + "\n  });")
                else:
                    lines = [f"    const started = Date.now();", f"    const res = await request.fetch({url}, {{ method: {js_str(r['method'])}, headers: {hdr}, data: {data} }});"]
                    lines.append(f"    expect(res.status()).toBe({st});" if st else "    expect(res.ok()).toBeTruthy();")
                    if r["expect"]["json_keys"]:
                        lines.append("    const json = await res.json();")
                        for k in r["expect"]["json_keys"]:
                            lines.append(f"    expect(json).toHaveProperty({js_str(k)});")
                    lines.append(f"    expect(Date.now() - started).toBeLessThan({r['expect']['max_ms'] or 2000});")
                    blocks.append(f"  test({js_str(r['method'] + ' ' + r['name'])}, async ({{ request }}) => {{\n" + "\n".join(lines) + "\n  });")
                if r["auth"] or any(re.search(r"(?i)authorization|api-?key|token", k) for k in r["headers"]):
                    noauth = "{ " + ", ".join(f"{js_str(k)}: {_expr(v, 'cy' if cy else 'js', defaults, secrets)}" for k, v in r["headers"].items() if not re.search(r"(?i)authorization|api-?key|token|cookie", k)) + " }"
                    if cy:
                        blocks.append(f"  it({js_str(r['method'] + ' ' + r['name'] + ' without credentials is refused')}, () => {{\n    cy.request({{ method: {js_str(r['method'])}, url: {url}, headers: {noauth}, body: {data}, failOnStatusCode: false }}).its('status').should('be.oneOf', [401, 403]);\n  }});")
                    else:
                        blocks.append(f"  test({js_str(r['method'] + ' ' + r['name'] + ' without credentials is refused')}, async ({{ request }}) => {{\n    const res = await request.fetch({url}, {{ method: {js_str(r['method'])}, headers: {noauth}, data: {data} }});\n    expect([401, 403]).toContain(res.status());\n  }});")
            if cy:
                code = f"describe({js_str(folder)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
                path = f"cypress/e2e/api/{snake(folder).replace('_', '-')}.cy.{'ts' if lang == 'typescript' else 'js'}"
            else:
                head = "import { test, expect } from '@playwright/test';" if lang == "typescript" else "const { test, expect } = require('@playwright/test');"
                code = f"{head}\n\ntest.describe({js_str(folder)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
                path = f"{test_dir(profile)}/api/{snake(folder).replace('_', '-')}.spec.{'ts' if lang == 'typescript' else 'js'}"
            files.append(GenFile(path, code, "api"))
        elif lang == "python":
            blocks = []
            pw = lib == "playwright-request"
            client = "httpx" if lib == "httpx" else "requests"
            for r in reqs:
                url = _expr(r["url"], "py", defaults, secrets)
                hdr = "{" + ", ".join(f"{py_str(k)}: {_expr(v, 'py', defaults, secrets)}" for k, v in r["headers"].items()) + "}"
                body = _body(r)
                kw = ""
                if body:
                    kw = f", {'json' if _is_json(r) else 'data'}=" + (f"json.loads({_expr(body, 'py', defaults, secrets)})" if _is_json(r) else _expr(body, "py", defaults, secrets))
                    if pw:
                        kw = kw.replace(", json=", ", data=").replace(", data=", ", data=")
                st = r["expect"]["status"]
                lines = ["    started = time.time()"]
                if pw:
                    lines.append(f"    res = api.fetch({url}, method={py_str(r['method'])}, headers={hdr}{kw})")
                    status, js = "res.status", "res.json()"
                else:
                    lines.append(f"    res = {client}.request({py_str(r['method'])}, {url}, headers={hdr}{kw}, timeout=60)")
                    status, js = "res.status_code", "res.json()"
                lines.append(f"    assert {status} == {st}, {status}" if st else f"    assert 200 <= {status} < 300, {status}")
                if r["expect"]["json_keys"]:
                    lines.append(f"    body = {js}")
                    for k in r["expect"]["json_keys"]:
                        lines.append(f"    assert {py_str(k)} in body")
                lines.append(f"    assert (time.time() - started) * 1000 < {r['expect']['max_ms'] or 2000}")
                sig = "(api)" if pw else "()"
                blocks.append(f"def test_{snake(r['method'] + ' ' + r['name'])[:80]}{sig} -> None:\n    \"\"\"{comment_safe(r['folder'] + ' / ' + r['name'])}\"\"\"\n" + "\n".join(lines))
            head = "import json\nimport os\nimport time\n\nimport pytest\n"
            if pw:
                head += "from playwright.sync_api import Playwright\n\n\n@pytest.fixture\ndef api(playwright: Playwright):\n    ctx = playwright.request.new_context()\n    yield ctx\n    ctx.dispose()\n"
            else:
                head += f"import {client}\n"
            files.append(GenFile(f"tests/api/test_{snake(folder)}.py", head + "\n\n" + "\n\n\n".join(blocks) + "\n", "api"))
        elif lang == "java":
            pkg = java_pkg(profile)
            junit = profile.get("runner") == "junit5"
            ann = "@Test" if junit else "@Test"
            methods = []
            for r in reqs:
                url = _expr(r["url"], "java", defaults, secrets)
                body = _body(r)
                st = r["expect"]["status"]
                mname = camel(r["method"] + " " + r["name"])[:80]
                if lib == "rest-assured":
                    chain = ["given()"]
                    for k, v in r["headers"].items():
                        chain.append(f".header({java_str(k)}, {_expr(v, 'java', defaults, secrets)})")
                    if body:
                        chain.append(f".body({_expr(body, 'java', defaults, secrets)})")
                    chain.append(f".when().request({java_str(r['method'])}, {url})")
                    chain.append(f".then().statusCode({st})" if st else ".then().statusCode(allOf(greaterThanOrEqualTo(200), lessThan(300)))")
                    for k in r["expect"]["json_keys"]:
                        chain.append(f".body(\"$\", hasKey({java_str(k)}))")
                    chain.append(f".time(lessThan({r['expect']['max_ms'] or 2000}L));")
                    methods.append(f"    {ann}\n    public void {mname}() {{\n        " + "\n            ".join(chain) + "\n    }")
                elif lib == "playwright-request":
                    opts = "RequestOptions.create().setMethod(" + java_str(r["method"]) + ")" + "".join(f".setHeader({java_str(k)}, {_expr(v, 'java', defaults, secrets)})" for k, v in r["headers"].items()) + (f".setData({_expr(body, 'java', defaults, secrets)})" if body else "")
                    check = f"assertEquals({st}, res.status());" if st else "assertTrue(res.ok(), \"Expected 2xx\");"
                    methods.append(f"    {ann}\n    public void {mname}() {{\n        APIResponse res = api.fetch({url}, {opts});\n        {check}\n" + "".join(f"        assertTrue(res.text().contains({java_str(chr(34) + k + chr(34))}));\n" for k in r["expect"]["json_keys"]) + "    }")
                else:  # java http client
                    pub = f"HttpRequest.BodyPublishers.ofString({_expr(body, 'java', defaults, secrets)})" if body else "HttpRequest.BodyPublishers.noBody()"
                    hdrs = "".join(f".header({java_str(k)}, {_expr(v, 'java', defaults, secrets)})" for k, v in r["headers"].items() if k.lower() not in ("host", "content-length", "connection"))
                    check = f"assertEquals({st}, res.statusCode());" if st else "assertTrue(res.statusCode() >= 200 && res.statusCode() < 300, \"Expected 2xx\");"
                    methods.append(f"    {ann}\n    public void {mname}() throws Exception {{\n        long started = System.currentTimeMillis();\n        HttpResponse<String> res = http.send(HttpRequest.newBuilder(URI.create({url})){hdrs}.method({java_str(r['method'])}, {pub}).build(), HttpResponse.BodyHandlers.ofString());\n        {check}\n" + "".join(f"        assertTrue(res.body().contains({java_str(chr(34) + k + chr(34))}));\n" for k in r["expect"]["json_keys"]) + f"        assertTrue(System.currentTimeMillis() - started < {r['expect']['max_ms'] or 2000});\n    }}")
            if junit:
                asserts = "import static org.junit.jupiter.api.Assertions.*;\nimport org.junit.jupiter.api.*;\n"
            else:
                asserts = "import static org.testng.Assert.*;\nimport org.testng.annotations.*;\n"
            if lib == "rest-assured":
                imports = "import static io.restassured.RestAssured.given;\nimport static org.hamcrest.Matchers.*;\n" + asserts
                fields = ""
            elif lib == "playwright-request":
                imports = "import com.microsoft.playwright.*;\nimport com.microsoft.playwright.options.RequestOptions;\n" + asserts
                before = "@BeforeEach" if junit else "@BeforeMethod"
                after = "@AfterEach" if junit else "@AfterMethod(alwaysRun = true)"
                fields = f"    private Playwright playwright;\n    private APIRequestContext api;\n\n    {before}\n    public void setUpApi() {{\n        playwright = Playwright.create();\n        api = playwright.request().newContext();\n    }}\n\n    {after}\n    public void tearDownApi() {{\n        api.dispose();\n        playwright.close();\n    }}\n\n"
            else:
                imports = "import java.net.URI;\nimport java.net.http.HttpClient;\nimport java.net.http.HttpRequest;\nimport java.net.http.HttpResponse;\n" + asserts
                fields = "    private final HttpClient http = HttpClient.newHttpClient();\n\n"
            if not junit:
                imports = imports.replace("assertEquals(", "assertEquals(")
            helper = "    private static String env(String name, String fallback) {\n        String v = System.getenv(name);\n        return v == null || v.isEmpty() ? fallback : v;\n    }\n\n"
            code = f"package {pkg}.api;\n\n{imports}\n/** {comment_safe(folder)}: generated from the Postman collection by AutoQA Studio. */\npublic class {name}ApiTest {{\n{fields}{helper}" + "\n\n".join(methods) + "\n}\n"
            if not junit:
                # TestNG assertEquals takes (actual, expected).
                code = re.sub(r"assertEquals\((\d+), ([^;]+)\);", r"assertEquals(\2, \1);", code)
            files.append(GenFile(f"{java_dir(profile, 'api')}/{name}ApiTest.java", code, "api"))
        else:  # axios or supertest with mocha or jest, or playwright-request fallback for ts/js
            ts = lang == "typescript"
            blocks = []
            for r in reqs:
                url = _expr(r["url"], "js", defaults, secrets)
                hdr = "{ " + ", ".join(f"{js_str(k)}: {_expr(v, 'js', defaults, secrets)}" for k, v in r["headers"].items()) + " }"
                body = _body(r)
                data = (f"JSON.parse({_expr(body, 'js', defaults, secrets)})" if _is_json(r) else _expr(body, "js", defaults, secrets)) if body else "undefined"
                st = r["expect"]["status"]
                lines = ["    const started = Date.now();", f"    const res = await axios.request({{ method: {js_str(r['method'])}, url: {url}, headers: {hdr}, data: {data}, validateStatus: () => true }});"]
                lines.append(f"    assert.strictEqual(res.status, {st});" if st else "    assert.ok(res.status >= 200 && res.status < 300, 'Expected 2xx, got ' + res.status);")
                for k in r["expect"]["json_keys"]:
                    lines.append(f"    assert.ok({js_str(k)} in res.data);")
                lines.append(f"    assert.ok(Date.now() - started < {r['expect']['max_ms'] or 2000});")
                blocks.append(f"  it({js_str(r['method'] + ' ' + r['name'])}, async () => {{\n" + "\n".join(lines) + "\n  });")
            head = ("import assert from 'node:assert';\nimport axios from 'axios';" if ts else "const assert = require('node:assert');\nconst axios = require('axios');")
            if lib == "supertest":
                head += "\n// SuperTest is installed for in-process servers. These tests target a deployed test environment, so they use axios."
            code = f"{head}\n\ndescribe({js_str(folder)}, () => {{\n" + "\n\n".join(blocks) + "\n});\n"
            suffix = "test" if profile.get("runner") == "jest" else "spec"
            files.append(GenFile(f"tests/api/{snake(folder).replace('_', '-')}.{suffix}.{'ts' if ts else 'js'}", code, "api"))
    _ = tool
    return files
