import time

from fastapi.testclient import TestClient

from specpilot.jobs import snapshot_dir
from specpilot.main import app
from specpilot.models import Requirement
from specpilot.routers.common import progress_cb, run_job


def test_cancel_rolls_back_database_work_and_runs_undo_steps():
    undone = []
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Cancel me"}).json()["id"]

        def work(db, project, ai, ctx):
            ctx.on_cancel(lambda: undone.append(True))
            db.add(Requirement(project_id=project.id, key="REQ-900", kind="requirement", title="Half done", status="draft"))
            db.flush()
            project.stage = "scripts"
            cb = progress_cb(ctx)
            for i in range(200):
                cb(i % 100, "working")
                time.sleep(0.05)
            return {}

        job = run_job("test_design", pid, work)
        time.sleep(0.4)
        assert c.post(f"/api/jobs/{job}/cancel").status_code == 200
        for _ in range(100):
            j = c.get(f"/api/jobs/{job}").json()
            if j["status"] not in ("queued", "running", "waiting"):
                break
            time.sleep(0.1)
        assert j["status"] == "cancelled"
        assert "undone" in j["message"]
        assert undone == [True]
        assert c.get(f"/api/projects/{pid}/requirements").json() == []
        assert c.get(f"/api/projects/{pid}").json()["stage"] != "scripts"
        assert c.post(f"/api/jobs/{job}/cancel").status_code == 409


def test_snapshot_restores_files(tmp_path):
    root = tmp_path / "ws"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "a.py").write_text("old")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "pkg.js").write_text("keep")
    restore = snapshot_dir(root)
    (root / "tests" / "a.py").write_text("new")
    (root / "tests" / "b.py").write_text("added")
    restore()
    assert (root / "tests" / "a.py").read_text() == "old"
    assert not (root / "tests" / "b.py").exists()
    assert (root / "node_modules" / "pkg.js").read_text() == "keep"


def test_word_confidence_from_a_model_is_converted():
    from specpilot.ai.layer import to_confidence

    assert to_confidence("high") == 0.85
    assert to_confidence("80%") == 0.8
    assert to_confidence(0.7) == 0.7
    assert to_confidence(None, 0.5) == 0.5
    assert to_confidence("Medium") == 0.6
