import pytest
from fastapi.testclient import TestClient

from nl2sql import api
from nl2sql.agent import SQLAgent
from nl2sql.db import QueryResult
from nl2sql.testing import ScriptedLLM, sql_turn, text_turn


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch):
    monkeypatch.setattr(api, "answer_cache", api.AnswerCache())


class FakeDB:
    def run(self, query: str) -> QueryResult:
        return QueryResult(columns=["count"], rows=[[223]])


def test_ask_endpoint(monkeypatch):
    llm = ScriptedLLM(
        [
            sql_turn("DELETE FROM film"),
            sql_turn("SELECT COUNT(*) FROM film WHERE rating = 'PG-13'"),
            text_turn("223 films are rated PG-13."),
        ]
    )
    agent = SQLAgent(llm, FakeDB(), schema="")
    monkeypatch.setattr(api, "get_agent", lambda: agent)

    response = TestClient(api.app).post("/api/ask", json={"question": "How many PG-13 films?"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "223 films are rated PG-13."
    assert body["rows"] == [[223]]
    assert [a["status"] for a in body["attempts"]] == ["blocked", "ok"]


def test_question_is_validated():
    response = TestClient(api.app).post("/api/ask", json={"question": ""})
    assert response.status_code == 422


def test_rate_limit(monkeypatch):
    from nl2sql.config import Settings

    llm = ScriptedLLM([text_turn("Hi.")] * 5)
    agent = SQLAgent(llm, FakeDB(), schema="")
    monkeypatch.setattr(api, "get_agent", lambda: agent)
    monkeypatch.setattr(api, "get_settings", lambda: Settings(rate_limit_per_hour=2, answer_cache_size=0))
    monkeypatch.setattr(api, "rate_limiter", api.RateLimiter())

    client = TestClient(api.app)
    headers = {"x-forwarded-for": "203.0.113.7, 10.0.0.1"}
    codes = [
        client.post("/api/ask", json={"question": "hello"}, headers=headers).status_code for _ in range(3)
    ]
    assert codes == [200, 200, 429]
    other = client.post("/api/ask", json={"question": "hello"}, headers={"x-forwarded-for": "198.51.100.1"})
    assert other.status_code == 200


def test_repeated_question_is_served_from_cache(monkeypatch):
    llm = ScriptedLLM([sql_turn("SELECT COUNT(*) FROM film"), text_turn("There are 223.")])
    agent = SQLAgent(llm, FakeDB(), schema="")
    monkeypatch.setattr(api, "get_agent", lambda: agent)

    client = TestClient(api.app)
    first = client.post("/api/ask", json={"question": "How many films?"}).json()
    # Same question with other case/spacing: no new LLM call (the script is used up).
    again = client.post("/api/ask", json={"question": "  how many   FILMS "}).json()
    assert again["answer"] == first["answer"] == "There are 223."
    assert again["question"] == "  how many   FILMS "
    assert again["latency_s"] == 0.0


def test_failed_answers_are_not_cached(monkeypatch):
    llm = ScriptedLLM([sql_turn("SELECT 1")] * 2 + [text_turn("Now it works.")])
    agent = SQLAgent(llm, FakeDB(), schema="", max_steps=1)
    monkeypatch.setattr(api, "get_agent", lambda: agent)

    client = TestClient(api.app)
    assert client.post("/api/ask", json={"question": "hard one"}).json()["status"] == "max_steps"
    assert client.post("/api/ask", json={"question": "hard one"}).json()["status"] == "max_steps"
