"""LLM access behind a small interface.

The agent only depends on ``LLMClient``. ``AnthropicClient`` is the real
implementation; tests use a scripted fake, and switching provider means writing
one more class here.
"""

from __future__ import annotations

import json
import re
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


@dataclass
class OpenAICompatibleClient:
    """Any provider with an OpenAI-style /chat/completions API.

    Used for free hosted models: Groq (default), OpenRouter, Google Gemini's
    OpenAI endpoint... Like OllamaClient, it translates the agent's messages
    to the provider's format and back.
    """

    model: str = "openai/gpt-oss-120b"
    base_url: str = "https://api.groq.com/openai/v1"
    api_key: str = ""
    max_tokens: int = 2048  # reasoning + one SQL call or a short answer
    timeout_s: float = 120.0
    max_retries: int = 2  # on 429 (free tiers have per-minute token limits)
    # gpt-oss thinks before answering; Groq's default is "medium". "low" spends
    # far fewer tokens of the free daily quota and is enough with error feedback.
    reasoning_effort: str = "low"
    # On Groq each model has its own daily quota. When the main model's runs
    # out, use this one for a while instead of failing ("" = no fallback).
    fallback_model: str = ""
    fallback_minutes: float = 15.0
    _fallback_until: float = field(default=0.0, repr=False)

    @property
    def active_model(self) -> str:
        """The model answering right now (the fallback while it is in use)."""
        import time

        if self.fallback_model and time.monotonic() < self._fallback_until:
            return self.fallback_model
        return self.model

    @staticmethod
    def _reasoning(model: str, effort: str) -> dict[str, Any]:
        if "gpt-oss" in model:
            return {"reasoning_effort": effort} if effort else {}
        if "qwen3" in model:  # instruct mode: no thinking tokens
            return {"reasoning_effort": "none"}
        return {}

    @staticmethod
    def _daily_limit(response: Any) -> bool:
        return response.status_code == 429 and bool(
            re.search(r"per day|\((?:TPD|RPD)\)", response.text, re.I)
        )

    @staticmethod
    def _messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            content = m["content"]
            if m["role"] == "assistant":
                out.append(content[0]["message"])
            elif isinstance(content, str):
                out.append({"role": "user", "content": content})
            else:
                out.extend(
                    {"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]}
                    for b in content
                    if b.get("type") == "tool_result"
                )
        return out

    def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        import time

        import httpx

        use_fallback = bool(self.fallback_model) and time.monotonic() < self._fallback_until
        model = self.fallback_model if use_fallback else self.model

        def body(model: str) -> dict[str, Any]:
            return {
                "model": model,
                "messages": self._messages(system, messages),
                "tools": OllamaClient._tools(tools),
                "temperature": 0,
                "max_tokens": self.max_tokens,
                **self._reasoning(model, self.reasoning_effort),
            }

        payload = body(model)
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        for attempt in range(self.max_retries + 1):
            response = httpx.post(url, json=payload, headers=headers, timeout=self.timeout_s)
            if response.status_code != 429 or attempt == self.max_retries:
                break
            if self.fallback_model and model != self.fallback_model and self._daily_limit(response):
                # Waiting won't help until tomorrow: switch to the other quota.
                self._fallback_until = time.monotonic() + self.fallback_minutes * 60
                model = self.fallback_model
                payload = body(model)
                continue
            wait = float(response.headers.get("retry-after", "5") or 5)
            time.sleep(min(wait, 20))
        response.raise_for_status()
        data = response.json()
        choice = data["choices"][0]
        message = choice.get("message", {})

        calls = []
        for call in message.get("tool_calls") or []:
            fn = call.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(id=call["id"], name=fn.get("name", ""), input=args))

        assistant: dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("tool_calls"):
            assistant["tool_calls"] = message["tool_calls"]
        finish = choice.get("finish_reason")
        stop = "tool_use" if calls else ("max_tokens" if finish == "length" else "end_turn")
        usage = data.get("usage") or {}
        return LLMResponse(
            stop_reason=stop,
            text=(message.get("content") or "").strip(),
            tool_calls=calls,
            raw_content=[{"type": "openai_message", "message": assistant}],
            input_tokens=usage.get("prompt_tokens", 0) or 0,
            output_tokens=usage.get("completion_tokens", 0) or 0,
        )
