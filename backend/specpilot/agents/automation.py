"""Automation in the person's own repository or folder.

The order is fixed: the branch is created first, then the scripts are written and run. The run is repeated
until no test is flaky and no failure comes from the tests themselves, or nothing more can be fixed. Then the
app stops. A person reads the report, reviews the changes and pushes. Nothing is pushed by itself.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record
from ..config import settings
from ..connectors import gitrepo, vcs
from ..models import Environment, FrameworkProfile, PageObject, Project, Repository, Result, Run, Script, TestCase, VCSAccount, now
from ..security import read_secret
from . import execution, framework_analysis, scan, script_gen, standards_rules
from .triage import LABELS, TEST_SIDE, assertions_preserved

MAX_ROUNDS = 3


def config(project: Project) -> dict:
    return dict((project.settings or {}).get("automation") or {})


def save(project: Project, **values) -> dict:
    new = {**config(project), **values}
    project.settings = {**(project.settings or {}), "automation": new}
    return new


def token_for(db: Session, url: str, account_id: int | None = None) -> tuple[str, str]:
    """(provider, token) for this address. A token is only used for the server it was saved for."""
    provider = vcs.detect_provider(url)
    rows = [db.get(VCSAccount, account_id)] if account_id else list(db.scalars(select(VCSAccount).order_by(VCSAccount.id.desc())))
    acct = next((a for a in rows if a and vcs.account_matches(a.provider, a.host, url)), None)
    return (acct.provider, read_secret(db, acct.token_secret_id) or "") if acct else (provider, "")


# --------------------------------------------------------------------------- choosing the repository


def clone_dir(project_id: int) -> Path:
    return settings.data_dir / "automation" / f"project-{project_id}"


def check_folder(path: str, mode: str) -> Path:
    """The folder a person chose, checked before anything is done with it."""
    if not settings.allow_local_repos:
        raise ValueError("This installation does not allow local folders. Use a repository link.")
    if not path.strip():
        raise ValueError("Choose a folder first.")
    root = Path(path.strip()).expanduser()
    if not root.is_absolute():
        raise ValueError("Give the full path of the folder.")
    root = root.resolve()
    data = settings.data_dir.resolve()
    if root == data or root.is_relative_to(data) or data.is_relative_to(root):
        raise ValueError("This folder belongs to AutoQA Studio itself. Choose another one.")
    if root in (Path(root.anchor), Path.home().resolve()):
        raise ValueError("Choose the project folder itself, not the whole drive or your home folder.")
    if mode == "folder":
        if not root.is_dir():
            raise ValueError(f"There is no folder at {root}.")
    elif root.exists() and (not root.is_dir() or any(p.name != ".DS_Store" for p in root.iterdir())):
        raise ValueError(f"{root} is not empty. Give the name of a new folder for the framework, or choose the option for an existing framework.")
    return root


def read_framework(db: Session, project: Project, root: Path) -> dict:
    """Read the whole framework and the written coding rules. Nothing in the folder is changed."""
    data = framework_analysis.analyse(root)
    docs = []
    from ..ingestion.documents import sections_to_text
    from ..models import Document

    for d in db.scalars(select(Document).where(Document.project_id == project.id, Document.role == "coding_rules")):
        docs.append((d.filename, sections_to_text(d.sections or [], with_refs=False)))
    rules = standards_rules.read(root, data, docs)
    data["rules"] = {k: rules[k] for k in ("documents", "written", "differences", "follow")}
    if data.get("tool"):
        for old in db.scalars(select(FrameworkProfile).where(FrameworkProfile.project_id == project.id)):
            db.delete(old)
        db.add(FrameworkProfile(project_id=project.id, source="repo", data=data, confirmed=False))
    save(project, rules=rules, empty=not data.get("tool"))
    return data


def connect(db: Session, project: Project, body: dict, progress=lambda p, m="": None) -> dict:
    """Set the automation repository: clone the link, or take the folder. Then read the framework in it."""
    old = config(project)
    mode = body["mode"]
    values = {"mode": mode, "url": "", "path": "", "base_branch": (body.get("base_branch") or "").strip(), "branch": (body.get("branch") or "").strip(), "account_id": body.get("account_id"),
              "phase": "idle", "branch_ready": False, "prev_branch": "", "stable": None, "unstable": [], "run_id": None, "pr_url": "", "pushed": "", "rules": {}, "empty": False, "git_init": False}
    if mode == "repo":
        url = body["url"].strip()
        root = clone_dir(project.id)
        provider, token = token_for(db, url, body.get("account_id"))
        same = old.get("mode") == "repo" and old.get("url") == url and gitrepo.is_repo(root)
        if same:
            progress(10, "Getting the latest state of the repository")
            gitrepo.fetch(root, provider, token)
        else:
            if root.exists():
                _keep_unpushed(root, old)
                shutil.rmtree(root)
            progress(10, "Cloning the automation repository")
            gitrepo.clone(url, root, provider, token)
        gitrepo.hide_own_files(root)
        values.update(url=url)
        if values["base_branch"] and not (gitrepo.remote_branch(root, values["base_branch"]) or gitrepo.branch_exists(root, values["base_branch"])):
            raise ValueError(f"The repository has no branch named {values['base_branch']}.")
        if same and old.get("branch_ready") and old.get("branch") == values["branch"]:
            values.update({k: old.get(k) for k in ("branch_ready", "prev_branch", "phase", "stable", "unstable", "run_id", "pr_url", "pushed")})
        elif gitrepo.has_commits(root):
            _open_base(root, values["base_branch"])
    elif mode == "folder":
        root = check_folder(body["path"], mode)
        if not gitrepo.is_repo(root):
            if not body.get("allow_git_init"):
                raise ValueError("NEEDS_GIT")
            progress(10, "Setting up Git in the folder")
            gitrepo.init(root, "First commit of the automation project")
            values["git_init"] = True
        gitrepo.hide_own_files(root)
        values.update(path=str(root), url=gitrepo.remote_url(root))
        if old.get("path") == str(root) and old.get("branch_ready") and old.get("branch") == values["branch"]:
            values.update({k: old.get(k) for k in ("branch_ready", "prev_branch", "phase", "stable", "unstable", "run_id", "pr_url", "pushed")})
    else:
        root = check_folder(body["path"], mode) if not (old.get("mode") == "new" and old.get("workspace") == str(Path(body["path"]).expanduser().resolve())) else Path(old["workspace"])
        values.update(path=str(root), url=(body.get("url") or "").strip())
        if old.get("workspace") == str(root) and old.get("branch_ready") and old.get("branch") == values["branch"]:
            values.update({k: old.get(k) for k in ("branch_ready", "prev_branch", "phase", "stable", "unstable", "run_id", "pr_url", "pushed")})
    if old.get("workspace") != str(root):
        # Scripts of another folder are not part of this one. Their files stay where they are.
        for s in db.scalars(select(Script).where(Script.project_id == project.id)):
            db.delete(s)
    save(project, **values, workspace=str(root))
    for r in db.scalars(select(Repository).where(Repository.project_id == project.id, Repository.role == "qa")):
        db.delete(r)
    db.flush()
    if mode == "new":
        for old_profile in db.scalars(select(FrameworkProfile).where(FrameworkProfile.project_id == project.id, FrameworkProfile.source == "repo")):
            db.delete(old_profile)
        db.flush()
        return {"mode": mode, "workspace": str(root)}
    progress(55, "Reading the framework and its coding rules")
    data = read_framework(db, project, root)
    db.add(Repository(project_id=project.id, role="qa", provider=vcs.detect_provider(values["url"]) if values["url"].startswith("https://") else "local", url=values["url"] or root.as_uri(), branch=values["base_branch"],
                      account_id=values["account_id"], local_path=str(root), status="indexed", index={"file_count": data["file_count"]}, indexed_at=now()))
    db.flush()
    return {"mode": mode, "workspace": str(root), "tool": data.get("tool"), "language": data.get("language"), "page_objects": len(data.get("page_objects", [])), "differences": len(data["rules"]["differences"])}


def _keep_unpushed(root: Path, old: dict) -> None:
    """A clone that holds work nobody pushed is not thrown away."""
    branch = old.get("branch") or ""
    if old.get("branch_ready") and gitrepo.is_repo(root) and gitrepo.branch_exists(root, branch) and gitrepo.head(root, f"refs/heads/{branch}") != gitrepo.remote_branch(root, branch):
        raise ValueError(f"The branch {branch} in the current automation repository is not pushed yet. Push it first, then change the repository.")


def _open_base(root: Path, base: str) -> None:
    """Show the files of the base branch in our own clone, so the right framework is read."""
    want = base or gitrepo.default_branch(root)
    if gitrepo.current_branch(root) == want:
        if gitrepo.remote_branch(root, want):
            gitrepo.git(root, "merge", "-q", "--ff-only", f"refs/remotes/origin/{want}")
        return
    if gitrepo.branch_exists(root, want):
        gitrepo.switch(root, want)
    else:
        gitrepo.git(root, "checkout", "-q", "-b", want, "--track", f"origin/{want}")


# --------------------------------------------------------------------------- may it start


def own_paths(db: Session, project: Project) -> list[str]:
    return [s.path for s in db.scalars(select(Script).where(Script.project_id == project.id))]


def blockers(db: Session, project: Project) -> list[dict]:
    """What has to happen before automation can start, in the order a person does it."""
    out = []
    cfg = config(project)
    cases = scan.approved_cases(db, project.id)
    undecided = [c for c in db.scalars(select(TestCase).where(TestCase.project_id == project.id, TestCase.decision == ""))]
    if not cases or undecided:
        out.append({"step": "test_cases", "text": f"{len(undecided)} test case(s) still need your decision." if undecided else "Approve the test cases first."})
    s = scan.state(db, project)
    if s["status"] not in ("not_needed", "done") and cases and not undecided:
        out.append({"step": "scan", "text": {
            "running": "The dev repo scan is running.", "review": f"{s['open_issues']} issue(s) from the dev repo scan wait for you to confirm or reject.",
            "failed": f"The dev repo scan did not finish: {s['message']}"}.get(s["status"], s["message"] or "The dev repo scan has not run yet.")})
    if not cfg.get("mode"):
        out.append({"step": "setup", "text": "Choose the automation repository or folder."})
    elif not cfg.get("branch"):
        out.append({"step": "setup", "text": "Give the branch a name."})
    fp = script_gen.active_profile(db, project)
    if not fp:
        out.append({"step": "framework", "text": "Choose the framework to create."})
    elif not fp.confirmed:
        out.append({"step": "framework", "text": "Check what was found in the framework and confirm it." if fp.source == "repo" else "Confirm the framework."})
    return out


# --------------------------------------------------------------------------- the branch


class Dirty(ValueError):
    def __init__(self, files: list[str]):
        self.files = files
        more = f" and {len(files) - 15} more" if len(files) > 15 else ""
        super().__init__("The folder has changes that are not committed, so nothing was touched. Commit or stash them, then start again. Changed files: " + ", ".join(files[:15]) + more)


def _pr_merged(cfg: dict, token: str) -> bool:
    """Ask the server whether the pull request of the branch was merged. Unknown counts as no."""
    url = cfg.get("pr_url") or ""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        if token and (m := re.match(r"https://github\.com/([^/]+/[^/]+)/pull/(\d+)", url)):
            return bool(httpx.get(f"https://api.github.com/repos/{m.group(1)}/pulls/{m.group(2)}", headers=headers, timeout=20).json().get("merged"))
        if token and (m := re.match(r"(https://[^/]+)/(.+?)/-/merge_requests/(\d+)", url)) and vcs.host_of(m.group(1)) == vcs.host_of(cfg.get("url") or ""):
            return httpx.get(f"{m.group(1)}/api/v4/projects/{m.group(2).replace('/', '%2F')}/merge_requests/{m.group(3)}", headers=headers, timeout=20).json().get("state") == "merged"
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    return False


def prepare_branch(db: Session, project: Project, undo: list | None = None) -> str:
    """Make sure the chosen branch exists on this computer and is open, before any script is written."""
    cfg = config(project)
    root, name = Path(cfg["workspace"]), cfg["branch"]
    undo = undo if undo is not None else []
    if not gitrepo.valid_branch(name):
        raise ValueError(f"Git does not accept the branch name {name!r}. Use letters, numbers, dashes and slashes, without spaces.")
    if cfg["mode"] == "new" and not gitrepo.is_repo(root):
        _create_framework(db, project, root, undo)
    provider, token = token_for(db, cfg["url"], cfg.get("account_id")) if (cfg.get("url") or "").startswith("https://") else ("", "")
    here = gitrepo.current_branch(root)
    dirty = gitrepo.changed_files(root, set(own_paths(db, project)) if here == name and cfg.get("branch_ready") else None)
    if dirty:
        raise Dirty(dirty)
    if cfg["mode"] == "repo":
        gitrepo.fetch(root, provider, token)
    exists = gitrepo.branch_exists(root, name)
    if exists and not cfg.get("branch_ready"):
        raise ValueError(f"A branch named {name} is already there. Give another name, so nobody's work gets mixed.")
    if not exists and cfg["mode"] == "repo" and gitrepo.remote_branch(root, name):
        raise ValueError(f"The repository already has a branch named {name}. Give another name, so nobody's work gets mixed.")
    if exists:
        base = cfg.get("base_used") or gitrepo.default_branch(root)
        into = f"refs/remotes/origin/{base}" if gitrepo.remote_branch(root, base) else ""
        ahead = gitrepo.head(root, f"refs/heads/{name}") != cfg.get("base_commit")
        if cfg.get("pushed") and ahead and (into and gitrepo.merged(root, f"refs/heads/{name}", into) or _pr_merged(cfg, token)):
            raise ValueError(f"The branch {name} was already merged. Give a new branch name for the next scripts.")
        if here != name:
            gitrepo.switch(root, name)
        return name
    if cfg["mode"] == "repo":
        base = cfg.get("base_branch") or gitrepo.default_branch(root)
        start = f"refs/remotes/origin/{base}" if gitrepo.remote_branch(root, base) else base if gitrepo.branch_exists(root, base) else ""
    else:
        # A local folder: from the branch that is open now, unless another one was given.
        base = cfg.get("base_branch") or here
        start = base if cfg.get("base_branch") else ""
        if start and not gitrepo.branch_exists(root, start):
            raise ValueError(f"The folder has no branch named {start}.")
    if not gitrepo.has_commits(root):
        gitrepo.git(root, *gitrepo._identity(root), "commit", "-q", "--allow-empty", "-m", "First commit")
    back = here or gitrepo.head(root)
    gitrepo.create_branch(root, name, start)

    def drop() -> None:
        gitrepo.switch(root, back)
        gitrepo.git(root, "branch", "-d", name, ok=(0, 1))

    undo.append(drop)
    save(project, branch_ready=True, prev_branch=here, base_used=base, base_commit=gitrepo.head(root), pushed="", pr_url="")
    record(db, "automation_branch_created", project.id, actor="agent", branch=name, base=base)
    return name


def _create_framework(db: Session, project: Project, root: Path, undo: list) -> None:
    """New framework: write it, and commit it on main before the branch for the scripts is made."""
    from ..framework_builder.project import prepare_profile, project_framework, standard_supported
    from ..generators.scaffold import scaffold

    fp = script_gen.active_profile(db, project)
    profile = {**fp.data, "app_type": project.app_type, "scaffold": True, "login": (project.settings or {}).get("login_flow") or {}}
    existed = root.exists()
    root.mkdir(parents=True, exist_ok=True)

    def clear() -> None:
        for child in list(root.iterdir()):  # the folder was new or empty before this step
            shutil.rmtree(child, ignore_errors=True) if child.is_dir() and not child.is_symlink() else child.unlink(missing_ok=True)
        if not existed:
            root.rmdir()

    undo.append(clear)
    if project.app_type in ("web", "both") and standard_supported(profile):
        profile = prepare_profile(profile)
        envs = list(db.scalars(select(Environment).where(Environment.project_id == project.id)))
        files = project_framework(profile, project.name, project.app_url or next((e.base_url for e in envs if e.kind != "production"), ""))
        (root / ".autoqa-layout").write_text("standard\n")
    else:
        files = scaffold(profile, project.name)
    script_gen.save_files(db, project, root, files, profile)
    gitrepo.init(root, f"Automation framework for {project.name}")
    if (config(project).get("url") or "").startswith("https://"):
        gitrepo.set_remote(root, config(project)["url"])


def check_open(project: Project) -> None:
    """A run needs the branch with the scripts to be open in the folder."""
    cfg = config(project)
    if cfg.get("workspace") and cfg.get("branch_ready"):
        here = gitrepo.current_branch(Path(cfg["workspace"]))
        if here != cfg["branch"]:
            raise ValueError(f"The folder is on the branch {here or 'of a single commit'}, and the scripts are on {cfg['branch']}. Open {cfg['branch']} in the folder, then run again.")


# --------------------------------------------------------------------------- write, run, repeat, stop


def write_scripts(db: Session, project: Project, ai, ctx, progress) -> dict:
    """Create the branch, then the page objects and the tests, and commit them on that branch."""
    cfg = config(project)
    root = Path(cfg["workspace"])
    undo: list = []

    def undo_all() -> None:
        for step in reversed(undo):
            step()

    if ctx:
        ctx.on_cancel(undo_all)
    try:
        progress(2, f"Creating the branch {cfg['branch']}")
        prepare_branch(db, project, undo)
        before = {p: script_gen._read(root / p) for p in own_paths(db, project)}
        seen = {p for p in _tracked(root)}
        undo.append(lambda: _put_back(root, before, seen))
        res = script_gen.generate(db, project, ai, lambda p, m="": progress(4 + int(p * 0.3) if p >= 0 else p, m))
        paths = [*own_paths(db, project), *res["removed"], *res["changed"]]
        commit = gitrepo.commit(root, paths, f"Add automated tests for {project.name}\n\nWritten by AutoQA Studio from the approved test cases.")
    except BaseException as exc:
        if not ctx or isinstance(exc, Exception):
            undo_all()
            undo.clear()
        raise
    save(project, last_commit=commit or config(project).get("last_commit", ""))
    db.commit()
    undo.clear()  # the branch and the scripts are complete and saved. A cancel during the run keeps them
    if ctx:
        ctx.kept = f"The branch {cfg['branch']} and its scripts were kept."
    return res


def _tracked(root: Path) -> list[str]:
    return [p for p in gitrepo.git(root, "ls-files", "-z", "--", ".").split("\0") if p]


def _put_back(root: Path, before: dict[str, str | None], tracked: set[str]) -> None:
    """Undo an unfinished writing step: our files get their earlier text, new ones go, files of the repository come back from Git."""
    now_dirty = gitrepo.changed_files(root)
    for rel in now_dirty:
        if rel in before:
            gitrepo.undo_files(root, {rel: before[rel]})
        elif rel in tracked:
            gitrepo.git(root, "checkout", "-q", "HEAD", "--", f":(literal){rel}")
        else:
            (root / rel).unlink(missing_ok=True)
            for parent in (root / rel).parents:
                if parent == root or not parent.is_relative_to(root) or any(parent.iterdir()):
                    break
                parent.rmdir()


def start(db: Session, project: Project, ai, ctx, options: dict, progress) -> dict:
    """The whole automation step. It ends when the report is ready for a person."""
    stop = blockers(db, project)
    if stop:
        raise ValueError(stop[0]["text"])
    save(project, phase="running", stable=None, unstable=[])
    db.commit()
    try:
        written = write_scripts(db, project, ai, ctx, progress)
        out = stabilise(db, project, ai, ctx, options, progress)
    except BaseException:
        db.rollback()
        save(project, phase="idle")
        db.commit()
        raise
    if ctx:
        ctx.undo.clear()
        ctx.kept = "The automation was already finished, so its branch, scripts and report were kept."
    return {**out, "files": written["files"], "changed_files": written["changed"], "warnings": written["warnings"], "branch": config(project)["branch"]}


def stabilise(db: Session, project: Project, ai, ctx, options: dict, progress) -> dict:
    """Run, repeat what failed, fix causes on the test side, and run again until the result can be trusted."""
    check_open(project)
    root = script_gen.workspace(project)
    rounds, run_id = [], None
    for n in range(1, MAX_ROUNDS + 1):
        run = Run(project_id=project.id, environment_id=options.get("environment_id"), reruns=options.get("reruns", 3), status="queued")
        db.add(run)
        db.commit()
        run_id = run.id
        if ctx:
            ctx.on_cancel(lambda r=run_id: execution.remove_run(r))
        low = 36 + (n - 1) * 20
        try:
            execution.execute(db, project, run, ai, install=n == 1 and options.get("install", True), unattended=options.get("unattended", False), confirm=True,
                              progress=lambda p, m="", low=low, n=n: progress(low + int(p * 0.2) if p >= 0 else p, f"Round {n}: {m}" if m else ""))
        except Exception:
            run.status = "failed"
            db.commit()
            raise
        results = list(db.scalars(select(Result).where(Result.run_id == run.id)))
        bad = [r for r in results if r.status == "flaky" or r.classification in TEST_SIDE or r.classification == "locator_issue"]
        fixed = [r.test_name for r in bad if r.fixed] + repair(db, project, [r for r in bad if not r.fixed], ai)
        if fixed:
            gitrepo.commit(root, own_paths(db, project), f"Fix {len(fixed)} test(s) after run {run.id}\n\nOnly test-side causes were changed. Expected results stayed as approved.")
        rounds.append({"round": n, "run_id": run.id, "unstable": [r.test_name for r in bad], "fixed": fixed})
        db.commit()
        if not bad or not fixed and not (n == 1 and any(r.status == "flaky" for r in bad)):
            break
    # A failure of the environment says nothing about the app either, so the result is not trusted.
    bad = bad + [r for r in results if r not in bad and r.classification in ("environment_issue", "blocked") and r.status not in ("skipped", "not_verified")]
    unstable = [{"test": r.test_name, "why": "Flaky: " + (r.reason or "it failed and then passed") if r.status == "flaky" else f"{LABELS.get(r.classification, r.classification)}: {r.reason}"} for r in bad]
    run = db.get(Run, run_id)
    run.summary = {**(run.summary or {}), "rounds": rounds, "stable": not unstable and bool((run.summary or {}).get("tests_ran"))}
    save(project, phase="review", run_id=run_id, stable=run.summary["stable"], unstable=unstable[:200])
    record(db, "automation_ready_for_review", project.id, actor="agent", run_id=run_id, stable=run.summary["stable"])
    db.commit()
    return {"run_id": run_id, "stable": run.summary["stable"], "unstable": len(unstable), "rounds": len(rounds), "summary": run.summary}


def repair(db: Session, project: Project, results: list[Result], ai) -> list[str]:
    """Let the AI fix tests that fail because of the test itself. Checks and expected results must stay the same."""
    if not results or ai.is_offline("failure_triage"):
        return []
    root, fixed = script_gen.workspace(project), []
    scripts = list(db.scalars(select(Script).where(Script.project_id == project.id, Script.kind == "web")))
    by_file: dict[int, list[Result]] = {}
    for r in results:
        key = execution.case_key(r.test_name)
        hit = next((s for s in scripts if key and key in (s.test_case_keys or [])), None)
        if hit:
            by_file.setdefault(hit.id, []).append(r)
    rules = (config(project).get("rules") or {}).get("text", "")
    pages = {p.path: p.code for p in db.scalars(select(PageObject).where(PageObject.project_id == project.id))}
    for s in scripts:
        mine = by_file.get(s.id)
        code = script_gen._read(root / s.path)
        if not mine or code is None:
            continue
        failures = "\n\n".join(f"{r.test_name}\nStatus: {r.status}\nReason: {r.reason}\n{r.message[:2500]}" for r in mine[:8])
        try:
            ans = ai.complete_json(
                "failure_triage",
                "You fix automated tests that are flaky or fail because of the test itself, for example a missing wait or wrong test data. Never remove, weaken or change a check or an expected result. "
                "Never add a fixed sleep or skip a test. Return JSON {\"code\": \"<full file content>\", \"note\": str}, or {} when the cause is not in this file.",
                f"Coding rules:\n{rules[:6000]}\n\nPage objects:\n{str(pages)[:20000]}\n\nFailures:\n{failures}\n\nFile {s.path}:\n{code}", offline=lambda: {})
        except Exception as exc:  # noqa: BLE001
            for r in mine:
                r.fix_note = f"A fix was not possible: {exc}"[:1000]
            continue
        new = (ans or {}).get("code") if isinstance(ans, dict) else ""
        if not new or new == code:
            continue
        ok, missing = assertions_preserved(code, new)
        skips = re.compile(r"\.skip\(|\.fixme\(|mark\.skip|enabled\s*=\s*false|@Disabled|waitForTimeout|time\.sleep|Thread\.sleep|cy\.wait\(\d")
        if not ok or len(skips.findall(new)) > len(skips.findall(code)):
            for r in mine:
                r.fix_note = f"A suggested fix was refused, because it would change a check: {missing[:2]}" if not ok else "A suggested fix was refused, because it would skip a test or add a fixed wait."
            continue
        script_gen.write_text(root / s.path, new)
        check = script_gen.syntax_check(root / s.path, {})
        if not check["ok"]:
            script_gen.write_text(root / s.path, code)
            continue
        s.code, s.quality = new, {**(s.quality or {}), "fixed_after_run": True}
        for r in mine:
            r.fixed, r.fix_note = True, f"Fixed in {s.path}: {(ans or {}).get('note', '')}"[:1000]
            fixed.append(r.test_name)
    db.flush()
    return fixed


# --------------------------------------------------------------------------- after the review


def push(db: Session, project: Project, url: str = "", open_pr: bool = False, title: str = "") -> dict:
    """Push the branch. Only ever called by the button a person presses after the review."""
    cfg = config(project)
    if not cfg.get("branch_ready"):
        raise ValueError("There is no branch with scripts yet.")
    root, branch = Path(cfg["workspace"]), cfg["branch"]
    check_open(project)
    if url.strip() and url.strip() != gitrepo.remote_url(root):
        if not re.match(r"^https://[^\s]+$", url.strip()):
            raise ValueError("Use the HTTPS link of the repository.")
        gitrepo.set_remote(root, url.strip())
        cfg = save(project, url=url.strip())
    remote = gitrepo.remote_url(root)
    if not remote:
        raise ValueError("The folder has no remote repository yet. Add its link, then push.")
    commit = gitrepo.commit(root, own_paths(db, project), "Changes after the review")
    provider, token = token_for(db, remote, cfg.get("account_id")) if remote.startswith("https://") else ("", "")
    gitrepo.push(root, branch, provider, token)
    out = {"branch": branch, "remote": remote, "pr_url": cfg.get("pr_url") or "", "note": ""}
    for s in db.scalars(select(Script).where(Script.project_id == project.id, Script.status == "draft")):
        s.status = "approved"  # the person reviewed and pushed them
    save(project, phase="pushed", pushed=gitrepo.head(root), last_commit=commit or cfg.get("last_commit", ""))
    record(db, "automation_branch_pushed", project.id, branch=branch, remote=remote)
    db.commit()
    if open_pr and not out["pr_url"]:
        if not token:
            out["note"] = "The branch is pushed. To open the pull request from here, sign in to this server in Settings."
        else:
            base = cfg.get("base_branch") or cfg.get("base_used") or vcs.default_branch(provider, remote, token)
            try:
                out["pr_url"] = vcs.create_pull_request(provider, remote, token, branch, base, title or f"Automated tests for {project.name}", _pr_text(db, project))
                save(project, pr_url=out["pr_url"])
                for s in db.scalars(select(Script).where(Script.project_id == project.id)):
                    s.status = "in_pr"
                record(db, "automation_pull_request_opened", project.id, url=out["pr_url"], branch=branch)
            except Exception as exc:  # noqa: BLE001 - the push worked, so say what is left
                out["note"] = f"The branch is pushed, but the pull request could not be opened: {str(exc)[:300]}"
    return out


def _pr_text(db: Session, project: Project) -> str:
    cfg = config(project)
    run = db.get(Run, cfg["run_id"]) if cfg.get("run_id") else None
    s = (run.summary if run else None) or {}
    changed = [x for x in db.scalars(select(Script).where(Script.project_id == project.id, Script.kind == "changed")) if (x.quality or {}).get("review") != "undone"]
    lines = [f"Automated tests for {project.name}, written by AutoQA Studio from the approved test cases.", "",
             f"- Last run: {s.get('passed', 0)} passed, {s.get('failed', 0)} failed, {s.get('flaky', 0)} flaky, {s.get('skipped', 0)} skipped, {s.get('not_verified', 0)} not verified"]
    if changed:
        lines += ["", "Existing files with additions (marked with a comment):"] + [f"- {x.path}: {(x.quality or {}).get('note', '')}" for x in changed]
    return "\n".join(lines)


def state(db: Session, project: Project) -> dict:
    """Everything the automation screen shows."""
    from ..models import Job

    cfg = config(project)
    job = db.scalar(select(Job).where(Job.project_id == project.id, Job.kind.in_(["automation", "automation_setup"]), Job.status.in_(["queued", "running", "waiting"])).order_by(Job.id.desc()))
    phase = cfg.get("phase") or "idle"
    if phase == "running" and not (job and job.kind == "automation"):
        phase = "idle"  # the app was closed during the work
    rules = cfg.pop("rules", None) or {}
    changed = [{"id": s.id, "path": s.path, "note": (s.quality or {}).get("note", ""), "review": (s.quality or {}).get("review", "waiting"), "cases": s.test_case_keys}
               for s in db.scalars(select(Script).where(Script.project_id == project.id, Script.kind == "changed").order_by(Script.path))]
    root = Path(cfg["workspace"]) if cfg.get("workspace") else None
    remote = gitrepo.remote_url(root) if root and root.is_dir() else ""
    return {**cfg, "phase": phase, "job_id": job.id if job else None, "suggested_branch": gitrepo.suggest_branch(project.name), "remote": remote, "blockers": blockers(db, project), "scan": scan.state(db, project),
            "changed_files": changed, "rules": {k: rules.get(k) for k in ("documents", "written", "differences")}, "local_allowed": settings.allow_local_repos}
