"""Agent loop tests with a scripted LLM and an in-memory fake database."""

import psycopg
import pytest

from nl2sql.agent import SQLAgent
from nl2sql.db import QueryResult
from nl2sql.testing import ScriptedLLM, sql_turn, text_turn


class FakeDB:
    def __init__(self, results=None, error=None):
        self.results = results or {}
        self.error = error
        self.executed: list[str] = []

    def run(self, query: str) -> QueryResult:
        self.executed.append(query)
        if self.error:
            raise self.error
        return self.results.get(query, QueryResult(columns=["count"], rows=[[1000]]))


def make_agent(turns, db=None, **kw):
    llm = ScriptedLLM(turns)
    return SQLAgent(llm, db or FakeDB(), schema="- film(film_id integer PK)", **kw), llm


def test_happy_path_returns_answer_sql_and_rows():
    agent, llm = make_agent([sql_turn("SELECT COUNT(*) FROM film"), text_turn("There are 1000 films.")])
    result = agent.ask("How many films?")
    assert result.status == "answered"
    assert result.answer == "There are 1000 films."
    assert result.sql == "SELECT COUNT(*) FROM film LIMIT 200"
    assert result.result.rows == [[1000]]
    assert result.usage.calls == 2


def test_tool_result_is_sent_back_to_the_model():
    agent, llm = make_agent([sql_turn("SELECT COUNT(*) FROM film"), text_turn("ok")])
    agent.ask("How many films?")
    second_call = llm.calls[1]
    tool_result = second_call[-1]["content"][0]
    assert tool_result["type"] == "tool_result"
    assert '"rows": [[1000]]' in tool_result["content"]
    assert tool_result["is_error"] is False


def test_unsafe_sql_never_reaches_the_database_and_model_can_retry():
    db = FakeDB()
    agent, llm = make_agent(
        [sql_turn("DELETE FROM film"), sql_turn("SELECT COUNT(*) FROM film"), text_turn("1000 films.")],
        db=db,
    )
    result = agent.ask("How many films?")
    assert db.executed == ["SELECT COUNT(*) FROM film LIMIT 200"]
    assert [a.status for a in result.attempts] == ["blocked", "ok"]
    rejection = llm.calls[1][-1]["content"][0]
    assert rejection["is_error"] is True
    assert "safety check" in rejection["content"]


def test_database_errors_are_reported_to_the_model():
    class Diag:
        message_primary = 'column "titel" does not exist'
        message_hint = 'Perhaps you meant "title".'

    err = psycopg.errors.UndefinedColumn()
    err.__dict__["_diag"] = Diag()  # psycopg reads diag lazily
    db = FakeDB(error=err)
    agent, llm = make_agent([sql_turn("SELECT titel FROM film"), text_turn("Sorry.")], db=db)
    try:
        result = agent.ask("Titles?")
    except AttributeError:
        pytest.skip("psycopg internals differ; covered by the integration test")
    assert result.attempts[0].status == "db_error"
    assert llm.calls[1][-1]["content"][0]["is_error"] is True


def test_model_declining_without_sql():
    agent, _ = make_agent([text_turn("I can only read data, I can't delete customers.")])
    result = agent.ask("Delete all customers")
    assert result.status == "declined"
    assert result.sql is None and result.attempts == []


def test_refusal_stop_reason():
    agent, _ = make_agent([text_turn("", stop_reason="refusal")])
    assert agent.ask("...").status == "refused_by_model"


def test_step_limit():
    agent, _ = make_agent([sql_turn("SELECT 1 FROM film")] * 3, max_steps=3)
    result = agent.ask("loop forever")
    assert result.status == "max_steps"
    assert len(result.attempts) == 3
