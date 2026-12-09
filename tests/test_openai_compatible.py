"""OpenAICompatibleClient (Groq, OpenRouter...): format translation and retries."""

import httpx

from nl2sql.agent import SQLAgent
from nl2sql.config import Settings
from nl2sql.db import QueryResult
from nl2sql.factory import make_llm
from nl2sql.llm import AnthropicClient, OllamaClient, OpenAICompatibleClient


class FakeDB:
    def run(self, query: str) -> QueryResult:
        return QueryResult(columns=["count"], rows=[[1000]])


def reply(message, finish="stop", status=200, headers=None):
    body = {
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10},
    }
    return httpx.Response(status, json=body, headers=headers, request=httpx.Request("POST", "http://x"))


def test_agent_round_trip(monkeypatch):
    sent: list[dict] = []
    replies = [
        reply(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "run_sql",
                            "arguments": '{"query": "SELECT COUNT(*) FROM film"}',
                        },
                    }
                ],
            },
            finish="tool_calls",
        ),
        reply({"role": "assistant", "content": "There are 1000 films."}),
    ]

    def fake_post(url, json, headers, timeout):
        sent.append({"url": url, "json": json, "headers": headers})
        return replies[len(sent) - 1]

    monkeypatch.setattr(httpx, "post", fake_post)
    llm = OpenAICompatibleClient(base_url="https://api.groq.com/openai/v1/", api_key="k")
    result = SQLAgent(llm, FakeDB(), schema="").ask("How many films?")

    assert result.status == "answered" and result.answer == "There are 1000 films."
    assert sent[0]["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert sent[0]["headers"]["Authorization"] == "Bearer k"
    second = sent[1]["json"]["messages"]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "tool"]
    assert second[2]["tool_calls"][0]["id"] == "call_1"
    assert second[3]["tool_call_id"] == "call_1"


def test_retries_after_rate_limit(monkeypatch):
    calls = []
    responses = [
        reply({}, status=429, headers={"retry-after": "0"}),
        reply({"role": "assistant", "content": "ok"}),
    ]

    def fake_post(url, json, headers, timeout):
        calls.append(1)
        return responses[len(calls) - 1]

    monkeypatch.setattr(httpx, "post", fake_post)
    r = OpenAICompatibleClient(api_key="k").complete(
        system="s", messages=[{"role": "user", "content": "x"}], tools=[]
    )
    assert r.text == "ok" and len(calls) == 2


def test_provider_selection():
    assert isinstance(make_llm(Settings(llm_model="claude-haiku-5-5")), AnthropicClient)
    assert isinstance(make_llm(Settings(llm_model="qwen3:8b", openai_base_url="")), OllamaClient)
    groq = Settings(llm_model="openai/gpt-oss-120b", openai_base_url="https://api.groq.com/openai/v1")
    assert isinstance(make_llm(groq), OpenAICompatibleClient)
    forced = Settings(llm_model="qwen3:8b", llm_provider="ollama", openai_base_url="https://x")
    assert isinstance(make_llm(forced), OllamaClient)
