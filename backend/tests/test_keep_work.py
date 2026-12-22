"""Nothing a person did is lost: hand edits, decisions, defects and old databases."""

import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select

from specpilot.agents import script_gen
from specpilot.agents.defects import case_key
from specpilot.agents.execution import classify_and_store, java_methods, rerun_command
from specpilot.agents.requirements import save_items
from specpilot.db import Base, session_scope
from specpilot.generators.codegen import GenFile
from specpilot.jobs import create_job
from specpilot.main import app
from specpilot.models import Job, Project, Requirement, Result, Run, Script, SuspectedDefect, TestCase
from specpilot.upgrade import STOPPED, recover_interrupted, upgrade


@pytest.fixture()
def db():
    with TestClient(app):
        with session_scope() as s:
            yield s


@pytest.fixture()
def project(db):
    p = Project(name="Keep", app_type="web", domain="insurance")
    db.add(p)
    db.flush()
    return p


def item(title, text="", **more):
    return {"kind": "business_rule", "title": title, "description": text or title, "source_ref": "BRD section 1", **more}


# ------------------------------------------------------------------ requirements


def test_generating_again_adds_no_copies_and_keeps_keys(db, project):
    first = save_items(db, project, [item("Age must be 18 to 80"), item("Email is required")], derived=False)
    keys = [r.key for r in first]
    first[0].status = "approved"
    again = save_items(db, project, [item("Age must be 18 to 80"), item("Email is required")], derived=False)
    assert [r.key for r in again] == keys
    assert len(list(db.scalars(select(Requirement).where(Requirement.project_id == project.id)))) == 2
    assert not any(r.proposed for r in again)


def test_changed_source_waits_for_a_person_when_approved_or_edited(db, project):
    a, b, c = save_items(db, project, [item("Driver age must be between 18 and 80 years"), item("The minimum premium is 300 before tax"), item("Old draft")], derived=False)
    a.status = "approved"
    b.title = "Minimum premium is 300 (checked with Finance)"
    save_items(db, project, [item("Driver age must be between 18 and 85 years"), item("The minimum premium is 350 before tax")], derived=False)
    assert a.title.endswith("80 years") and a.proposed["title"].endswith("85 years")
    assert "Finance" in b.title and "350" in b.proposed["title"]
    titles = [r.title for r in db.scalars(select(Requirement).where(Requirement.project_id == project.id))]
    assert len(titles) == 2, "an untouched draft that left the source is removed"


def test_accepting_the_new_wording(db, project):
    a = save_items(db, project, [item("Driver age must be between 18 and 80 years")], derived=False)[0]
    a.status = "approved"
    save_items(db, project, [item("Driver age must be between 18 and 85 years")], derived=False)
    db.commit()
    with TestClient(app) as c:
        url = f"/api/projects/{project.id}/requirements/{a.id}/proposed"
        out = c.post(url, json={"use": "new"}).json()
        assert out["title"].endswith("85 years") and not out["proposed"] and out["status"] == "approved"
        assert c.post(url, json={"use": "new"}).status_code == 409


def test_a_rejected_requirement_does_not_come_back(db, project):
    r = save_items(db, project, [item("Email is required")], derived=False)[0]
    r.status = "rejected"
    save_items(db, project, [item("Email is required")], derived=False)
    assert [x.status for x in db.scalars(select(Requirement).where(Requirement.project_id == project.id))] == ["rejected"]


# ------------------------------------------------------------------ scripts


def save(db, project, *files):
    out = script_gen.save_files(db, project, script_gen.workspace(project), [GenFile(p, c, "web") for p, c in files], {"language": "python"})
    return out, {s.path: s for s in db.scalars(select(Script).where(Script.project_id == project.id))}


