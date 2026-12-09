"""LLM access behind a small interface.

The agent only depends on ``LLMClient``. ``AnthropicClient`` is the real
implementation; tests use a scripted fake, and switching provider means writing
one more class here.
"""

from __future__ import annotations

import json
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


@dataclass
class OllamaClient:
    """Open models running locally with Ollama (https://ollama.com): free, offline.

    The agent speaks the Anthropic message format; this class translates it to
    Ollama's /api/chat format and back, so the agent loop doesn't change.
    """

    model: str = "qwen3:8b"
    base_url: str = "http://localhost:11434"
    think: bool = False  # Qwen3 "thinking" mode: better SQL, much slower
    num_ctx: int = 16384  # the default context is too small for the schema
    timeout_s: float = 300.0

    @staticmethod
    def _tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["input_schema"],
                },
            }
            for t in tools
        ]

    @staticmethod
    def _messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}]
        tool_names: dict[str, str] = {}
        for m in messages:
            content = m["content"]
            if m["role"] == "assistant":
                # raw_content produced by complete(): [{"type": "ollama_message", ...}]
                message = content[0]["message"]
                for call_id, call in zip(content[0]["call_ids"], message.get("tool_calls", []), strict=True):
                    tool_names[call_id] = call["function"]["name"]
                out.append(message)
            elif isinstance(content, str):
                out.append({"role": "user", "content": content})
            else:
                for block in content:
                    if block.get("type") == "tool_result":
                        out.append(
                            {
                                "role": "tool",
                                "tool_name": tool_names.get(block["tool_use_id"], ""),
                                "content": block["content"],
                            }
                        )
        return out

    def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        import httpx

        payload = {
            "model": self.model,
            "messages": self._messages(system, messages),
            "tools": self._tools(tools),
            "stream": False,
            "think": self.think,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
        response = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout_s)
        response.raise_for_status()
        data = response.json()
        message = data.get("message", {})

        calls = []
        call_ids = []
        for i, call in enumerate(message.get("tool_calls") or []):
            fn = call.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):  # some models return a JSON string
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            call_id = call.get("id") or f"ollama_{len(messages)}_{i}"
            call_ids.append(call_id)
            calls.append(ToolCall(id=call_id, name=fn.get("name", ""), input=args))

        assistant = {
            "role": "assistant",
            "content": message.get("content", ""),
            "tool_calls": message.get("tool_calls") or [],
        }
        if calls:
            stop = "tool_use"
        elif data.get("done_reason") == "length":
            stop = "max_tokens"
        else:
            stop = "end_turn"
        return LLMResponse(
            stop_reason=stop,
            text=(message.get("content") or "").strip(),
            tool_calls=calls,
            raw_content=[{"type": "ollama_message", "message": assistant, "call_ids": call_ids}],
            input_tokens=data.get("prompt_eval_count", 0) or 0,
            output_tokens=data.get("eval_count", 0) or 0,
        )
