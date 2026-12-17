"""Provider interface shared by every AI connection (plan section 7.2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

EFFORTS = ("low", "medium", "high", "max")


class ProviderError(Exception):
    """A provider call failed. ``retryable`` marks rate limits and server errors."""

    def __init__(self, message: str, retryable: bool = False, quota: bool = False):
        super().__init__(message)
        self.retryable = retryable
        self.quota = quota


@dataclass
class ModelInfo:
    name: str
    context_window: int = 0
    vision: bool = False
    tool_use: bool = False
    effort_support: bool = False
    price_in_per_mtok: float | None = None
    price_out_per_mtok: float | None = None


@dataclass
class ChatResult:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    effort_applied: bool = False
    raw: dict = field(default_factory=dict)


@dataclass
class ChatRequest:
    system: str
    prompt: str
    model: str
    effort: str = "medium"
    max_tokens: int = 8000
    images: list[bytes] = field(default_factory=list)  # PNG bytes, for vision tasks


class Provider(ABC):
    """One interface for every provider, so agents never depend on a vendor."""

    #: True when calls cost money on a pay-per-use key.
    paid: bool = True
    #: True for the built-in offline engine.
    offline: bool = False

    def __init__(self, base_url: str = "", api_key: str | None = None, options: dict | None = None):
        self.base_url = base_url
        self.api_key = api_key
        self.options = options or {}

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """Return models this connection can use, or [] if the provider has no list."""

    @abstractmethod
    def chat(self, req: ChatRequest) -> ChatResult:
        """Send one prompt and return the reply text with token usage."""

    def test(self, model: str | None = None) -> dict:
        models = self.list_models()
        use = model or (models[0].name if models else self.options.get("default_model", ""))
        if not use:
            return {"ok": False, "models": 0, "message": "No model found. Type a model name."}
        result = self.chat(ChatRequest(system="You are a connection test.", prompt="Reply with the single word OK.", model=use, effort="low", max_tokens=200))
        return {"ok": True, "models": len(models), "model": use, "reply": result.text.strip()[:200]}


def estimate_tokens(text: str) -> int:
    """Rough token estimate: about four characters per token."""
    return max(1, len(text) // 4)
