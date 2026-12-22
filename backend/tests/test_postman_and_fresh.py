"""Postman sign-in, values passed between requests, and data that is new on every run."""

import base64
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlparse

import pytest

from specpilot.framework_builder.project import adapt, prepare_profile
from specpilot.generators.api import api_tests, env_var
from specpilot.generators.codegen import test_file as make_test_file
from specpilot.ingestion.postman import load_collection

TOKENS: set[str] = set()
ORDERS: dict[str, dict] = {}
EMAILS: list[str] = []


class Shop(BaseHTTPRequestHandler):
    """A small API that needs a sign-in, refuses a repeated email and keeps orders until they are deleted."""

    def log_message(self, *_):
        pass

    def answer(self, status, body, headers=()):
        data = json.dumps(body).encode()
        self.send_response(status)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(data))), *headers):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        path, auth = urlparse(self.path).path, self.headers.get("Authorization", "")
        if path == "/login":
            if dict(parse_qsl(raw)) == {"username": "qa user&1", "password": "p@ss=1&2"}:
                token = uuid.uuid4().hex
                TOKENS.add(token)
                return self.answer(200, {"data": {"items": [{"access_token": token}]}})
            return self.answer(401, {})
        if path == "/basic":
            return self.answer(200 if auth == "Basic " + base64.b64encode(b"bob:s3cr:et").decode() else 401, {})
        if path == "/key":
            return self.answer(200 if self.headers.get("X-Api-Key") == "KEY-123456" else 403, {})
        if not (auth.startswith("Bearer ") and auth[7:] in TOKENS):
            return self.answer(401, {})
        if path == "/logout":
            TOKENS.discard(auth[7:])
            return self.answer(200, {})
        if path == "/users":
            email = json.loads(raw)["email"]
            ok = "@" in email and "{{" not in email and email not in EMAILS
            EMAILS.append(email)
            return self.answer(201 if ok else 409, {})
        if path == "/orders":
            key = uuid.uuid4().hex
            ORDERS[key] = json.loads(raw)
            return self.answer(201, {"id": key}, [("X-Trace", "t" + key)])
        key = path.rsplit("/", 1)[-1]
        if key not in ORDERS:
            return self.answer(404, {})
        if self.command == "DELETE":
            del ORDERS[key]
            return self.answer(200, {})
        return self.answer(200 if self.headers.get("X-Trace") == "t" + key else 400, {"id": key})

    do_GET = do_POST = do_DELETE = handle_any


def script(kind, *lines):
    return {"listen": kind, "script": {"exec": list(lines)}}


def request(name, method, path, *events, **extra):
    return {"name": name, "event": list(events), "request": {"method": method, "url": {"raw": "{{base}}" + path}, "header": [], **extra}}


def body(value):
    return {"mode": "raw", "raw": json.dumps(value), "options": {"raw": {"language": "json"}}}


@pytest.fixture
def collection(tmp_path):
    def build(base="http://shop.test"):
        data = {
            "info": {"name": "Shop"},
            "variable": [{"key": "base", "value": base}, {"key": "password", "value": "p@ss=1&2"}],
            "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}"}]},
            "item": [
                {"name": "Orders", "item": [
                    request("Get order", "GET", "/orders/{{orderId}}", script("test", "pm.response.to.have.status(200);"), header=[{"key": "X-Trace", "value": "{{trace}}"}]),
                    request("Create order", "POST", "/orders", script("test", "const j = pm.response.json(); pm.collectionVariables.set('orderId', j.id);",
                                                                       "pm.environment.set(\"trace\", pm.response.headers.get('X-Trace'));", "pm.response.to.have.status(201);"),
                            body=body({"note": "it's \"new\" {{$guid}}"})),
                    request("Delete order", "DELETE", "/orders/{{orderId}}", script("test", "pm.response.to.have.status(200);")),
                    request("Log out", "POST", "/logout", script("test", "pm.response.to.have.status(200);")),
                    request("Create user", "POST", "/users", script("prerequest", "pm.variables.set('newEmail', 'a' + Date.now() + '@x.com');"),
                            script("test", "pm.response.to.have.status(201);"), body=body({"email": "{{newEmail}}"})),
                ]},
                {"name": "Sign in", "item": [
                    request("Login", "POST", "/login", script("test", "const { data } = pm.response.json();", "pm.environment.set('token', data.items[0].access_token);", "pm.response.to.have.status(200);"),
                            auth={"type": "noauth"}, body={"mode": "urlencoded", "urlencoded": [{"key": "username", "value": "qa user&1"}, {"key": "password", "value": "{{password}}"}]}),
                    request("Basic", "GET", "/basic", auth={"type": "basic", "basic": [{"key": "username", "value": "bob"}, {"key": "password", "value": "s3cr:et"}]}),
                    request("Key", "GET", "/key", auth={"type": "apikey", "apikey": {"key": "X-Api-Key", "value": "KEY-123456"}}),
                ]},
            ],
        }
        path = tmp_path / "shop.json"
        path.write_text(json.dumps(data))
        return load_collection(path)
    return build


