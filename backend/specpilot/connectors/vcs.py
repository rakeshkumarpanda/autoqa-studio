"""Version control connectors (plan 7.1).

Sign-in uses each provider's OAuth flow in the browser. AutoQA Studio never asks
for passwords. Tokens are stored encrypted. The dev repo is read only.
Generated code reaches the QA repo only through a pull request.
"""

from __future__ import annotations

import base64
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

import httpx

from ..config import settings

PROVIDERS = {
    "github": {
        "label": "GitHub",
        "authorize": "https://github.com/login/oauth/authorize",
        "token": "https://github.com/login/oauth/access_token",
        "scopes": "repo read:user",
        "user": "https://api.github.com/user",
        "basic_user": "x-access-token",
    },
    "gitlab": {
        "label": "GitLab",
        "authorize": "{host}/oauth/authorize",
        "token": "{host}/oauth/token",
        "scopes": "read_user read_repository write_repository api",
        "user": "{host}/api/v4/user",
        "basic_user": "oauth2",
    },
    "bitbucket": {
        "label": "Bitbucket",
        "authorize": "https://bitbucket.org/site/oauth2/authorize",
        "token": "https://bitbucket.org/site/oauth2/access_token",
        "scopes": "repository repository:write pullrequest:write account",
        "user": "https://api.bitbucket.org/2.0/user",
        "basic_user": "x-token-auth",
    },
    "azure": {
        "label": "Azure DevOps",
        "authorize": "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
        "scopes": "499b84ac-1321-427f-aa17-267ca6975798/.default offline_access",
        "user": "https://app.vssps.visualstudio.com/_apis/profile/profiles/me?api-version=7.1",
        "basic_user": "",
    },
}

_states: dict[str, dict] = {}


PUBLIC_HOSTS = {
    "github.com": "github",
    "www.github.com": "github",
    "gitlab.com": "gitlab",
    "www.gitlab.com": "gitlab",
    "bitbucket.org": "bitbucket",
    "www.bitbucket.org": "bitbucket",
    "dev.azure.com": "azure",
    "ssh.dev.azure.com": "azure",
}


def host_of(url: str) -> str:
    """Host, plus the port when it is not the standard HTTPS one, in lower case. Empty when the URL has no host."""
    u = urlparse(url if "://" in url else f"https://{url}")
    host = (u.hostname or "").lower().rstrip(".")
    try:
        port = u.port
    except ValueError:
        return ""
    return f"{host}:{port}" if host and port and port != 443 else host


def public_provider(host: str) -> str:
    """The provider that owns this exact public host, or an empty string."""
    if host.endswith(".visualstudio.com"):
        return "azure"
    return PUBLIC_HOSTS.get(host, "")


def detect_provider(url: str) -> str:
    # Self-managed hosts most often run GitLab. A saved token is still only sent to the host it was added for.
    return public_provider(host_of(url)) or "gitlab"


def account_matches(provider: str, account_host: str, url: str) -> bool:
    """True when a saved token may be sent to this repository URL. Lookalike and unknown hosts never match."""
    if not url.lower().startswith("https://"):
        return False
    host = host_of(url)
    if not host:
        return False
    owner = public_provider(host)
    if owner:
        return owner == provider and (provider != "gitlab" or host_of(account_host or "gitlab.com").removeprefix("www.") == "gitlab.com")
    # A self-managed server: only the exact host the token was added for. The other providers have no self-managed API here.
    return provider == "gitlab" and bool(account_host) and host_of(account_host) == host


def redirect_uri(provider: str) -> str:
    return f"{settings.public_url}/api/vcs/callback/{provider}"


def authorize_url(provider: str, host: str = "https://gitlab.com") -> str:
    cfg = PROVIDERS[provider]
    client_id, _ = settings.oauth(provider)
    if not client_id:
        raise ValueError(f"{cfg['label']} OAuth app is not configured. Set SPECPILOT_{provider.upper()}_CLIENT_ID and SPECPILOT_{provider.upper()}_CLIENT_SECRET.")
    state = secrets.token_urlsafe(24)
    _states[state] = {"provider": provider, "host": host, "created": time.time()}
    params = {"client_id": client_id, "redirect_uri": redirect_uri(provider), "state": state, "response_type": "code", "scope": cfg["scopes"]}
    if provider == "bitbucket":
        params.pop("scope")
    return cfg["authorize"].format(host=host.rstrip("/")) + "?" + urlencode(params)


def exchange(provider: str, code: str, state: str) -> dict:
    info = _states.pop(state, None)
    if not info or info["provider"] != provider or time.time() - info["created"] > 900:
        raise ValueError("Sign-in expired or the state did not match. Start again.")
    cfg = PROVIDERS[provider]
    client_id, client_secret = settings.oauth(provider)
    data = {"client_id": client_id, "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri(provider), "grant_type": "authorization_code"}
    if provider == "azure":
        data["scope"] = cfg["scopes"]
    auth = (client_id, client_secret) if provider == "bitbucket" else None
    r = httpx.post(cfg["token"].format(host=info["host"].rstrip("/")), data=data, headers={"Accept": "application/json"}, auth=auth, timeout=30)
    r.raise_for_status()
    tok = r.json()
    if "access_token" not in tok:
        raise ValueError(tok.get("error_description") or "Token exchange failed")
    user = whoami(provider, tok["access_token"], info["host"])
    return {"token": tok["access_token"], "refresh_token": tok.get("refresh_token"), "username": user, "host": info["host"], "scopes": tok.get("scope", "")}


def whoami(provider: str, token: str, host: str = "https://gitlab.com") -> str:
    cfg = PROVIDERS[provider]
    r = httpx.get(cfg["user"].format(host=host.rstrip("/")), headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=30)
    if r.status_code >= 400:
        raise ValueError(f"{cfg['label']} rejected the token ({r.status_code})")
    j = r.json()
    return j.get("login") or j.get("username") or j.get("nickname") or j.get("displayName") or j.get("emailAddress") or ""


def _auth_header(provider: str, token: str) -> str:
    user = PROVIDERS[provider]["basic_user"]
    raw = f"{user}:{token}" if user else f":{token}"
    return "Authorization: Basic " + base64.b64encode(raw.encode()).decode()


def _git(args: list[str], cwd: Path | None, provider: str | None, token: str | None, timeout: int = 900) -> str:
    cmd = ["git"]
    if token and provider:
        cmd += ["-c", f"http.extraHeader={_auth_header(provider, token)}"]
    cmd += args
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"})
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).replace(token or "\x00", "[TOKEN]")
        raise RuntimeError(f"git {args[0]} failed: {msg[-800:]}")
    return r.stdout


