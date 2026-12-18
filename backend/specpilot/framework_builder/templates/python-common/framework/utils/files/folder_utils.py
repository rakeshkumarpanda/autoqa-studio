"""Folder and file system helpers: create, clean, list, wait for a download."""

from __future__ import annotations

import shutil
import time
from pathlib import Path


def ensure_folder(folder: str | Path) -> Path:
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def clean_folder(folder: str | Path) -> Path:
    shutil.rmtree(folder, ignore_errors=True)
    return ensure_folder(folder)


def file_exists(file: str | Path) -> bool:
    return Path(file).is_file()


def delete_file(file: str | Path) -> None:
    Path(file).unlink(missing_ok=True)


def list_files(folder: str | Path, extension: str = "") -> list[Path]:
    path = Path(folder)
    if not path.exists():
        return []
    return sorted(p for p in path.iterdir() if p.is_file() and p.name.lower().endswith(extension.lower()))


def newest_file(folder: str | Path) -> Path | None:
    files = list_files(folder)
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def wait_for_file(file: str | Path, timeout_seconds: float = 30) -> Path:
    """Waits until a file appears and stops growing, for example a browser download."""
    path = Path(file)
    end = time.monotonic() + timeout_seconds
    last_size = -1
    while time.monotonic() < end:
        if path.is_file():
            size = path.stat().st_size
            if size > 0 and size == last_size:
                return path
            last_size = size
        time.sleep(0.25)  # polling a file, not waiting on the app
    raise TimeoutError(f"File {path} did not appear within {timeout_seconds} seconds")
