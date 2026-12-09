"""LLM access behind a small interface.

The agent only depends on ``LLMClient``. ``AnthropicClient`` is the real
implementation; tests use a scripted fake, and switching provider means writing
one more class here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMResponse:
    stop_reason: str  # "end_turn" | "tool_use" | "refusal" | "max_tokens" | ...
    text: str
    tool_calls: list[ToolCall]
    # Content exactly as the provider returned it. It is appended to the
    # conversation unchanged so thinking blocks stay valid on the next turn.
    raw_content: Any
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    calls: int = 0

    def add(self, r: LLMResponse) -> None:
        self.input_tokens += r.input_tokens
        self.output_tokens += r.output_tokens
        self.cache_read_tokens += r.cache_read_tokens
        self.calls += 1


class LLMClient(Protocol):
    model: str

    def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse: ...


@dataclass
class AnthropicClient:
    """Claude via the official Anthropic SDK (Messages API + client-side tools)."""

    model: str = "claude-sonnet-5-5"
    effort: str = "low"
    max_tokens: int = 16000
    # Server-side refusal fallback: if a safety classifier declines a request,
    # the API retries it on another model inside the same call.
    refusal_fallback: bool = True
    _client: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        import anthropic

        # Credentials come from ANTHROPIC_API_KEY or `ant auth login`.
        self._client = self._client or anthropic.Anthropic()

    def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            # The system prompt (rules + schema) is identical on every call,
            # so it is cached: later calls read it at a fraction of the price.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "tools": tools,
            "messages": messages,
            "output_config": {"effort": self.effort},
        }
        # Haiku has no server-side fallback.
        if self.refusal_fallback and "haiku" not in self.model:
            response = self._client.beta.messages.create(
                **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
            )
        else:
            response = self._client.messages.create(**kwargs)

        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, input=dict(block.input)))

        usage = response.usage
        return LLMResponse(
            stop_reason=response.stop_reason or "",
            text="".join(text_parts).strip(),
            tool_calls=calls,
            raw_content=response.content,
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
        )
