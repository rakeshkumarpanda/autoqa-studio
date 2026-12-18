"""Small logger with time and level. Set LOG_LEVEL=DEBUG for more detail."""

from __future__ import annotations

import logging
import os

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)-5s %(name)s %(message)s",
)


def get_logger(name: str = "tests") -> logging.Logger:
    return logging.getLogger(name)


log = get_logger()
