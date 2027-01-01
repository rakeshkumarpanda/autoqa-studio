"""The flow from approved test cases to a reviewed branch. The test tool itself is replaced, so no browser is needed."""

import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from specpilot.agents import automation, execution, scan
from specpilot.connectors import gitrepo
from specpilot.db import session_scope
from specpilot.main import app
from specpilot.models import Environment, PageObject, Project, Requirement, Result, Run, Script, TestCase

CONFTEST = "import pytest\n"
LOGIN_PAGE = '''from playwright.sync_api import Page


class LoginPage:
    def __init__(self, page: Page):
        self.page = page
        self.user = page.locator("#user")

    def open(self) -> None:
        self.page.goto("/index.html")

    def enter_user(self, value: str) -> None:
        self.user.fill(value)
'''


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def framework(root: Path, commit=True) -> Path:
    (root / "pages").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "requirements.txt").write_text("playwright\npytest\npytest-playwright\n")
    (root / "conftest.py").write_text(CONFTEST)
    (root / "pages/__init__.py").write_text("")
    (root / "pages/login_page.py").write_text(LOGIN_PAGE)
    (root / "tests/test_login.py").write_text("from playwright.sync_api import Page\nfrom pages.login_page import LoginPage\n\n\ndef test_login(page: Page):\n    LoginPage(page).open()\n")
    if commit:
        git(root, "init", "-q", "-b", "main")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "start")
    return root


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def project(c, **kw) -> int:
    return c.post("/api/projects", json={"name": "Flow", "app_url": "http://localhost:9/index.html", "app_type": "web", **kw}).json()["id"]


def wait(c, job_id, want="done"):
    for _ in range(400):
        j = c.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "failed", "cancelled"):
            assert j["status"] == want, j["message"] + str(j["result"].get("trace", ""))[-1500:]
            return j
        time.sleep(0.05)
    raise AssertionError("the job did not end")


def fill(pid, decision="Approve") -> int:
    """One screen with an approved test case. Returns the environment."""
    with session_scope() as s:
        el = [{"name": "email", "label": "Email", "kind": "input", "data_type": "email", "required": True, "locator": {"strategy": "id", "value": "email"}, "sample": "a@example.test"},
              {"name": "save", "label": "Save", "kind": "button", "locator": {"strategy": "testid", "value": "save"}}]
        s.add(PageObject(project_id=pid, name="Contact", url="http://localhost:9/contact.html", path="", code="", elements=el))
        s.add(Requirement(project_id=pid, key="BR-001", kind="business_rule", title="Email is checked", status="approved", source_ref="exploration: http://localhost:9/contact.html"))
        s.add(TestCase(project_id=pid, key="TC-0001", requirement_key="BR-001", title="Email: reject Missing @", test_type="Negative", steps=[{"action": "Enter \"username.com\" in Email", "expected": "The value is entered"}, {"action": "Submit the form", "expected": "A validation message is shown"}],
                       test_data="Email = username.com", expected="The app rejects the value with a clear message next to Email.", decision=decision, status="Approved" if decision else "Draft", automation_candidate=True))
        env = Environment(project_id=pid, name="QA", base_url="http://localhost:9", kind="qa")
        s.add(env)
        s.flush()
        return env.id