def test_hand_edits_survive_and_the_new_version_waits(db, project):
    root = script_gen.workspace(project)
    save(db, project, ("tests/a.py", "x = 1\n"), ("tests/b.py", "y = 1\n"), ("tests/c.py", "z = 1\n"))
    (root / "tests/a.py").write_text("x = 1  # mine\n")
    (root / "tests/c.py").write_text("z = 1  # mine\n")
    _, rows = save(db, project, ("tests/a.py", "x = 1\n"), ("tests/b.py", "y = 2\n"))
    assert "mine" in (root / "tests/a.py").read_text() and "pending_code" not in rows["tests/a.py"].quality
    assert (root / "tests/b.py").read_text() == "y = 2\n"
    assert rows["tests/c.py"].quality["no_longer_generated"] and (root / "tests/c.py").exists()
    out, rows = save(db, project, ("tests/a.py", "x = 3\n"), ("tests/b.py", "y = 2\n"))
    assert out["waiting"] == ["tests/a.py"] and rows["tests/a.py"].quality["pending_code"] == "x = 3\n"
    script_gen.choose_version(db, project, rows["tests/a.py"], "new")
    assert (root / "tests/a.py").read_text() == "x = 3\n"
    out, _ = save(db, project, ("tests/a.py", "x = 3\n"), ("tests/b.py", "y = 2\n"))
    assert not out["kept"] or out["kept"] == ["tests/c.py"]


def test_keeping_my_version_is_not_asked_again(db, project):
    root = script_gen.workspace(project)
    save(db, project, ("tests/a.py", "x = 1\n"))
    (root / "tests/a.py").write_text("x = 9\n")
    _, rows = save(db, project, ("tests/a.py", "x = 2\n"))
    script_gen.choose_version(db, project, rows["tests/a.py"], "mine")
    out, _ = save(db, project, ("tests/a.py", "x = 2\n"))
    assert out["kept"] == ["tests/a.py"] and not out["waiting"] and (root / "tests/a.py").read_text() == "x = 9\n"


def test_approved_scripts_are_not_duplicated_and_old_files_go(db, project):
    root = script_gen.workspace(project)
    _, rows = save(db, project, ("tests/a.py", "x = 1\n"), ("tests/old.py", "o = 1\n"))
    for r in rows.values():
        r.status = "approved"
    db.add(Script(project_id=project.id, kind="web", path="tests/a.py", code="x = 1\n", quality={}, status="approved"))
    db.flush()
    _, rows = save(db, project, ("tests/a.py", "x = 1\n"))
    everything = list(db.scalars(select(Script).where(Script.project_id == project.id)))
    assert len(everything) == 1 and everything[0].status == "approved", "the same code keeps its approval"
    assert not (root / "tests/old.py").exists()


# ------------------------------------------------------------------ runs and defects


class NoAI:
    warnings: list = []

    def is_offline(self, _task):
        return True


def run_with(db, project, attempts):
    run = Run(project_id=project.id, reruns=3)
    db.add(run)
    db.flush()
    from collections import defaultdict

    tries = defaultdict(list)
    for name, outcomes in attempts.items():
        tries[name] = [{"status": o, "message": "AssertionError: Expected: 1\nReceived: 2" if o == "failed" else ""} for o in outcomes]
    return run, classify_and_store(db, project, run, tries, [], True, NoAI())


def defects(db, project):
    return list(db.scalars(select(SuspectedDefect).where(SuspectedDefect.project_id == project.id).order_by(SuspectedDefect.id)))


def test_one_defect_through_its_life(db, project):
    test = "tests::tc 0007 total is right [chromium]"
    run_with(db, project, {test: ["failed", "failed"]})
    run_with(db, project, {test: ["failed", "failed"]})
    [d] = defects(db, project)
    assert (d.status, d.seen_count, d.rule_ref) == ("suspected", 2, "TC-0007")
    run_with(db, project, {test: ["passed"]})
    assert d.status == "fixed"
    run_with(db, project, {test: ["failed"]})
    assert d.status == "reopened" and [h["event"] for h in d.history] == ["Found", "Fixed", "Reopened"]
    d.status = "rejected"
    run_with(db, project, {test: ["failed"]})
    assert [x.status for x in defects(db, project)] == ["rejected"]


def test_copies_from_older_versions_become_one(db, project):
    for i, status in enumerate(["suspected", "rejected", "suspected"], start=1):
        db.add(SuspectedDefect(project_id=project.id, key=f"SD-{i:04d}", title="Run 1: TC-0007", category="Execution failure", rule_ref="TC-0007", source="execution", status=status))
    db.flush()
    run_with(db, project, {"TC-0007 total": ["failed"]})
    assert [d.status for d in defects(db, project)] == ["rejected"]


