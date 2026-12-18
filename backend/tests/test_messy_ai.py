"""A model that ignores the requested format must never stop a task."""

import time

from fastapi.testclient import TestClient

from specpilot.agents import requirements, test_design
from specpilot.ai.sanitize import steps
from specpilot.ai.sanitize import test_case as clean_case
from specpilot.db import SessionLocal, init_db
from specpilot.main import app
from specpilot.models import PageObject, Project, Requirement, TestCase
from specpilot.routers.common import run_job


class MessyAI:
    warnings: list = []

    def is_offline(self, task):
        return False

    def context_limit_chars(self, task, default):
        return default

    def complete_json(self, task, system, prompt, offline):
        if "reviewing the proposals" in system:
            return "not json at all"
        if "requirements and business rules" not in system:
            return [{"title": "Odd case", "test_type": "negative", "priority": "high", "steps": "1. Open page\n2. Type x -> error shown",
                     "automation_candidate": "no", "test_data": {"Email": "a@"}, "requirement_key": ["REQ-001"]}, "a stray string"]
        return {"items": [{"title": ["List", "title"], "kind": "Business Rule", "confidence": "high", "details": "plain text", "description": None}, 42]}


def test_messy_answers_are_cleaned_and_saved():
    init_db()
    with SessionLocal() as db:
        p = Project(name="Messy", app_type="web", app_url="http://localhost:8001/")
        db.add(p)
        db.flush()
        db.add(PageObject(project_id=p.id, name="Home", url="http://localhost:8001/", elements=[{"label": "Email", "kind": "input", "data_type": "email", "required": True}], network=[]))
        db.flush()
        ai = MessyAI()
        requirements.run_from_exploration(db, p, ai)
        reqs = db.query(Requirement).filter_by(project_id=p.id).all()
        odd = [r for r in reqs if r.title.startswith("List")]
        assert odd and odd[0].kind == "business_rule" and odd[0].confidence == 0.85 and odd[0].details == {"note": "plain text"}
        for r in reqs:
            r.status = "approved"
        db.flush()
        test_design.generate(db, p, ai)
        tc = db.query(TestCase).filter_by(project_id=p.id, title="Odd case").one()
        assert tc.test_type == "Negative" and tc.priority == "High" and tc.automation_candidate is False
        assert tc.steps[1] == {"action": "Type x", "expected": "error shown"}
        db.rollback()


def test_step_and_case_shapes():
    assert steps(["Open", {"step": "Click", "result": "Done"}]) == [{"action": "Open", "expected": ""}, {"action": "Click", "expected": "Done"}]
    assert clean_case({"name": ""}, ("Functional",)) is None


def test_job_finishes_with_rules_when_the_ai_step_breaks():
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Fallback"}).json()["id"]

        def work(db, project, ai, ctx):
            if not ai.force_offline:
                raise TypeError("'NoneType' object is not subscriptable")  # what a broken AI answer looks like
            return {"done_by": "rules"}

        # A real AI connection is needed for the fallback, so pretend one is configured.
        import specpilot.routers.common as common

        real = common._used_ai
        common._used_ai = lambda db, pid_, ai: True
        try:
            job = run_job("test_design", pid, work)
            for _ in range(50):
                j = c.get(f"/api/jobs/{job}").json()
                if j["status"] in ("done", "failed"):
                    break
                time.sleep(0.1)
        finally:
            common._used_ai = real
        assert j["status"] == "done", j
        assert j["result"]["done_by"] == "rules"
        assert "rule engine finished" in j["result"]["warnings"][0]
