"""A scripted LLM for tests and for validating the benchmark itself.

``ScriptedLLM`` replays a fixed list of turns, so the agent loop can be tested
without network calls. ``OracleLLM`` answers every question with its gold SQL:
running the evaluation with it must give 100%, which proves the dataset and
the comparison logic are consistent.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .llm import LLMResponse, ToolCall

_ids = itertools.count(1)


def sql_turn(query: str) -> LLMResponse:
    call = ToolCall(id=f"toolu_{next(_ids)}", name="run_sql", input={"query": query})
    raw = [{"type": "tool_use", "id": call.id, "name": call.name, "input": call.input}]
    return LLMResponse(stop_reason="tool_use", text="", tool_calls=[call], raw_content=raw)


def text_turn(text: str, stop_reason: str = "end_turn") -> LLMResponse:
    return LLMResponse(
        stop_reason=stop_reason, text=text, tool_calls=[], raw_content=[{"type": "text", "text": text}]
    )


@dataclass
class ScriptedLLM:
    turns: Sequence[LLMResponse]
    model: str = "scripted"
    calls: list[list[dict[str, Any]]] = field(default_factory=list)

    def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        self.calls.append(list(messages))
        return self.turns[len(self.calls) - 1]


@dataclass
class OracleLLM:
    answers: dict[str, str]  # question -> gold SQL
    model: str = "oracle"

    def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        if len(messages) == 1:
            return sql_turn(self.answers[messages[0]["content"]])
        return text_turn("Done.")
