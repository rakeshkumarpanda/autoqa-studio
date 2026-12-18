"""Random values for unique test data. Use unique_suffix() so parallel tests never clash."""

from __future__ import annotations

import random
import string
import time
import uuid as _uuid
from typing import Sequence, TypeVar

T = TypeVar("T")


def random_int(low: int, high: int) -> int:
    return random.randint(low, high)


def random_decimal(low: float, high: float, decimals: int = 2) -> float:
    return round(random.uniform(low, high), decimals)


def random_bool() -> bool:
    return random.random() < 0.5


def random_item(items: Sequence[T]) -> T:
    if not items:
        raise ValueError("random_item needs at least one item")
    return random.choice(items)


def shuffled(items: Sequence[T]) -> list[T]:
    out = list(items)
    random.shuffle(out)
    return out


def random_string(length: int = 8, alphabet: str = string.ascii_lowercase) -> str:
    return "".join(random.choice(alphabet) for _ in range(length))


def random_digits(length: int = 6) -> str:
    return random_string(length, string.digits)


def random_alphanumeric(length: int = 10) -> str:
    return random_string(length, string.ascii_letters + string.digits)


def uuid() -> str:
    return str(_uuid.uuid4())


def unique_suffix() -> str:
    """Short value that is unique per run."""
    return f"{int(time.time() * 1000):x}{random_digits(4)}"
