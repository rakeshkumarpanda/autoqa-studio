"""AI providers that use the user's own paid plan through the vendor's official CLI.

The user signs in once in the browser (Claude Pro or Max, ChatGPT Plus or Pro,
Google account). The vendor CLI keeps the sign-in on the user's computer.
AutoQA Studio never sees a password, token or API key: it only runs the CLI with a
prompt and reads the reply.

* ``claude_cli``: Claude Code CLI (``claude``), signed in with a Claude plan.
* ``codex_cli``: OpenAI Codex CLI (``codex``), signed in with a ChatGPT plan.
* ``gemini_cli``: Google Gemini CLI (``gemini``), signed in with a Google account.

Every call runs in an empty temporary folder with tools turned off or read-only,
so the model can only answer the prompt. It cannot run commands or change files.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from ..config import settings
from .base import ChatRequest, ChatResult, ModelInfo, Provider, ProviderError, estimate_tokens
from ..jobs import run_process

IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"

# Folder where AutoQA Studio installs the CLIs when the user clicks Install.
TOOLS_DIR = Path(os.environ.get("SPECPILOT_TOOLS_DIR", str(Path.home() / ".specpilot" / "tools")))

CLIS: dict[str, dict] = {
    "claude_cli": {
        "label": "Claude",
        "binary": "claude",
        "npm": "@anthropic-ai/claude-code",
        "plan": "Uses your Claude Pro or Max plan. Best for deep test design and code review.",
        "login": ["auth", "login", "--claudeai"],
        "models": ["sonnet", "opus", "haiku"],
        "model_labels": {"sonnet": "Sonnet (balanced)", "opus": "Opus (strongest)", "haiku": "Haiku (fastest)"},
        "effort": True,
        "strip_env": ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"],
    },
    "codex_cli": {
        "label": "ChatGPT",
        "binary": "codex",
        "npm": "@openai/codex",
        "plan": "Uses your ChatGPT Plus, Pro, Business or Edu plan.",
        "login": ["login"],
        "models": [""],
        "model_labels": {"": "Default"},
        "effort": True,
        "strip_env": ["OPENAI_API_KEY"],
    },
    "gemini_cli": {
        "label": "Gemini",
        "binary": "gemini",
        "npm": "@google/gemini-cli",
        "plan": "Uses your Google account. Free use each day, more with Google AI Pro.",
        "login": [],  # the first interactive start asks the user to pick "Sign in with Google"
        "models": ["", "pro", "flash"],
        "model_labels": {"": "Default", "pro": "Pro (strongest)", "flash": "Flash (fastest)"},
        "effort": False,
        "strip_env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    },
}


def _extra_dirs() -> list[str]:
    home = Path.home()
    dirs = [TOOLS_DIR / "bin", TOOLS_DIR, home / ".local" / "bin", home / ".claude" / "local", home / ".npm-global" / "bin",
            Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    if IS_WIN:
        appdata = os.environ.get("APPDATA")
        if appdata:
            dirs.append(Path(appdata) / "npm")
    return [str(d) for d in dirs if d.exists()]


def _path_env() -> str:
    return os.pathsep.join([*_extra_dirs(), os.environ.get("PATH", "")])


def find_binary(provider: str) -> str | None:
    return shutil.which(CLIS[provider]["binary"], path=_path_env())


def _env(provider: str) -> dict:
    env = {**os.environ, "PATH": _path_env(), "NO_COLOR": "1"}
    for k in CLIS[provider]["strip_env"]:
        env.pop(k, None)  # use the signed-in plan, not a pay-per-use key from the environment
    return env


def _run(args: list[str], provider: str, stdin: str = "", timeout: int = 60, cwd: str | None = None) -> subprocess.CompletedProcess:
    return run_process(args, input=stdin, capture_output=True, text=True, timeout=timeout, env=_env(provider), cwd=cwd,
                          encoding="utf-8", errors="replace")


def status(provider: str) -> dict:
    """Whether the CLI is installed and signed in. Never returns any credential."""
    info = CLIS[provider]
    out = {"id": provider, "label": info["label"], "plan": info["plan"], "installed": False, "signed_in": False, "detail": "not installed",
           "models": [{"id": m, "label": info["model_labels"].get(m, m)} for m in info["models"]], "effort": info["effort"],
           "can_install": bool(shutil.which("npm", path=_path_env())) or provider == "claude_cli"}
    exe = find_binary(provider)
    if not exe:
        return out
    out["installed"] = True
    try:
        if provider == "claude_cli":
            r = _run([exe, "auth", "status", "--json"], provider, timeout=30)
            data = json.loads(r.stdout or "{}")
            out["signed_in"] = bool(data.get("loggedIn"))
            out["detail"] = f"signed in ({data.get('authMethod', '')})" if out["signed_in"] else "installed, not signed in"
        elif provider == "codex_cli":
            r = _run([exe, "login", "status"], provider, timeout=30)
            text = (r.stdout + r.stderr).strip()
            out["signed_in"] = r.returncode == 0 and "not logged in" not in text.lower()
            out["detail"] = "signed in" if out["signed_in"] else "installed, not signed in"
        else:
            creds = Path.home() / ".gemini" / "oauth_creds.json"
            out["signed_in"] = creds.exists()
            out["detail"] = "signed in with Google" if out["signed_in"] else "installed, not signed in"
    except Exception as exc:  # noqa: BLE001 - report, never crash the settings page
        out["detail"] = f"could not check: {str(exc)[:200]}"
    return out


def _open_terminal(command: list[str], provider: str) -> bool:
    """Open a visible terminal window that runs the sign-in command."""
    exe_line = " ".join(f'"{c}"' if " " in c else c for c in command)
    path = _path_env()
    try:
        if IS_MAC:
            script = f'export PATH="{path}"; {exe_line}'.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{script}"', "-e", 'tell application "Terminal" to activate'])
            return True
        if IS_WIN:
            subprocess.Popen(["cmd", "/c", "start", "AutoQA Studio sign-in", "cmd", "/k", exe_line], env=_env(provider))
            return True
        for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "xterm"):
            t = shutil.which(term)
            if t:
                args = [t, "--", *command] if term == "gnome-terminal" else [t, "-e", exe_line]
                subprocess.Popen(args, env=_env(provider))
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def connect(provider: str) -> dict:
    """Start the vendor's own browser sign-in. The user signs in on the vendor's page."""
    exe = find_binary(provider)
    if not exe:
        return {"ok": False, "message": "Install it first."}
    cmd = [exe, *CLIS[provider]["login"]]
    if provider in ("claude_cli", "codex_cli"):
        # These open the browser themselves and wait for the sign-in to finish.
        log = settings.data_dir / f"signin-{provider}.log"
        try:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=open(log, "w"), stderr=subprocess.STDOUT, env=_env(provider),
                             start_new_session=not IS_WIN)
            return {"ok": True, "message": "Your browser is opening. Sign in there, then click Check again."}
        except Exception:  # noqa: BLE001 - fall back to a terminal window
            pass
    if _open_terminal(cmd, provider):
        hint = " In the window, pick Sign in with Google. When it says you are signed in, type /quit." if provider == "gemini_cli" else ""
        return {"ok": True, "message": "A sign-in window opened and your browser will follow." + hint + " Then click Check again."}
    return {"ok": False, "message": f"Could not open a sign-in window. Run {' '.join(cmd)} once, then click Check again."}


def install(provider: str) -> dict:
    """Install the official CLI into ~/.specpilot/tools in the background."""
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    log = open(settings.data_dir / f"install-{provider}.log", "w")
    npm = shutil.which("npm", path=_path_env())
    if npm:
        cmd = [npm, "install", "-g", "--prefix", str(TOOLS_DIR), CLIS[provider]["npm"]]
    elif provider == "claude_cli":
        cmd = (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "irm https://claude.ai/install.ps1 | iex"] if IS_WIN
               else ["bash", "-c", "curl -fsSL https://claude.ai/install.sh | bash"])
    else:
        return {"ok": False, "message": "This needs Node.js. Install it from https://nodejs.org, then click Install again."}
    subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=_env(provider))
    return {"ok": True, "message": "Installing in the background. This takes about a minute. Click Check again after that."}


class CliProvider(Provider):
    """Send prompts through the user's signed-in vendor CLI."""

    paid = False  # covered by the user's plan, no per-call bill

    def __init__(self, provider: str, options: dict | None = None):
        super().__init__("", None, options)
        self.provider = provider

    def list_models(self) -> list[ModelInfo]:
        info = CLIS[self.provider]
        return [ModelInfo(name=m or "default", context_window=200_000, effort_support=info["effort"], price_in_per_mtok=0.0, price_out_per_mtok=0.0)
                for m in info["models"]]

    def chat(self, req: ChatRequest) -> ChatResult:
        exe = find_binary(self.provider)
        if not exe:
            raise ProviderError(f"{CLIS[self.provider]['label']} is not installed on this computer.")
        model = "" if req.model in ("", "default") else req.model
        effort = "high" if req.effort == "max" else req.effort
        started = time.time()
        with tempfile.TemporaryDirectory(prefix="specpilot-ai-") as work:
            if self.provider == "claude_cli":
                args = [exe, "-p", "--output-format", "json", "--tools", "", "--no-session-persistence", "--setting-sources", "",
                        "--strict-mcp-config", "--system-prompt", req.system]
                if model:
                    args += ["--model", model]
                if effort:
                    args += ["--effort", effort]
                r = self._call(args, req.prompt, work)
                try:
                    data = json.loads(r.stdout)
                except json.JSONDecodeError as exc:
                    raise ProviderError(self._err(r), retryable=True) from exc
                if data.get("is_error"):
                    raise ProviderError(str(data.get("result") or "Claude returned an error")[:500], quota="limit" in str(data.get("result", "")).lower())
                usage = data.get("usage") or {}
                text = data.get("result") or ""
                return ChatResult(text=text, tokens_in=int(usage.get("input_tokens") or estimate_tokens(req.prompt)),
                                  tokens_out=int(usage.get("output_tokens") or estimate_tokens(text)), effort_applied=True,
                                  raw={"seconds": time.time() - started})
            if self.provider == "codex_cli":
                out_file = Path(work) / "reply.txt"
                args = [exe, "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-o", str(out_file)]
                if model:
                    args += ["-m", model]
                if effort:
                    args += ["-c", f"model_reasoning_effort={effort}"]
                r = self._call(args + ["-"], f"{req.system}\n\n{req.prompt}", work)
                text = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
                if r.returncode != 0 and not text:
                    raise ProviderError(self._err(r), retryable=True)
            else:
                args = [exe, "-p", "", "-o", "json", "--approval-mode", "plan"]
                if model:
                    args += ["-m", model]
                r = self._call(args, f"{req.system}\n\n{req.prompt}", work)
                try:
                    text = json.loads(r.stdout).get("response") or ""
                except json.JSONDecodeError:
                    text = r.stdout if r.returncode == 0 else ""
                if not text:
                    raise ProviderError(self._err(r), retryable=True)
        return ChatResult(text=text, tokens_in=estimate_tokens(req.system + req.prompt), tokens_out=estimate_tokens(text),
                          effort_applied=bool(effort) and CLIS[self.provider]["effort"], raw={"seconds": time.time() - started})

    def _call(self, args: list[str], stdin: str, cwd: str) -> subprocess.CompletedProcess:
        try:
            return _run(args, self.provider, stdin=stdin, timeout=int(self.options.get("timeout", 900)), cwd=cwd)
        except subprocess.TimeoutExpired as exc:
            raise ProviderError("The AI took too long to answer.", retryable=True) from exc

    def _err(self, r: subprocess.CompletedProcess) -> str:
        msg = (r.stderr or r.stdout or "").strip()[-500:] or f"exit code {r.returncode}"
        if any(w in msg.lower() for w in ("not logged in", "login", "sign in", "signed in", "unauthorized", "authenticat", "auth method")):
            return f"{CLIS[self.provider]['label']} is not signed in. Open AI settings and click Connect."
        return msg

    def test(self, model: str | None = None) -> dict:
        st = status(self.provider)
        if not st["installed"]:
            return {"ok": False, "models": 0, "message": "Not installed"}
        if not st["signed_in"]:
            return {"ok": False, "models": 0, "message": "Not signed in. Click Connect."}
        result = self.chat(ChatRequest(system="You are a connection test.", prompt="Reply with the single word OK.", model=model or "", effort="low", max_tokens=50))
        return {"ok": True, "models": len(CLIS[self.provider]["models"]), "model": model or "default", "reply": result.text.strip()[:200]}
