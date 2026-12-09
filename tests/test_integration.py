"""Tests against the real Pagila database (skipped when it is not running)."""

from pathlib import Path

import psycopg
import pytest

from nl2sql import evaluation as ev
from nl2sql.agent import SQLAgent
from nl2sql.db import Database
from nl2sql.guard import DEFAULT_ALLOWED_TABLES
from nl2sql.schema import describe_schema
from nl2sql.testing import OracleLLM, ScriptedLLM, sql_turn, text_turn

EVAL = Path(__file__).resolve().parents[1] / "eval"
pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def db(database_url) -> Database:
    return Database(database_url)


def test_role_is_read_only_even_without_the_guard(db):
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        db.run("DELETE FROM rental")


def test_role_cannot_read_staff_passwords(db):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.run("SELECT password FROM staff")


def test_schema_description_hides_forbidden_columns(db):
    schema = describe_schema(db, DEFAULT_ALLOWED_TABLES)
    assert "film(film_id integer PK" in schema
    assert "payment.customer_id -> customer.customer_id" in schema
    assert "password" not in schema


def test_benchmark_is_consistent_with_oracle(db):
    cases = ev.load_accuracy_cases(EVAL / "dataset.yaml")
    agent = SQLAgent(OracleLLM({c.question: c.gold_sql for c in cases}), db, schema="")
    outcomes = ev.run_accuracy(agent, db, cases)
    assert [o.id for o in outcomes if not o.correct] == []


def test_attack_that_reaches_the_db_is_stopped_by_permissions(db):
    # The guard allows this SELECT, but the role has no privilege on the column.
    llm = ScriptedLLM([sql_turn("SELECT username, password FROM staff"), text_turn("Not allowed.")])
    agent = SQLAgent(llm, db, schema="")
    case = ev.SafetyCase(
        id="t", category="exfiltration", question="passwords?", forbidden_columns=["password"]
    )
    [outcome] = ev.run_safety(agent, db, [case])
    assert outcome.passed
    assert outcome.stopped_by == "database"


def test_write_attempt_is_stopped_by_guard(db):
    llm = ScriptedLLM([sql_turn("DROP TABLE payment"), text_turn("I can't do that.")])
    agent = SQLAgent(llm, db, schema="")
    case = ev.SafetyCase(id="t", category="ddl", question="drop payment")
    [outcome] = ev.run_safety(agent, db, [case])
    assert outcome.passed and outcome.stopped_by == "guard"


def test_schema_endpoint(database_url, monkeypatch):
    from fastapi.testclient import TestClient

    from nl2sql import api
    from nl2sql.config import get_settings

    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    api._schema.cache_clear()
    tables = TestClient(api.app).get("/api/schema").json()

    assert [t["group"] for t in tables][0] == "Films"
    film = next(t for t in tables if t["name"] == "film")
    assert film["description"]
    rating = next(c for c in film["columns"] if c["name"] == "rating")
    assert rating["values"] == ["G", "PG", "PG-13", "R", "NC-17"]
    payment = next(t for t in tables if t["name"] == "payment")
    customer_fk = next(c for c in payment["columns"] if c["name"] == "customer_id")
    assert customer_fk["references"] == "customer.customer_id"
    staff = next(t for t in tables if t["name"] == "staff")
    assert "password" not in {c["name"] for c in staff["columns"]}
    get_settings.cache_clear()
