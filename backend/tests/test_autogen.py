import time

from fastapi.testclient import TestClient

from conftest import ROOT
from specpilot.main import app


def _wait(c, job_id):
    for _ in range(600):
        j = c.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_autogen_uses_dev_repo_when_no_documents():
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Code only", "app_type": "web", "domain": "insurance"}).json()["id"]
        r = c.post(f"/api/vcs/projects/{pid}/repos", json={"role": "dev", "url": (ROOT / "demo" / "acme_motor").as_uri()})
        assert r.status_code == 200, r.text
        for _ in range(300):
            st = c.get(f"/api/projects/{pid}").json()["state"]["inputs"]
            if st["dev_repo_status"] in ("indexed", "error", "failed"):
                break
            time.sleep(0.1)
        r = c.post(f"/api/projects/{pid}/autogen", json={"auto_approve": True}).json()
        assert r["source"] == "code"
        job = _wait(c, r["job_id"])
        assert job["status"] == "done", job
        assert job["result"]["requirements"] > 0 and job["result"]["test_cases"] > 0


def test_autogen_needs_some_input():
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Empty", "app_type": "web"}).json()["id"]
        r = c.post(f"/api/projects/{pid}/autogen", json={})
        assert r.status_code == 400
