"""Acme Motor Quote: a small demo insurance web app and API for trying AutoQA Studio end to end.

Run: uvicorn app:app --port 8001   (from this folder)
Demo login: demo / demo-pass-123. Set DEMO_TOTP_SECRET to add an OTP step.
"""

import os
import secrets
import sys
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

sys.path.insert(0, str(Path(__file__).parent))
from clients.abc_insurance.products.motor.rating import ValidationError, calculate_premium  # noqa: E402

app = FastAPI(title="Acme Motor Quote (demo)")
SESSIONS: dict[str, dict] = {}
USER, PASSWORD = os.environ.get("DEMO_USER", "demo"), os.environ.get("DEMO_PASSWORD", "demo-pass-123")
TOTP = os.environ.get("DEMO_TOTP_SECRET", "")
WEB = Path(__file__).parent / "web"


def page(name: str) -> HTMLResponse:
    return HTMLResponse((WEB / name).read_text(encoding="utf-8"))


def session(request: Request) -> dict | None:
    return SESSIONS.get(request.cookies.get("sid", ""))


@app.get("/")
def home(request: Request):
    s = session(request)
    if not s or not s.get("verified"):
        return RedirectResponse("/login")
    return page("quote.html")


@app.get("/login")
def login_page():
    return page("login.html")


@app.post("/login")
def login(username: str = Form(...), password: str = Form(...)):
    if username != USER or password != PASSWORD:
        return HTMLResponse((WEB / "login.html").read_text().replace("<!--error-->", '<p role="alert" class="error">Invalid username or password</p>'), status_code=401)
    sid = secrets.token_urlsafe(16)
    SESSIONS[sid] = {"user": username, "verified": not TOTP}
    resp = RedirectResponse("/otp" if TOTP else "/", status_code=303)
    resp.set_cookie("sid", sid, httponly=True)
    return resp


@app.get("/otp")
def otp_page():
    return page("otp.html")


@app.post("/otp")
def otp(request: Request, code: str = Form(...)):
    import pyotp

    s = session(request)
    if not s:
        return RedirectResponse("/login", status_code=303)
    if not pyotp.TOTP(TOTP).verify(code, valid_window=1):
        return HTMLResponse((WEB / "otp.html").read_text().replace("<!--error-->", '<p role="alert" class="error">Invalid code</p>'), status_code=401)
    s["verified"] = True
    return RedirectResponse("/", status_code=303)


@app.get("/about")
def about():
    return page("about.html")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/quote")
async def quote(request: Request):
    s = session(request)
    auth = request.headers.get("authorization", "")
    if not (s and s.get("verified")) and auth != f"Bearer {os.environ.get('DEMO_API_TOKEN', 'demo-api-token')}":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    body = await request.json()
    try:
        result = calculate_premium(int(body.get("driverAge")), float(body.get("vehicleValue")), body.get("coverType"), int(body.get("ncdYears")))
    except (TypeError, ValueError, ValidationError) as exc:
        return JSONResponse({"error": str(exc) or "Invalid input"}, status_code=400)
    return {"quoteId": secrets.token_hex(4), "premium": result}
