"""AutoQA Studio API server.

Run with: uvicorn specpilot.main:app --host 0.0.0.0 --port 8000
The built web app (frontend/dist) is served from the same port.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .db import SessionLocal, init_db
from .security import mask

logging.basicConfig(level=os.environ.get("SPECPILOT_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("specpilot")


class MaskingFilter(logging.Filter):
    """Mask credentials and personal data in every log line (plan 11.3)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask(record.msg)
        return True


for h in logging.getLogger().handlers:
    h.addFilter(MaskingFilter())

app = FastAPI(title="AutoQA Studio", version=__version__, description="AI end-to-end QA workflow platform")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("SPECPILOT_CORS", "http://localhost:5173").split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup() -> None:
    init_db()
    from .ai.layer import AILayer

    from .upgrade import recover_interrupted

    with SessionLocal() as db:
        recover_interrupted(db)
        AILayer(db)._default_connection()
        db.commit()

    def refresher():
        from .routers.ai import refresh_stale_catalogs

        while True:
            time.sleep(3600)
            try:
                with SessionLocal() as db:
                    refresh_stale_catalogs(db)
            except Exception:  # noqa: BLE001
                log.exception("Catalog refresh failed")

    threading.Thread(target=refresher, daemon=True, name="catalog-refresh").start()


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(PermissionError)
async def permission_error(_: Request, exc: PermissionError):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


from .routers import ai, automation, framework_builder, projects, vcs, workflow  # noqa: E402

app.include_router(projects.router)
app.include_router(ai.router)
app.include_router(vcs.router)
app.include_router(workflow.router)
app.include_router(automation.router)
app.include_router(framework_builder.router)

_dist = Path(os.environ.get("SPECPILOT_WEB_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        target = _dist / path
        if path and target.is_file() and _dist in target.resolve().parents:
            return FileResponse(target)
        return FileResponse(_dist / "index.html")