@pytest.mark.parametrize("library", ["requests", "httpx"])
def test_generated_api_tests_sign_in_pass_values_and_clean_up(collection, tmp_path, library):
    pytest.importorskip(library)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    coll = collection(f"http://127.0.0.1:{server.server_port}")
    for f in api_tests(coll, None, {"tool": "selenium", "language": "python", "api_library": library}):
        path = tmp_path / "out" / f.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f.code)
    env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1", **{env_var(k): v for k, v in coll["variables"].items() if v}}
    run = lambda: subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=tmp_path / "out", env=env, capture_output=True, text=True, timeout=120)  # noqa: E731
    first, second = run(), run()  # the same tests must pass again on the same data
    server.shutdown()
    assert first.returncode == 0, first.stdout[-3000:]
    assert second.returncode == 0, second.stdout[-3000:]
    assert not ORDERS, "every order a test created is deleted again"


PROFILES = [("playwright", "typescript", ""), ("playwright", "javascript", ""), ("playwright", "python", ""), ("playwright", "java", ""), ("selenium", "typescript", "axios"),
            ("selenium", "python", "requests"), ("selenium", "java", "rest-assured"), ("selenium", "java", "java-httpclient"), ("cypress", "typescript", "cy-request")]


@pytest.mark.parametrize("tool,language,library", PROFILES)
def test_secrets_never_reach_the_code(collection, tool, language, library):
    code = "\n".join(f.code for f in api_tests(collection(), None, {"tool": tool, "language": language, "api_library": library}))
    assert not re.search(r"p@ss=1|s3cr:et|KEY-123456", code)
    assert "PM_PASSWORD" in code and "PM_AUTH_API_KEY" in code
    assert "{{" not in re.sub(r"\{\{\n|\{\{ ", "", code)


def test_an_unreadable_script_is_reported(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"info": {"name": "x"}, "item": [request("Sign", "GET", "/", script("prerequest", "pm.environment.set('signature', CryptoJS.HmacSHA256(a, b).toString());"))]}))
    assert any("PM_SIGNATURE" in n for n in load_collection(path)["notes"])


def field(name, label, data_type="text", sample="", kind="input", **extra):
    return {"name": name, "label": label, "kind": kind, "data_type": data_type, "sample": sample, "required": True, "locator": {"strategy": "id", "value": name}, **extra}


SIGN_UP = [field("email", "Email", "email", "specpilot.12221500@example.test"), field("user_name", "User name", sample="testuser"),
           field("first", "First name", sample="Test"), field("save", "Save", "button", kind="button")]
CASES = [{"key": "TC-1", "title": "Sign up submits with valid data", "test_type": "Positive", "steps": [], "expected": "", "test_data": ""},
         {"key": "TC-2", "title": "First name accepts letters", "test_type": "Positive", "steps": [], "expected": "", "test_data": "First name: Bob {{unique}}"}]


@pytest.mark.parametrize("tool,language,call,brings", [
    ("playwright", "typescript", "uniqueSuffix()", "import { uniqueSuffix }"), ("playwright", "python", "unique_suffix()", "import unique_suffix"),
    ("selenium", "java", "RandomUtils.uniqueSuffix()", "utils.RandomUtils;"), ("cypress", "javascript", "uniqueSuffix()", "import { uniqueSuffix }"),
    ("selenium", "javascript", "uniqueSuffix()", "const { uniqueSuffix } = require("),
])
def test_made_up_values_are_new_on_every_run(tool, language, call, brings):
    p = prepare_profile({"tool": tool, "language": language, "build_tool": {"java": "maven", "python": "pip"}.get(language, "npm"), "app_type": "web"})
    code = adapt(make_test_file("Sign up", CASES, {"name": "Sign up", "url": "http://x/signup", "elements": SIGN_UP}, p), p).code
    assert brings in code
    assert "12221500" not in code and "{{unique}}" not in code
    q = '"' if language == "java" else "'"
    assert f"{q}specpilot.{q} + {call} + {q}@example.test{q}" in code
    assert f"{q}testuser{q} + {call}" in code
    assert f"{q}Bob {q} + {call}" in code
    assert f"({q}Test{q})" in code, "a first name does not have to be unique"


def test_a_short_field_keeps_its_plain_value():
    short = [dict(f, maxlength="12") if f["name"] == "user_name" else f for f in SIGN_UP]
    code = make_test_file("Sign up", CASES, {"name": "Sign up", "url": "http://x/signup", "elements": short}, {"tool": "playwright", "language": "python"}).code
    assert "fill_user_name('testuser')" in code
