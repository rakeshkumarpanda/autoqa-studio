from fastapi.testclient import TestClient

from specpilot.main import app


def test_project_flow_and_safety_checks():
    with TestClient(app) as c:
        assert c.get("/api/health").json()["ok"]
        assert c.post("/api/projects", json={"name": "", "app_type": "web"}).status_code == 422
        pid = c.post("/api/projects", json={"name": "Demo", "app_type": "both", "app_url": "http://localhost:8001/"}).json()["id"]
        state = c.get(f"/api/projects/{pid}").json()["state"]
        assert not state["inputs"]["ok"] and state["inputs"]["errors"]
        assert c.post(f"/api/projects/{pid}/environments", json={"name": "P", "base_url": "https://www.acme.com"}).status_code == 400
        assert c.post(f"/api/projects/{pid}/environments", json={"name": "Q", "base_url": "http://localhost:8001", "kind": "test"}).status_code == 200
        bad = c.post(f"/api/projects/{pid}/framework/wizard", json={"tool": "cypress", "language": "java", "build_tool": "maven", "runner": "testng"})
        assert bad.status_code == 400
        assert c.post(f"/api/projects/{pid}/scripts/generate").status_code in (200, 400)
        assert c.get("/api/ai/providers").json()["tasks"]
        conns = c.get("/api/ai/connections").json()
        assert any(x["provider"] == "offline" for x in conns)


def test_account_secrets_are_never_returned():
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Secrets", "app_type": "web", "app_url": "http://localhost:8001/"}).json()["id"]
        env = c.post(f"/api/projects/{pid}/environments", json={"name": "Q", "base_url": "http://localhost:8001", "kind": "qa"}).json()
        c.put(f"/api/projects/{pid}/environments/{env['id']}/account", json={"username": "demo", "password": "very-secret-pass"})
        body = c.get(f"/api/projects/{pid}/environments").text
        assert "very-secret-pass" not in body
        assert '"password":true' in body.replace(" ", "")
