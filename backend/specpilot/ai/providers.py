"""Concrete AI providers.

* ``anthropic``: Claude through the official Anthropic Python SDK.
* ``openai_compatible``: any server that speaks the OpenAI chat completions
  API. Presets cover OpenAI, Google Gemini, Groq, OpenRouter, Mistral,
  DeepSeek, Ollama, LM Studio and self-hosted company models (vLLM, TGI).
* ``copilot``: GitHub Copilot through the GitHub Copilot SDK, billed to the
  signed-in user's Copilot plan.
* ``offline``: the built-in rule engine. It needs no key and lets every
  workflow run end to end for demos, tests and air-gapped installs.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time

import httpx

from .base import ChatRequest, ChatResult, ModelInfo, Provider, ProviderError

# Known prices in USD per million tokens. Users can edit prices in the catalog.
KNOWN_PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.0, 5.0),
}


def _price(name: str) -> tuple[float | None, float | None]:
    for key, value in KNOWN_PRICES.items():
        if name == key or name.startswith(key):
            return value
    return (None, None)


# --------------------------------------------------------------------------- Anthropic


class AnthropicProvider(Provider):
    paid = True
    # Effort maps to output_config.effort. "max" is passed through.
    EFFORT_MAP = {"low": "low", "medium": "medium", "high": "high", "max": "max"}

    def _client(self):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise ProviderError("The anthropic package is not installed") from exc
        kwargs = {"api_key": self.api_key}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        return anthropic, anthropic.Anthropic(**kwargs)

    def list_models(self) -> list[ModelInfo]:
        anthropic, client = self._client()
        try:
            out = []
            for m in client.models.list():
                pin, pout = _price(m.id)
                caps = getattr(m, "capabilities", None)
                out.append(
                    ModelInfo(
                        name=m.id,
                        context_window=int(getattr(m, "max_input_tokens", 0) or 0),
                        vision=True,
                        tool_use=True,
                        effort_support=bool(caps) or not m.id.startswith("claude-3"),
                        price_in_per_mtok=pin,
                        price_out_per_mtok=pout,
                    )
                )
            return out
        except anthropic.AuthenticationError as exc:
            raise ProviderError(f"Authentication failed: {exc}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"Cannot reach Anthropic: {exc}", retryable=True) from exc

    def chat(self, req: ChatRequest) -> ChatResult:
        anthropic, client = self._client()
        content: list[dict] = []
        for img in req.images:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(img).decode()}})
        content.append({"type": "text", "text": req.prompt})
        params: dict = {
            "model": req.model,
            "max_tokens": req.max_tokens,
            "system": req.system,
            "messages": [{"role": "user", "content": content}],
        }
        effort_applied = not req.model.startswith(("claude-3", "claude-haiku-4-5"))
        if effort_applied:
            params["thinking"] = {"type": "adaptive"}
            params["output_config"] = {"effort": self.EFFORT_MAP.get(req.effort, "medium")}
        try:
            with client.messages.stream(**params) as stream:
                msg = stream.get_final_message()
        except anthropic.RateLimitError as exc:
            raise ProviderError(f"Rate limited: {exc}", retryable=True, quota=True) from exc
        except anthropic.AuthenticationError as exc:
            raise ProviderError(f"Authentication failed: {exc}") from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError(f"Request rejected: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Anthropic error {exc.status_code}: {exc}", retryable=exc.status_code >= 500) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"Cannot reach Anthropic: {exc}", retryable=True) from exc
        if msg.stop_reason == "refusal":
            raise ProviderError("The model declined this request")
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        return ChatResult(text=text, tokens_in=msg.usage.input_tokens, tokens_out=msg.usage.output_tokens, effort_applied=effort_applied)


# --------------------------------------------------------------------------- OpenAI compatible

OPENAI_PRESETS: dict[str, dict] = {
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1", "paid": True, "effort": "reasoning_effort"},
    "gemini": {"label": "Google Gemini (free tier available)", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "paid": False, "effort": "reasoning_effort"},
    "groq": {"label": "Groq (free tier available)", "base_url": "https://api.groq.com/openai/v1", "paid": False, "effort": "tokens"},
    "openrouter": {"label": "OpenRouter (free and paid models)", "base_url": "https://openrouter.ai/api/v1", "paid": True, "effort": "tokens"},
    "mistral": {"label": "Mistral", "base_url": "https://api.mistral.ai/v1", "paid": True, "effort": "tokens"},
    "deepseek": {"label": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "paid": True, "effort": "tokens"},
    "ollama": {"label": "Ollama (local)", "base_url": "http://localhost:11434/v1", "paid": False, "effort": "tokens"},
    "lmstudio": {"label": "LM Studio (local)", "base_url": "http://localhost:1234/v1", "paid": False, "effort": "tokens"},
    "selfhosted": {"label": "Self-hosted company model (OpenAI compatible)", "base_url": "", "paid": False, "effort": "tokens"},
}

# Output length multipliers when a model has no native effort control.
TOKEN_SCALE = {"low": 0.4, "medium": 0.7, "high": 1.0, "max": 1.0}


class OpenAICompatibleProvider(Provider):
    def __init__(self, base_url: str = "", api_key: str | None = None, options: dict | None = None, preset: str = "selfhosted"):
        info = OPENAI_PRESETS.get(preset, OPENAI_PRESETS["selfhosted"])
        super().__init__(base_url or info["base_url"], api_key, options)
        self.preset = preset
        self.paid = bool(info["paid"])
        self.effort_mode = self.options.get("effort_mode", info["effort"])

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _check(self, resp: httpx.Response) -> dict:
        if resp.status_code == 429:
            raise ProviderError(f"Rate limited or quota exhausted: {resp.text[:300]}", retryable=True, quota=True)
        if resp.status_code >= 500:
            raise ProviderError(f"Server error {resp.status_code}: {resp.text[:300]}", retryable=True)
        if resp.status_code >= 400:
            raise ProviderError(f"Request failed {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def list_models(self) -> list[ModelInfo]:
        if not self.base_url:
            raise ProviderError("Base URL is required")
        try:
            resp = httpx.get(f"{self.base_url.rstrip('/')}/models", headers=self._headers(), timeout=30)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Cannot reach {self.base_url}: {exc}", retryable=True) from exc
        if resp.status_code == 404:
            return []
        data = self._check(resp)
        out = []
        for m in data.get("data", []):
            name = str(m.get("id", "")).removeprefix("models/")
            ctx = int(m.get("context_length") or m.get("context_window") or 0)
            pricing = m.get("pricing") or {}
            pin = float(pricing["prompt"]) * 1e6 if pricing.get("prompt") not in (None, "") else None
            pout = float(pricing["completion"]) * 1e6 if pricing.get("completion") not in (None, "") else None
            lower = name.lower()
            out.append(
                ModelInfo(
                    name=name,
                    context_window=ctx,
                    vision=any(k in lower for k in ("vision", "gpt-4o", "gpt-5", "gemini", "llava", "-vl")),
                    tool_use=True,
                    effort_support=self.effort_mode == "reasoning_effort" and any(k in lower for k in ("o1", "o3", "o4", "gpt-5", "gemini-2.5", "gemini-3")),
                    price_in_per_mtok=pin,
                    price_out_per_mtok=pout,
                )
            )
        return out

    def chat(self, req: ChatRequest) -> ChatResult:
        if req.images:
            content: list[dict] | str = [{"type": "text", "text": req.prompt}] + [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(i).decode()}} for i in req.images
            ]
        else:
            content = req.prompt
        body: dict = {
            "model": req.model,
            "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": content}],
        }
        lower = req.model.lower()
        effort_applied = False
        if self.effort_mode == "reasoning_effort" and any(k in lower for k in ("o1", "o3", "o4", "gpt-5", "gemini-2.5", "gemini-3")):
            body["reasoning_effort"] = {"low": "low", "medium": "medium", "high": "high", "max": "high"}[req.effort]
            body["max_completion_tokens"] = req.max_tokens
            effort_applied = True
        else:
            body["max_tokens"] = max(256, int(req.max_tokens * TOKEN_SCALE.get(req.effort, 1.0)))
        try:
            resp = httpx.post(f"{self.base_url.rstrip('/')}/chat/completions", headers=self._headers(), json=body, timeout=600)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Cannot reach {self.base_url}: {exc}", retryable=True) from exc
        data = self._check(resp)
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        usage = data.get("usage") or {}
        return ChatResult(text=text, tokens_in=int(usage.get("prompt_tokens", 0)), tokens_out=int(usage.get("completion_tokens", 0)), effort_applied=effort_applied)


# --------------------------------------------------------------------------- GitHub Copilot


class CopilotProvider(Provider):
    """GitHub Copilot through the GitHub Copilot SDK (public preview).

    The API key here is the user's GitHub user token from the AutoQA Studio GitHub
    App sign-in (gho_, ghu_ or github_pat_). Classic ghp_ tokens are refused.
    Built-in SDK tools (files, shell, web) are turned off: the session gets an
    empty tool list so the model can only answer the prompt.
    """

    paid = False  # billed to the user's Copilot plan, not per token by AutoQA Studio

    def _token(self) -> str:
        token = self.api_key or ""
        if token.startswith("ghp_"):
            raise ProviderError("Classic personal access tokens (ghp_) are not supported by the Copilot SDK. Sign in with GitHub or use a fine-grained token.")
        if not token:
            raise ProviderError("Sign in with GitHub first")
        return token

    def _run(self, coro):
        try:
            return asyncio.run(coro)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(coro)
            finally:
                loop.close()

    def _sdk(self):
        try:
            import copilot  # type: ignore
        except ImportError as exc:
            raise ProviderError("GitHub Copilot SDK is not installed. Run: pip install github-copilot-sdk") from exc
        return copilot

    def list_models(self) -> list[ModelInfo]:
        copilot = self._sdk()
        token = self._token()

        async def go():
            async with copilot.CopilotClient(github_token=token) as client:
                return await client.list_models()

        try:
            models = self._run(go())
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - SDK raises many types
            raise ProviderError(f"Copilot SDK error: {exc}") from exc
        out = []
        for m in models:
            caps = getattr(m, "capabilities", None)
            supports = getattr(caps, "supports", None)
            limits = getattr(caps, "limits", None)
            out.append(
                ModelInfo(
                    name=getattr(m, "id", None) or getattr(m, "name", ""),
                    context_window=int(getattr(limits, "max_context_window_tokens", 0) or 0),
                    vision=bool(getattr(supports, "vision", False)),
                    tool_use=True,
                    effort_support=bool(getattr(supports, "reasoning_effort", False)),
                )
            )
        return out

    def chat(self, req: ChatRequest) -> ChatResult:
        copilot = self._sdk()
        token = self._token()

        async def go():
            async with copilot.CopilotClient(github_token=token) as client:
                kwargs = {"model": req.model, "available_tools": [], "system_message": {"content": req.system}}
                if req.effort in ("low", "medium", "high"):
                    kwargs["reasoning_effort"] = req.effort
                elif req.effort == "max":
                    kwargs["reasoning_effort"] = "high"
                try:
                    session = await client.create_session(**kwargs)
                except TypeError:
                    kwargs.pop("system_message", None)
                    session = await client.create_session(**kwargs)
                async with session:
                    event = await session.send_and_wait(f"{req.system}\n\n{req.prompt}" if "system_message" not in kwargs else req.prompt, timeout=600)
                    data = getattr(event, "data", None)
                    return getattr(data, "content", "") or ""

        started = time.time()
        try:
            text = self._run(go())
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ProviderError(f"Copilot SDK error: {exc}", retryable=True) from exc
        from .base import estimate_tokens

        return ChatResult(text=text, tokens_in=estimate_tokens(req.prompt), tokens_out=estimate_tokens(text), effort_applied=True, raw={"seconds": time.time() - started})


# --------------------------------------------------------------------------- Offline engine


class OfflineProvider(Provider):
    """Built-in rule engine. Agents run their deterministic logic instead of a model."""

    paid = False
    offline = True

    def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(name="specpilot-rules", context_window=10_000_000, effort_support=False, price_in_per_mtok=0.0, price_out_per_mtok=0.0)]

    def chat(self, req: ChatRequest) -> ChatResult:
        return ChatResult(text=json.dumps({"offline": True}))

    def test(self, model: str | None = None) -> dict:
        return {"ok": True, "models": 1, "model": "specpilot-rules", "reply": "OK (built-in rule engine)"}
