from fastapi.testclient import TestClient

from nl2sql import api
from nl2sql.agent import SQLAgent
from nl2sql.db import QueryResult
from nl2sql.testing import ScriptedLLM, sql_turn, text_turn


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
