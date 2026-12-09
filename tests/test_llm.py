"""Checks the request AnthropicClient sends, using a mocked HTTP transport."""

import json

import anthropic
import httpx2 as httpx

from nl2sql.agent import RUN_SQL_TOOL
from nl2sql.llm import AnthropicClient


def make_client(captured: list[dict], content: list[dict], stop_reason: str = "tool_use"):
    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {"url": str(request.url), "headers": dict(request.headers), "body": json.loads(request.content)}
        )
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "m",
                "content": content,
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 3},
            },
        )

    sdk = anthropic.Anthropic(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    return sdk


def test_request_shape_and_parsing():
    captured: list[dict] = []
    sdk = make_client(
        captured,
        [
            {"type": "text", "text": "Let me check."},
            {"type": "tool_use", "id": "toolu_1", "name": "run_sql", "input": {"query": "SELECT 1"}},
        ],
    )
    llm = AnthropicClient(model="claude-sonnet-5-5", effort="low", _client=sdk)
    r = llm.complete(system="rules", messages=[{"role": "user", "content": "hi"}], tools=[RUN_SQL_TOOL])

    body = captured[0]["body"]
    assert body["model"] == "claude-sonnet-5-5"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["output_config"] == {"effort": "low"}
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in captured[0]["headers"].get("anthropic-beta", "")
    assert body["tools"][0]["strict"] is True

    assert r.stop_reason == "tool_use"
    assert r.text == "Let me check."
    assert r.tool_calls[0].input == {"query": "SELECT 1"}
    assert (r.input_tokens, r.output_tokens, r.cache_read_tokens) == (10, 5, 3)


def test_haiku_uses_plain_endpoint_without_fallbacks():
    captured: list[dict] = []
    sdk = make_client(captured, [{"type": "text", "text": "ok"}], stop_reason="end_turn")
    AnthropicClient(model="claude-haiku-5-5", _client=sdk).complete(
        system="s", messages=[{"role": "user", "content": "x"}], tools=[RUN_SQL_TOOL]
    )
    assert "fallbacks" not in captured[0]["body"]
