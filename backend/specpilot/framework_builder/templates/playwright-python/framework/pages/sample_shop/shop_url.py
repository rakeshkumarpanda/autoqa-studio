"""Sample only. The sample tests run against a public practice shop, not your BASE_URL,
so they work as soon as the framework is created. The address comes from SAMPLE_APP_URL
in environments/<env>.env.
"""

from __future__ import annotations

from urllib.parse import urljoin

from framework.config import setting


def shop_url(page_path: str = "") -> str:
    base = setting("SAMPLE_APP_URL", "https://automation-practice-lab.onrender.com/e2e-shop/")
    return urljoin(base if base.endswith("/") else base + "/", page_path)
