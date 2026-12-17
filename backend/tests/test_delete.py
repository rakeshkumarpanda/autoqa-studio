from fastapi.testclient import TestClient
from specpilot.main import app


def test_archive_and_delete():
    c = TestClient(app)
    p = c.post("/api/projects", json={"name": "DelMe"}).json()
    pid = p["id"]
    assert c.put(f"/api/projects/{pid}/archive", json={"archived": True}).status_code == 200
    assert pid not in [x["id"] for x in c.get("/api/projects").json()]
    assert pid in [x["id"] for x in c.get("/api/projects?include_archived=true").json()]
    assert c.delete(f"/api/projects/{pid}").status_code in (200, 204)
    assert c.get(f"/api/projects/{pid}").status_code == 404