def test_not_verified_is_never_passed(db, project):
    db.add(TestCase(project_id=project.id, key="TC-0009", title="State transitions"))
    db.add(Script(project_id=project.id, kind="web", path="t.py", code="", quality={"not_verified": {"TC-0008": "no amount.", "TC-0009": "no values."}}))
    db.flush()
    run, summary = run_with(db, project, {"TC-0008 rate row": ["passed"], "TC-0001 ok": ["passed"]})
    assert (summary["passed"], summary["not_verified"], summary["total"]) == (1, 2, 3)
    got = {case_key(r.test_name): (r.status, r.reason) for r in db.scalars(select(Result).where(Result.run_id == run.id))}
    assert got["TC-0009"] == ("not_verified", "Not verified: no values.")


def test_a_suite_that_never_started_reports_no_defect(db, project):
    run = Run(project_id=project.id, reruns=3)
    db.add(run)
    db.flush()
    s = classify_and_store(db, project, run, {"(suite)": [{"status": "failed", "message": "Command not found: 'npx'"}]}, [], True, NoAI())
    assert s["classes"] == {"Environment issue": 1} and s["tests_ran"] is False and s["every_failure_explained"] is False
    assert not defects(db, project)


def test_only_failed_tests_run_again():
    java = SimpleNamespace(kind="web", path="src/test/java/com/x/tests/quote/QuoteTest.java", test_case_keys=["TC-0001"],
                           code='package com.x.tests.quote;\n@Test(description = "TC-0001 A")\n    public void tc0001A() {}\n    public void tc0011B() {}\n')
    cy = SimpleNamespace(kind="web", path="cypress/e2e/quote/quote.cy.ts", test_case_keys=["TC-0001"], code="")

    def cmd(tool, lang, base, scripts=(), **more):
        return rerun_command({"tool": tool, "language": lang, **more}, True, base, ["x::TC-0001 A"], list(scripts))

    assert cmd("playwright", "python", ["python", "-m", "pytest"])[-2:] == ["--lf", "--lfnf=none"]
    assert cmd("playwright", "typescript", ["npx", "playwright", "test"])[-1] == "--last-failed"
    assert cmd("cypress", "typescript", ["npx", "cypress", "run"], [cy])[-2:] == ["--spec", "cypress/e2e/quote/quote.cy.ts"]
    assert cmd("selenium", "typescript", ["npm", "test"]) == ["npx", "mocha", "--grep", r"TC-0001(?!\d)"]
    assert "-Dtest=com.x.tests.quote.QuoteTest#tc0001A" in cmd("selenium", "java", ["mvn", "test"], [java], build_tool="maven")
    assert cmd("selenium", "java", ["gradle", "test"], [java], build_tool="gradle")[-2:] == ["--tests", "com.x.tests.quote.QuoteTest.tc0001A"]
    assert java_methods(["TC-0099 unknown"], [java]) is None
    assert cmd("selenium", "java", ["mvn", "test"]) == ["mvn", "test"], "falls back to the whole suite"


# ------------------------------------------------------------------ database


def test_an_old_database_is_backed_up_and_upgraded(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE suspected_defects (id INTEGER PRIMARY KEY, project_id INTEGER, key VARCHAR(40), title VARCHAR(500), category VARCHAR(60), status VARCHAR(20))")
    con.execute("INSERT INTO suspected_defects VALUES (1, 1, 'SD-0001', 'Kept', 'x', 'confirmed')")
    con.commit()
    con.close()
    eng = create_engine(f"sqlite:///{path}")
    done = upgrade(eng, Base.metadata, tmp_path / "backups")
    assert "suspected_defects.match_key" in done["columns"] and "projects" in done["tables"]
    with eng.connect() as c:
        row = c.exec_driver_sql("SELECT title, status, match_key, seen_count, history FROM suspected_defects").one()
    assert tuple(row) == ("Kept", "confirmed", "", 1, "[]")
    old = sqlite3.connect(done["backup"])
    assert old.execute("SELECT title FROM suspected_defects").fetchone() == ("Kept",)
    old.close()
    again = upgrade(eng, Base.metadata, tmp_path / "backups")
    assert not again["columns"] and not again["backup"] and len(list((tmp_path / "backups").iterdir())) == 1
    assert set(inspect(eng).get_table_names()) >= {"projects", "runs"}


def test_jobs_cut_off_by_a_stop_are_reported(db, project):
    db.commit()
    jid = create_job("execution", project.id)
    run = Run(project_id=project.id, status="running")
    db.add(run)
    db.flush()
    recover_interrupted(db)
    job = db.get(Job, jid)
    assert (job.status, job.message) == ("failed", STOPPED) and run.status == "interrupted"
