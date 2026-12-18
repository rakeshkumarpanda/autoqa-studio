from specpilot.agents import panel


class FakeAI:
    """Stands in for a connected model. Each agent proposes one item and rejects one of another agent's."""

    def __init__(self):
        self.warnings = []
        self.calls = []

    def is_offline(self, task):
        return False

    def complete_json(self, task, system, prompt, offline):
        self.calls.append(system)
        who = next(p["id"] for p in panel.PERSONAS if p["brief"][:40] in system)
        if "reviewing the proposals" in system:
            # Everyone rejects the functional agent's weak item; the user advocate also adds one.
            add = [{"title": "Keyboard only checkout", "description": "x"}] if who == "user" else []
            return {"reject": [{"id": "functional-1", "reason": "duplicate"}], "add": add}
        return [{"title": f"{who} idea", "description": "x"}, {"title": "Existing floor item", "description": "dup"}]


def test_panel_adds_challenges_and_keeps_floor():
    ai = FakeAI()
    floor = [{"title": "Existing floor item"}]
    items, report = panel.run_panel(ai, "test_design", "test cases", "title", "context", floor)
    titles = [i["title"] for i in items]
    assert titles[0] == "Existing floor item"  # the floor always stays
    assert "functional idea" not in titles  # rejected by two agents
    assert "adversarial idea" in titles and "user idea" in titles
    assert "Keyboard only checkout" in titles  # added during the challenge round
    assert report["dropped"] == 1 and report["agents"]["user"]["added_in_review"] == 1
    assert len(ai.calls) == 6  # three proposals, three reviews


def test_panel_skipped_without_ai():
    class Offline:
        warnings = []

        def is_offline(self, task):
            return True

    items, report = panel.run_panel(Offline(), "test_design", "test cases", "title", "c", [{"title": "a"}])
    assert items == [{"title": "a"}] and not report["used"]


def test_panel_runs_inside_requirements_and_test_design():
    from specpilot.agents import requirements, test_design
    from specpilot.db import SessionLocal, init_db
    from specpilot.models import PageObject, Project, Requirement, TestCase

    class AI(FakeAI):
        def context_limit_chars(self, task, default):
            return default

        def complete_json(self, task, system, prompt, offline):
            if not system:
                return offline()
            res = super().complete_json(task, system, prompt, offline)
            if isinstance(res, list):
                for r in res:
                    r.setdefault("requirement_key", "REQ-001")
            return res

    init_db()
    with SessionLocal() as db:
        p = Project(name="Panel", app_type="web", app_url="http://localhost:8001/")
        db.add(p)
        db.flush()
        db.add(PageObject(project_id=p.id, name="Home", url="http://localhost:8001/", elements=[{"label": "Name", "kind": "input", "data_type": "text", "required": True}], network=[]))
        db.flush()
        ai = AI()
        res = requirements.run_from_exploration(db, p, ai)
        assert res["panel"]["used"] and res["panel"]["kept"] >= 3
        for r in db.query(Requirement).filter_by(project_id=p.id):
            r.status = "approved"
        db.flush()
        out = test_design.generate(db, p, ai)
        assert out["panel"]["used"] and out["panel"]["kept"] >= 3
        found = [c for c in db.query(TestCase).filter_by(project_id=p.id) if c.comments.startswith("Found by")]
        assert found


def test_generate_twice_adds_no_copies_of_reviewed_cases():
    from specpilot.agents import requirements, test_design
    from specpilot.db import SessionLocal, init_db
    from specpilot.models import PageObject, Project, Requirement, TestCase

    class Offline(FakeAI):
        def is_offline(self, task):
            return True

        def complete_json(self, task, system, prompt, offline):
            return offline()

    init_db()
    with SessionLocal() as db:
        p = Project(name="Twice", app_type="web", app_url="http://localhost:8001/", settings={"agent_panel": False})
        db.add(p)
        db.flush()
        db.add(PageObject(project_id=p.id, name="Home", url="http://localhost:8001/", elements=[{"label": "Email", "kind": "input", "data_type": "email", "required": True}], network=[]))
        db.flush()
        ai = Offline()
        requirements.run_from_exploration(db, p, ai)
        for r in db.query(Requirement).filter_by(project_id=p.id):
            r.status = "approved"
        db.flush()
        test_design.generate(db, p, ai)
        first = db.query(TestCase).filter_by(project_id=p.id).all()
        assert first
        for c in first:
            c.decision, c.status = "Approve", "Approved"
        db.flush()
        test_design.generate(db, p, ai)
        assert db.query(TestCase).filter_by(project_id=p.id).count() == len(first)
