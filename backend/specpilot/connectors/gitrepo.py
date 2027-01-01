"""Git work on the automation repository on this computer.

The repository can be a person's own working folder, so every step here is careful:
- nothing is discarded: no reset, no clean, no forced checkout, no forced push
- only the files AutoQA Studio wrote are added to a commit
- work does not start while the folder holds changes that are not committed
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

from .vcs import _auth_header

#: Output of tools that often sits untracked in a folder. It never blocks the work.
TOOL_OUTPUT = re.compile(r"(^|/)(node_modules|\.venv|venv|test-results|playwright-report|reports|target|build|dist|\.autoqa|__pycache__|\.pytest_cache|\.gradle|\.idea|\.vscode|\.DS_Store)(/|$)")
#: Files AutoQA Studio keeps in the folder for itself. They are hidden from Git in this clone only.
OWN_FILES = (".autoqa/", ".autoqa-layout", ".specpilot-base")


class GitError(RuntimeError):
    pass


def git(root: Path | None, *args: str, provider: str = "", token: str = "", ok: tuple[int, ...] = (0,), timeout: int = 900) -> str:
    """Run git with the person's own settings and sign-in. It never waits for typed input."""
    if not shutil.which("git"):
        raise GitError("Git is not installed on this computer. Install Git, then try again.")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": os.environ.get("GIT_ASKPASS", "echo")}
    if token and provider:
        # Through the environment, so the token is not visible in the list of running programs.
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="http.extraHeader", GIT_CONFIG_VALUE_0=_auth_header(provider, token))
    try:
        r = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"Git took too long ({args[0]}).") from exc
    if r.returncode not in ok:
        text = (r.stderr or r.stdout).strip()
        raise GitError(f"Git could not finish '{args[0]}': {(text.replace(token, '[TOKEN]') if token else text)[-600:]}")
    return r.stdout


def is_repo(root: Path) -> bool:
    try:
        return root.is_dir() and git(root, "rev-parse", "--is-inside-work-tree", ok=(0, 128)).strip() == "true"
    except GitError:
        return False


def has_commits(root: Path) -> bool:
    return bool(git(root, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1, 128)).strip())


def current_branch(root: Path) -> str:
    """The branch open now. Empty when the folder is not on a branch."""
    return git(root, "symbolic-ref", "--short", "-q", "HEAD", ok=(0, 1)).strip()


def head(root: Path, ref: str = "HEAD") -> str:
    return git(root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}", ok=(0, 1, 128)).strip()


def branch_exists(root: Path, name: str) -> bool:
    return bool(git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}", ok=(0, 1, 128)).strip())


