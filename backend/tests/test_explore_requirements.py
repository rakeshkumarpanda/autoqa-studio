import time

from fastapi.testclient import TestClient

from specpilot.db import SessionLocal
from specpilot.main import app
from specpilot.models import PageObject


def _wait(c, job_id):
    for _ in range(200):
        j = c.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "failed", "error", "cancelled"):
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_requirements_and_cases_from_exploration_only():
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "No docs", "app_type": "web", "app_url": "http://localhost:8001/"}).json()["id"]
        assert c.post(f"/api/projects/{pid}/requirements/generate?source=exploration", json={}).status_code == 200
        with SessionLocal() as db:
            db.add(PageObject(project_id=pid, name="QuotePage", url="http://localhost:8001/quote", elements=[
                {"name": "age", "label": "Driver age", "kind": "input", "data_type": "number", "required": True, "min": "18", "max": "75"},
                {"name": "email", "label": "Email", "kind": "input", "data_type": "email", "required": True},
                {"name": "cover", "label": "Cover type", "kind": "select", "data_type": "select", "options": ["Basic", "Full"]},
                {"name": "pw", "label": "Password", "kind": "input", "data_type": "password", "sensitive": True},
                {"name": "go", "label": "Get quote", "kind": "button"},
            ], network=[{"method": "POST", "url": "http://localhost:8001/api/quote", "request_fields": {"age": "number"}}]))
            db.commit()
        state = c.get(f"/api/projects/{pid}").json()["state"]
        assert state["inputs"]["ok"] and state["inputs"]["explored_pages"] == 1
        job = _wait(c, c.post(f"/api/projects/{pid}/requirements/generate?source=exploration", json={}).json()["job_id"])
        assert job["status"] == "done", job
        reqs = c.get(f"/api/projects/{pid}/requirements").json()
        titles = " | ".join(r["title"] for r in reqs)
        assert all(r["derived"] and r["source_ref"].startswith("exploration: ") for r in reqs)
        assert "Driver age is mandatory" in titles and "between 18 and 75" in titles and "API POST /api/quote" in titles
        assert "Password" not in titles or "hides" in titles
        c.post(f"/api/projects/{pid}/requirements/status", json={"ids": [r["id"] for r in reqs], "status": "approved"})
        job = _wait(c, c.post(f"/api/projects/{pid}/testcases/generate", json={}).json()["job_id"])
        assert job["status"] == "done", job
        cases = c.get(f"/api/projects/{pid}/testcases").json()
        assert len(cases) >= len(reqs)
