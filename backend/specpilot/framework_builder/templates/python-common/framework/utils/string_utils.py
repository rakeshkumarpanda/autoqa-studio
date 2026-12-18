"""Text helpers for comparing what the app shows with what a test expects."""

from __future__ import annotations

import re


def normalize_space(text: str | None) -> str:
    """Trims and turns runs of spaces, tabs and new lines into one space."""
    return re.sub(r"\s+", " ", text or "").strip()


def equals_ignore_case(a: str, b: str) -> bool:
    return normalize_space(a).lower() == normalize_space(b).lower()


def parse_amount(text: str) -> float:
    """Reads a price such as "$1,299.50", "Rs. 1,299" or "1.299,50 EUR" as a number."""
    cleaned = re.sub(r"[^\d.,-]", "", text)
    if not cleaned:
        raise ValueError(f'No amount found in "{text}"')
    last_comma, last_dot = cleaned.rfind(","), cleaned.rfind(".")
    decimal_is_comma = last_comma > last_dot and len(cleaned) - last_comma <= 3
    normal = cleaned.replace(".", "").replace(",", ".") if decimal_is_comma else cleaned.replace(",", "")
    return float(normal)


def extract_numbers(text: str) -> list[float]:
    """All numbers in a text, for example "Showing 1 to 10 of 52" gives [1, 10, 52]."""
    return [float(n) if "." in n else int(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]


def to_snake_case(text: str) -> str:
    text = re.sub(r"([a-z])([A-Z])", r"\1_\2", text)
    return re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()


def to_kebab_case(text: str) -> str:
    return to_snake_case(text).replace("_", "-")


def to_title_case(text: str) -> str:
    return text.title()


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def mask_value(text: str, visible: int = 4) -> str:
    """Shows only the last characters, for logging values such as card or account numbers."""
    return "*" * len(text) if len(text) <= visible else "*" * (len(text) - visible) + text[-visible:]


def fill_template(template: str, **values) -> str:
    """Replaces {name} placeholders, for example fill_template("Hi {user}", user="Asha")."""
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), template)