def remote_branch(root: Path, name: str) -> str:
    return git(root, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{name}", ok=(0, 1, 128)).strip()


def remote_url(root: Path) -> str:
    """The address of origin, without a name or password that may be written in it."""
    return re.sub(r"(?<=://)[^/@]+@", "", git(root, "remote", "get-url", "origin", ok=(0, 2, 128)).strip()) if is_repo(root) else ""


def default_branch(root: Path) -> str:
    ref = git(root, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD", ok=(0, 1, 128)).strip()
    return ref.removeprefix("origin/") or next((b for b in ("main", "master") if branch_exists(root, b) or remote_branch(root, b)), current_branch(root))


def changed_files(root: Path, ignore: set[str] | None = None) -> list[str]:
    """Files with changes that are not committed, as paths from ``root``. Tool output that is not tracked does not count."""
    prefix = git(root, "rev-parse", "--show-prefix").strip()
    items = git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--", ".").split("\0")
    out, skip = [], False
    for item in items:
        if skip or not item:
            skip = False
            continue
        code, path = item[:2], item[3:]
        skip = code[0] in "RC"  # the next entry is the old name
        rel = path.removeprefix(prefix)
        if code == "??" and (TOOL_OUTPUT.search(rel) or rel in OWN_FILES) or (ignore and rel in ignore):
            continue
        out.append(rel)
    return sorted(out)


def valid_branch(name: str) -> bool:
    if not name or name.startswith("-") or len(name) > 200:
        return False
    try:
        git(None, "check-ref-format", "--branch", name)
        return True
    except GitError:
        return False


def suggest_branch(project: str) -> str:
    return f"autoqa/{re.sub(r'[^a-z0-9]+', '-', project.lower()).strip('-')[:40] or 'tests'}-{date.today():%Y%m%d}"


def hide_own_files(root: Path) -> None:
    """Keep AutoQA Studio's own folder out of Git here, without touching the .gitignore of the repository."""
    path = Path(git(root, "rev-parse", "--git-path", "info/exclude").strip())
    path = path if path.is_absolute() else root / path
    have = path.read_text(encoding="utf-8") if path.exists() else ""
    missing = [x for x in OWN_FILES if x not in have.splitlines()]
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(have + ("" if not have or have.endswith("\n") else "\n") + "\n".join(missing) + "\n", encoding="utf-8")


def _identity(root: Path) -> list[str]:
    """The person's own Git name when there is one."""
    if git(root, "config", "user.email", ok=(0, 1)).strip() and git(root, "config", "user.name", ok=(0, 1)).strip():
        return []
    return ["-c", "user.name=AutoQA Studio", "-c", "user.email=autoqa-studio@users.noreply.local"]


def commit(root: Path, paths: list[str], message: str) -> str:
    """Commit only these files. Returns the new commit, or an empty string when nothing changed."""
    known = set(git(root, "ls-files", "-z", "--", ".").split("\0"))
    paths = [p for p in dict.fromkeys(paths) if (root / p).exists() or p in known]
    for i in range(0, len(paths), 200):
        part = paths[i : i + 200]
        ignored = set(git(root, "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", *[f":(literal){p}" for p in part]).split("\0"))
        keep = [f":(literal){p}" for p in part if p not in ignored]  # the repository's own .gitignore is respected
        if keep:
            git(root, "add", "-A", "--", *keep)
    staged = [p for p in git(root, "diff", "--cached", "--name-only", "-z", "--relative").split("\0") if p]
    mine = [p for p in staged if p in set(paths)]
    if not mine:
        return ""
    # Something the person staged meanwhile stays out of this commit.
    only = [] if set(staged) == set(mine) else ["--", *[f":(literal){p}" for p in mine]]
    git(root, *_identity(root), "commit", "-q", "-m", message, *only)
    return head(root)


def init(root: Path, message: str = "First commit") -> None:
    """Start Git in a folder. The first commit holds the files that are there now."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    hide_own_files(root)
    files = [p for p in git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0") if p and not TOOL_OUTPUT.search(p)]
    secret = [p for p in files if looks_secret(p)]
    files = [p for p in files if p not in secret]
    for i in range(0, len(files), 200):
        git(root, "add", "--", *[f":(literal){p}" for p in files[i : i + 200]])
    git(root, *_identity(root), "commit", "-q", "--allow-empty", "-m", message)


def looks_secret(path: str) -> bool:
    """A file that often holds passwords or keys. It is never put in the first commit."""
    return bool(re.search(r"(?i)(^|/)(\.env(\.(?!example|sample|template)[\w.-]+)?|[\w.-]*\.(pem|key|p12|pfx|jks|keystore)|id_(rsa|ed25519|ecdsa)|credentials\.json|secrets?\.(json|ya?ml|properties))$", path))


def clone(url: str, dest: Path, provider: str = "", token: str = "") -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    git(None, "clone", "-q", url, str(dest), provider=provider, token=token, timeout=1800)


def fetch(root: Path, provider: str = "", token: str = "") -> None:
    git(root, "fetch", "-q", "--prune", "origin", provider=provider, token=token)


def create_branch(root: Path, name: str, start: str = "") -> None:
    git(root, "checkout", "-q", "--no-track", "-b", name, *([start] if start else []))


def switch(root: Path, name: str) -> None:
    git(root, "checkout", "-q", name)


def merged(root: Path, branch: str, into: str) -> bool:
    """True when every commit of the branch is in the other one."""
    r = git(root, "rev-list", "--count", f"{into}..{branch}", ok=(0, 128)).strip()
    return r == "0"


def push(root: Path, branch: str, provider: str = "", token: str = "") -> None:
    git(root, "push", "-u", "origin", f"refs/heads/{branch}:refs/heads/{branch}", provider=provider, token=token)


def set_remote(root: Path, url: str) -> None:
    have = git(root, "remote").split()
    git(root, "remote", "set-url" if "origin" in have else "add", "origin", url)


def undo_files(root: Path, before: dict[str, str | None]) -> None:
    """Put back files AutoQA Studio changed in a task that was cancelled. Other files are not touched."""
    for rel, text in before.items():
        target = root / rel
        if text is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="")
