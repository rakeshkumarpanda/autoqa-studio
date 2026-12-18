"""Read and write plain text files."""

from __future__ import annotations

from pathlib import Path


def read_text(file: str | Path) -> str:
    return Path(file).read_text(encoding="utf-8")


def read_lines(file: str | Path) -> list[str]:
    return [line for line in read_text(file).splitlines() if line]


def write_text(file: str | Path, text: str) -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def append_text(file: str | Path, text: str) -> None:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text)


def text_contains(file: str | Path, expected: str) -> bool:
    return expected in read_text(file)