def fake_tool(outcomes):
    """Stands in for the test tool: writes the JUnit file and the step record. ``outcomes`` is one result per run."""
    left = list(outcomes)

    def run(cmd, root, env, image, timeout=3600):
        ok = left.pop(0) if left else outcomes[-1]
        fail = "" if ok else "<failure message='AssertionError: Locator expected to be visible. Actual: hidden'>expect(locator).to_be_visible() failed. Expected: visible. Received: hidden</failure>"
        (root / ".autoqa/junit.xml").write_text(f"<testsuite><testcase classname='tests.test_contact' name='test_tc_0001_email_reject_missing' time='1'>{fail}</testcase></testsuite>")
        rows = [{"t": 1000, "kind": "step", "element": "ContactPage.email", "action": "fill", "value": "username.com"}, {"t": 1500, "kind": "step", "element": "ContactPage.save", "action": "click", "value": ""},
                {"t": 1600, "kind": "log", "level": "error", "text": "password=hunter22"}, {"t": 1700, "kind": "check", "text": "A validation error is shown"}, {"t": 1800, "kind": "page", "url": "http://localhost:9/contact.html", "title": "Contact"}]
        steps = Path(env["AUTOQA_STEPS_DIR"])
        (steps / "TC-0001.jsonl").write_text("\n".join(map(json.dumps, rows)))
        (steps / "TC-0001.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return (0 if ok else 1), "done"

    return run


def setup(c, pid, root, **kw):
    r = c.post(f"/api/projects/{pid}/automation", json={"mode": "folder", "path": str(root), "branch": "qa/scripts", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def ready(c, tmp_path, **kw):
    pid = project(c)
    env = fill(pid)
    root = framework(tmp_path / "fw")
    wait(c, setup(c, pid, root, **kw)["job_id"])
    assert c.post(f"/api/projects/{pid}/framework/confirm").status_code == 200
    return pid, env, root


def start(c, pid, env, want="done"):
    r = c.post(f"/api/projects/{pid}/automation/start", json={"environment_id": env, "install": False})
    assert r.status_code == 200, r.text
    return wait(c, r.json()["job_id"], want)


def test_branch_scripts_run_report_then_stop(client, tmp_path, monkeypatch):
    bare = tmp_path / "remote.git"
    pid, env, root = ready(client, tmp_path)
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(root, "remote", "add", "origin", str(bare))
    monkeypatch.setattr(execution, "_exec", fake_tool([True]))
    res = start(client, pid, env)["result"]
    assert res["stable"] and res["branch"] == "qa/scripts"
    # Everything is on the chosen branch, main is as it was, and nothing was pushed.
    assert git(root, "branch", "--show-current") == "qa/scripts"
    assert git(root, "ls-tree", "-r", "--name-only", "main").count("contact") == 0
    assert "tests/test_contact.py" in git(root, "ls-tree", "-r", "--name-only", "qa/scripts")
    assert gitrepo.changed_files(root) == []
    assert git(bare, "branch") == ""
    st = client.get(f"/api/projects/{pid}/automation").json()
    assert st["phase"] == "review" and st["stable"]

    page = client.get(f"/api/projects/{pid}/runs/{st['run_id']}/report").text
    for text in ("ContactPage.email", "username.com", "fill", "click", "A validation error is shown", "http://localhost:9/contact.html", "data:image/png;base64,", "Logs"):
        assert text in page, text
    assert "hunter22" not in page
    run = client.get(f"/api/projects/{pid}/runs/{st['run_id']}").json()
    assert client.get(f"/api/projects/{pid}/results/{run['results'][0]['id']}/screenshot").content.startswith(b"\x89PNG")
    assert not (root / ".autoqa/steps").exists()

    out = client.post(f"/api/projects/{pid}/automation/push", json={})
    assert out.status_code == 200, out.text
    assert "qa/scripts" in git(bare, "branch")
    # Later scripts go into the same branch.
    start(client, pid, env)
    assert git(root, "branch", "--show-current") == "qa/scripts"


def test_passing_only_sometimes_is_found_by_the_last_run(client, tmp_path, monkeypatch):
    pid, env, _ = ready(client, tmp_path)
    monkeypatch.setattr(execution, "_exec", fake_tool([True, False, True, False, True, False]))
    res = start(client, pid, env)["result"]
    assert not res["stable"]
    st = client.get(f"/api/projects/{pid}/automation").json()
    assert st["unstable"] and "Flaky" in st["unstable"][0]["why"]


def test_real_issue_fails_and_is_still_stable(client, tmp_path, monkeypatch):
    pid, env, _ = ready(client, tmp_path)
    monkeypatch.setattr(execution, "_exec", fake_tool([False]))
    res = start(client, pid, env)["result"]
    with session_scope() as s:
        r = s.query(Result).filter(Result.run_id == res["run_id"]).one()
        assert r.classification == "product_defect" and r.steps[-1]["result"] == "failed"
    assert res["stable"]


def test_uncommitted_changes_stop_everything(client, tmp_path):
    pid, env, root = ready(client, tmp_path)
    (root / "pages/login_page.py").write_text(LOGIN_PAGE + "# mine\n")
    j = start(client, pid, env, want="failed")
    assert "pages/login_page.py" in j["message"] and "nothing was touched" in j["message"]
    assert git(root, "branch") == "* main"
    assert (root / "pages/login_page.py").read_text().endswith("# mine\n")
    assert client.get(f"/api/projects/{pid}/automation").json()["phase"] == "idle"


def test_folder_without_git_needs_permission(client, tmp_path):
    pid = project(client)
    root = framework(tmp_path / "plain", commit=False)
    r = setup(client, pid, root)
    assert r["needs_git"] and not (root / ".git").exists()
    wait(client, setup(client, pid, root, allow_git_init=True)["job_id"])
    assert git(root, "log", "--oneline").count("\n") == 0 and gitrepo.changed_files(root) == []


def test_an_error_while_writing_leaves_no_branch(client, tmp_path, monkeypatch):
    pid, env, root = ready(client, tmp_path)
    monkeypatch.setattr(automation.script_gen, "generate", lambda *a, **k: (_ for _ in ()).throw(ValueError("no luck")))
    assert "no luck" in start(client, pid, env, want="failed")["message"]
    assert git(root, "branch") == "* main" and gitrepo.changed_files(root) == []


def test_branch_names_and_folders_are_checked(client, tmp_path):
    pid = project(client)
    root = framework(tmp_path / "fw")
    url = f"/api/projects/{pid}/automation"
    for body, text in (({"branch": "has space"}, "branch name"), ({"branch": "main", "base_branch": "main"}, "different names"), ({"branch": "-x"}, "branch name"), ({"path": str(tmp_path / "missing")}, "no folder"), ({"path": str(Path.home())}, "home folder")):
        r = client.post(url, json={"mode": "folder", "path": str(root), "branch": "a", **body})
        assert r.status_code == 400 and text in r.json()["detail"], r.text
    assert client.post(url, json={"mode": "repo", "url": "ssh://x/y"}).status_code == 400


def test_a_taken_branch_name_is_refused(client, tmp_path):
    pid, env, root = ready(client, tmp_path)
    git(root, "branch", "qa/scripts")
    assert "already there" in start(client, pid, env, want="failed")["message"]


def test_new_framework_is_its_own_repository(client, tmp_path, monkeypatch):
    pid = project(client)
    env = fill(pid)
    root = tmp_path / "new" / "shop-automation"
    wait(client, setup(client, pid, root, mode="new")["job_id"])
    assert client.post(f"/api/projects/{pid}/framework/wizard", json={"tool": "playwright", "language": "python", "build_tool": "pip", "runner": "pytest"}).status_code == 200
    client.post(f"/api/projects/{pid}/framework/confirm")
    monkeypatch.setattr(execution, "_exec", lambda *a, **k: (1, "no tool here"))
    start(client, pid, env)
    assert git(root, "branch", "--show-current") == "qa/scripts" and "main" in git(root, "branch")
    assert "FRAMEWORK_GUIDE.md" in git(root, "ls-tree", "-r", "--name-only", "main")
    assert client.post(f"/api/projects/{pid}/automation/push", json={}).status_code == 400  # no remote yet
    # Deleting the project never touches the folder of the person.
    client.delete(f"/api/projects/{pid}?confirm=Flow")
    assert (root / "FRAMEWORK_GUIDE.md").exists()


def test_old_entrances_do_not_go_around_the_branch(client, tmp_path):
    pid, *_ = ready(client, tmp_path)
    assert client.post(f"/api/projects/{pid}/scripts/generate", json={}).status_code == 409
    assert client.post(f"/api/projects/{pid}/automation/push", json={}).status_code == 409


# ------------------------------------------------------------------ the dev repo scan


def dev_repo(c, pid, tmp_path) -> None:
    root = tmp_path / "dev"
    root.mkdir()
    (root / "app.py").write_text("def find(db, name):\n    return db.execute(\"select * from users where name = '\" + name + \"'\")\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "x")
    wait(c, c.post(f"/api/vcs/projects/{pid}/repos", json={"role": "dev", "url": root.as_uri()}).json()["job_id"])


def source(pid, *names):
    with session_scope() as s:
        for n in names:
            scan.remember_source(s.get(Project, pid), n)


def test_scan_starts_after_the_last_decision_and_blocks_automation(client, tmp_path):
    pid = project(client)
    fill(pid, decision="")
    dev_repo(client, pid, tmp_path)
    source(pid, "exploration")
    case = client.get(f"/api/projects/{pid}/testcases").json()[0]
    assert client.get(f"/api/projects/{pid}/automation").json()["scan"]["status"] == "waiting"
    r = client.post(f"/api/projects/{pid}/testcases/decision", json={"ids": [case["id"]], "decision": "Approve"}).json()
    res = wait(client, r["scan_job_id"])["result"]
    assert res["cases"] == 1
    from specpilot.models import SuspectedDefect

    with session_scope() as s:
        s.add(SuspectedDefect(project_id=pid, key="DEF-900", title="Email is not checked", category="Functional", source="code_review", status="suspected", test_case_keys=["TC-0001"]))
    st = client.get(f"/api/projects/{pid}/automation").json()
    assert st["scan"]["status"] == "review" and any(b["step"] == "scan" for b in st["blockers"])
    did = next(d["id"] for d in client.get(f"/api/projects/{pid}/defects").json() if d["key"] == "DEF-900")
    client.put(f"/api/projects/{pid}/defects/{did}", json={"status": "confirmed", "comments": ""})
    st = client.get(f"/api/projects/{pid}/automation").json()
    assert st["scan"]["status"] == "done" and not any(b["step"] == "scan" for b in st["blockers"])


def test_no_scan_when_the_cases_came_from_the_code(client, tmp_path):
    pid = project(client, app_url="")
    fill(pid, decision="")
    dev_repo(client, pid, tmp_path)
    source(pid, "code")
    case = client.get(f"/api/projects/{pid}/testcases").json()[0]
    r = client.post(f"/api/projects/{pid}/testcases/decision", json={"ids": [case["id"]], "decision": "Approve"}).json()
    assert r["scan_job_id"] is None
    assert client.get(f"/api/projects/{pid}/automation").json()["scan"]["status"] == "not_needed"


def test_a_finished_cancel_says_what_was_kept(client, tmp_path, monkeypatch):
    pid, env, root = ready(client, tmp_path)

    def slow(*a, **k):
        for _ in range(200):
            time.sleep(0.05)
            execution.check_cancel() if hasattr(execution, "check_cancel") else __import__("specpilot.jobs", fromlist=["x"]).check_cancel()
        return 0, ""

    monkeypatch.setattr(execution, "_exec", slow)
    job = client.post(f"/api/projects/{pid}/automation/start", json={"environment_id": env, "install": False}).json()["job_id"]
    for _ in range(200):
        if "Run 1" in client.get(f"/api/jobs/{job}").json()["message"]:
            break
        time.sleep(0.05)
    client.post(f"/api/jobs/{job}/cancel")
    assert "kept" in wait(client, job, "cancelled")["message"]
    assert git(root, "branch", "--show-current") == "qa/scripts" and gitrepo.changed_files(root) == []
    with session_scope() as s:
        assert s.query(Run).filter(Run.project_id == pid).count() == 0
        assert s.query(Script).filter(Script.project_id == pid).count() > 0


def test_only_folders_are_listed(client, tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    (tmp_path / "file.txt").write_text("secret")
    r = client.get("/api/fs/browse", params={"path": str(tmp_path)}).json()
    assert [d["name"] for d in r["dirs"]] == ["sub"] and "file.txt" not in json.dumps(r)
    monkeypatch.setattr("specpilot.routers.automation.settings", type("S", (), {"allow_local_repos": False})())
    assert client.get("/api/fs/browse").status_code == 403


def test_suggested_branch_is_valid():
    assert gitrepo.valid_branch(gitrepo.suggest_branch("Shop & Co. (new)!"))


@pytest.mark.parametrize("url,dev,expected", [("http://localhost:9/", True, "exploration"), ("", True, "code")])
def test_the_app_url_comes_before_the_dev_repo(client, tmp_path, monkeypatch, url, dev, expected):
    from specpilot.agents import exploration, requirements

    class Explorer:
        def __init__(self, *a, **k): ...
        def run(self, *a, **k):
            return {"pages": 1, "warnings": []}

    monkeypatch.setattr(exploration, "Explorer", Explorer)
    for name in ("run_from_exploration", "run_from_code"):
        monkeypatch.setattr(requirements, name, lambda *a, **k: {"count": 0, "warnings": []})
    pid = project(client, app_url=url)
    if url:
        with session_scope() as s:
            s.add(PageObject(project_id=pid, name="Home", url=url, path="", code="", elements=[]))
        client.post(f"/api/projects/{pid}/environments", json={"name": "QA", "base_url": url, "kind": "qa"})
    dev_repo(client, pid, tmp_path)
    r = client.post(f"/api/projects/{pid}/autogen", json={"auto_approve": False, "panel": False})
    assert r.status_code == 200, r.text
    for _ in range(200):
        j = client.get(f"/api/jobs/{r.json()['job_id']}").json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    with session_scope() as s:
        sources = (s.get(Project, pid).settings or {}).get("case_sources")
    assert sources == [expected], j["message"]
