"""Framework builder: a standalone section that creates a test automation framework, no project needed.

Standard mode builds the AutoQA standard framework for the chosen tool and language at once.
Custom mode runs as a job: the AI adapts the standard framework to the user's description,
every change is checked, and the standard framework is the safe fallback.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..config import settings
from ..db import session_scope
from ..framework_builder import OPTIONS, BuildOptions, build
from ..framework_builder.builder import stack_label
from ..framework_builder.custom import MAX_INSTRUCTIONS, build_custom
from ..jobs import submit

router = APIRouter(prefix="/api/framework-builder", tags=["framework-builder"])


class BuildIn(BaseModel):
    tool: str = "playwright"
    language: str = "typescript"
    build_tool: str = ""
    project_name: str = "ui-automation"
    base_url: str = "https://example.com/"
    browser: str = ""
    ci: list[str] = Field(default_factory=lambda: ["github", "gitlab"])
    java_package: str = "com.company.automation"
    pages_job: bool = False


class CustomIn(BuildIn):
    instructions: str = Field(default="", max_length=MAX_INSTRUCTIONS)
    confirmed: bool = False


def _options(body: BuildIn) -> BuildOptions:
    data = body.model_dump(exclude={"instructions", "confirmed"})
    try:
        return BuildOptions(**data).normalised()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _builds_dir() -> Path:
    folder = settings.data_dir / "exports" / "framework-builds"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _zip(project_name: str, files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            info = zipfile.ZipInfo(f"{project_name}/{path}")
            info.external_attr = (0o755 if path.endswith((".sh", "gradlew", "mvnw")) else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[path])
    return buf.getvalue()


def _summary(o: BuildOptions, files: dict[str, str]) -> dict:
    tests = [p for p in files if "/tests/" in f"/{p}" or "/e2e/" in p]
    return {
        "stack": stack_label(o),
        "options": o.__dict__,
        "files": sorted(files),
        "file_count": len(files),
        "test_files": sorted(tests),
        "readme": files.get("README.md", ""),
    }


@router.get("/options")
def options():
    """What the user can pick: tools, languages, build tools, runners, CI systems and browsers."""
    return {
        "tools": OPTIONS["tools"],
        "languages": OPTIONS["languages"],
        "runners": [{"tool": t, "language": lang, "runner": r} for (t, lang), r in OPTIONS["runners"].items()],
        "ci": OPTIONS["ci"],
        "browsers": OPTIONS["browsers"],
        "max_instructions": MAX_INSTRUCTIONS,
    }


@router.post("/preview")
def preview(body: BuildIn):
    o = _options(body)
    files = {f.path: f.code for f in build(o)}
    return _summary(o, files)


@router.get("/preview-file")
def preview_file(path: str, tool: str = "playwright", language: str = "typescript", build_tool: str = "",
                 project_name: str = "ui-automation", base_url: str = "https://example.com/", java_package: str = "com.company.automation"):
    """One file of the standard framework, to show in the file preview."""
    o = _options(BuildIn(tool=tool, language=language, build_tool=build_tool, project_name=project_name,
                         base_url=base_url, java_package=java_package))
    files = {f.path: f.code for f in build(o)}
    if path not in files:
        raise HTTPException(404, "There is no such file in this framework.")
    return {"path": path, "content": files[path]}


@router.post("/download")
def download(body: BuildIn):
    o = _options(body)
    files = {f.path: f.code for f in build(o)}
    return Response(_zip(o.project_name, files), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{o.project_name}.zip"'})


@router.post("/custom")
def custom(body: CustomIn):
    """Starts a job that adapts the standard framework to the user's description."""
    from ..ai.layer import AILayer

    o = _options(body)
    instructions = body.instructions.strip()
    if len(instructions) < 10:
        raise HTTPException(400, "Describe the structure you want in a sentence or more.")
    confirmed = body.confirmed

    def work(ctx) -> dict:
        with session_scope() as db:
            ai = AILayer(db, None, run_ref=f"framework_design-{ctx.job_id}", confirmed=confirmed)
            result = build_custom(o, instructions, ai, progress=ctx.progress)
            warnings = list(getattr(ai, "warnings", []))
        ctx.progress(90, "Packing the framework")
        (_builds_dir() / f"{ctx.job_id}.zip").write_bytes(_zip(o.project_name, result.files))
        out = _summary(o, result.files)
        out.pop("readme", None)
        out.update({"summary": result.summary, "notes": result.notes + warnings, "used_ai": result.used_ai,
                    "download": f"/api/framework-builder/builds/{ctx.job_id}.zip"})
        return out

    return {"job_id": submit("framework_design", None, work)}


@router.get("/builds/{job_id}.zip")
def build_file(job_id: int):
    target = _builds_dir() / f"{job_id}.zip"
    if not target.is_file():
        raise HTTPException(404, "This framework is no longer available. Build it again.")
    from ..models import Job

    with session_scope() as db:
        job = db.get(Job, job_id)
        name = (job.result or {}).get("options", {}).get("project_name", "framework") if job else "framework"
    return FileResponse(target, media_type="application/zip", filename=f"{name}.zip")
