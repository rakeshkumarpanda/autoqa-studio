import os
import stat

from fastapi.testclient import TestClient  # noqa: I001

from specpilot.ai import cli_providers as cli
from specpilot.main import app

FAKE_CLAUDE = """#!/bin/sh
if [ "$1" = "auth" ]; then echo '{"loggedIn": true, "authMethod": "claude.ai"}'; exit 0; fi
cat > /dev/null
echo '{"type":"result","is_error":false,"result":"OK","usage":{"input_tokens":12,"output_tokens":1}}'
"""


def test_plan_signin_flow(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "claude"
    exe.write_text(FAKE_CLAUDE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(cli, "TOOLS_DIR", tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-not-be-used")
    with TestClient(app) as c:
        plans = {p["id"]: p for p in c.get("/api/ai/plans").json()}
        assert plans["claude_cli"]["installed"] and plans["claude_cli"]["signed_in"]
        r = c.post("/api/ai/plans/claude_cli/use", json={"model": "haiku", "effort": "medium"}).json()
        assert r["test"]["ok"], r
        assert r["test"]["reply"] == "OK"
        plans = {p["id"]: p for p in c.get("/api/ai/plans").json()}
        assert plans["claude_cli"]["chosen"]
        assert "api_key" not in str(r).lower() or r.get("secret_id") is None
        # The plan's key-free environment must not carry a pay-per-use key.
        assert "ANTHROPIC_API_KEY" not in cli._env("claude_cli")
        assert c.post("/api/ai/plans/nope/use", json={}).status_code == 404

    # Reset default so other tests keep the offline engine.
    from specpilot.db import SessionLocal
    from specpilot.models import AIProviderConnection
    with SessionLocal() as db:
        for conn in db.query(AIProviderConnection).all():
            conn.is_default = conn.provider == "offline"
        db.commit()
