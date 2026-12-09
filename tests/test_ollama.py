"""OllamaClient: format translation, checked through a full agent run."""

import httpx

from nl2sql.agent import SQLAgent
from nl2sql.db import QueryResult
from nl2sql.llm import OllamaClient


class FakeDB:
    def run(self, query: str) -> QueryResult:
        return QueryResult(columns=["count"], rows=[[1000]])


def test_agent_round_trip_with_ollama(monkeypatch):
    requests: list[dict] = []
    replies = [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "run_sql", "arguments": {"query": "SELECT COUNT(*) FROM film"}}}
                ],
            },
            "done_reason": "stop",
            "prompt_eval_count": 900,
            "eval_count": 20,
        },
        {
            "message": {"role": "assistant", "content": "There are 1000 films."},
            "done_reason": "stop",
            "prompt_eval_count": 950,
            "eval_count": 8,
        },
    ]

    def fake_post(url, json, timeout):
        requests.append(json)
        return httpx.Response(200, json=replies[len(requests) - 1], request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    agent = SQLAgent(OllamaClient(model="qwen3:8b"), FakeDB(), schema="- film(film_id integer PK)")
    result = agent.ask("How many films?")

    assert result.status == "answered"
    assert result.answer == "There are 1000 films."
    assert result.usage.input_tokens == 1850

    first, second = requests
    assert first["messages"][0]["role"] == "system"
    assert first["tools"][0]["function"]["name"] == "run_sql"
    assert "strict" not in first["tools"][0]["function"]
    assert first["options"]["num_ctx"] >= 8192
    roles = [m["role"] for m in second["messages"]]
    assert roles == ["system", "user", "assistant", "tool"]
    assert second["messages"][3]["tool_name"] == "run_sql"
    assert '"rows": [[1000]]' in second["messages"][3]["content"]


def test_string_arguments_are_parsed(monkeypatch):
    reply = {
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "run_sql", "arguments": '{"query": "SELECT 1"}'}}],
        }
    }
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, json, timeout: httpx.Response(200, json=reply, request=httpx.Request("POST", url)),
    )
    r = OllamaClient().complete(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert r.tool_calls[0].input == {"query": "SELECT 1"}
    assert r.stop_reason == "tool_use"