def clone(url: str, dest: Path, provider: str, token: str | None, branch: str = "") -> Path:
    local = url.startswith("file://") and settings.allow_local_repos
    if not re.match(r"^https://", url) and not local:
        raise ValueError("Use the HTTPS clone URL of the repository")
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if local:
        raw = url[len("file://"):]
        if re.match(r"^/[A-Za-z]:", raw):  # file:///C:/path on Windows
            raw = raw[1:]
        src = Path(raw)
        if src.is_dir() and not (src / ".git").exists():
            # A plain local folder (no Git history): copy it as it is.
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".venv"))
            return dest
    args = ["clone", "--depth", "1"]
    if branch:
        args += ["--branch", branch]
    if local:
        args = ["clone"] + (["--branch", branch] if branch else [])
    args += [url, str(dest)]
    _git(args, None, provider, token)
    return dest


def repo_slug(url: str) -> tuple[str, str]:
    path = urlparse(url).path.strip("/").removesuffix(".git")
    parts = path.split("/")
    return "/".join(parts[:-1]), parts[-1]


def push_branch(repo_dir: Path, files_root: Path, files: list[str], branch: str, message: str, provider: str, token: str) -> None:
    _git(["checkout", "-B", branch], repo_dir, None, None)
    for rel in files:
        src = files_root / rel
        dst = repo_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    _git(["add", "-A"], repo_dir, None, None)
    _git(["-c", "user.name=AutoQA Studio", "-c", "user.email=specpilot@users.noreply.local", "commit", "-m", message], repo_dir, None, None)
    _git(["push", "-u", "origin", branch], repo_dir, provider, token)


def default_branch(provider: str, url: str, token: str) -> str:
    owner, name = repo_slug(url)
    h = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    try:
        if provider == "github":
            return httpx.get(f"https://api.github.com/repos/{owner}/{name}", headers=h, timeout=30).json().get("default_branch", "main")
        if provider == "gitlab":
            host = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
            return httpx.get(f"{host}/api/v4/projects/{quote(owner + '/' + name, safe='')}", headers=h, timeout=30).json().get("default_branch", "main")
        if provider == "bitbucket":
            return httpx.get(f"https://api.bitbucket.org/2.0/repositories/{owner}/{name}", headers=h, timeout=30).json().get("mainbranch", {}).get("name", "main")
    except httpx.HTTPError:
        pass
    return "main"


def create_pull_request(provider: str, url: str, token: str, branch: str, base: str, title: str, body: str) -> str:
    owner, name = repo_slug(url)
    h = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if provider == "github":
        r = httpx.post(f"https://api.github.com/repos/{owner}/{name}/pulls", headers=h, json={"title": title, "head": branch, "base": base, "body": body}, timeout=30)
        r.raise_for_status()
        return r.json()["html_url"]
    if provider == "gitlab":
        host = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
        r = httpx.post(f"{host}/api/v4/projects/{quote(owner + '/' + name, safe='')}/merge_requests", headers=h, json={"title": title, "source_branch": branch, "target_branch": base, "description": body}, timeout=30)
        r.raise_for_status()
        return r.json()["web_url"]
    if provider == "bitbucket":
        r = httpx.post(f"https://api.bitbucket.org/2.0/repositories/{owner}/{name}/pullrequests", headers=h, json={"title": title, "source": {"branch": {"name": branch}}, "destination": {"branch": {"name": base}}, "description": body}, timeout=30)
        r.raise_for_status()
        return r.json()["links"]["html"]["href"]
    if provider == "azure":
        # https://dev.azure.com/{org}/{project}/_git/{repo}
        m = re.match(r"https://dev\.azure\.com/([^/]+)/([^/]+)/_git/([^/]+)", url.removesuffix(".git"))
        if not m:
            raise ValueError("Azure DevOps URL must look like https://dev.azure.com/org/project/_git/repo")
        org, proj, repo = m.groups()
        r = httpx.post(
            f"https://dev.azure.com/{org}/{proj}/_apis/git/repositories/{repo}/pullrequests?api-version=7.1",
            headers=h, json={"sourceRefName": f"refs/heads/{branch}", "targetRefName": f"refs/heads/{base}", "title": title, "description": body}, timeout=30,
        )
        r.raise_for_status()
        return f"https://dev.azure.com/{org}/{proj}/_git/{repo}/pullrequest/{r.json()['pullRequestId']}"
    raise ValueError(f"Unknown provider {provider}")
