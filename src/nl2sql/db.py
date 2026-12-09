"""Database access: read-only execution of already validated queries."""

from __future__ import annotations

import datetime as dt
import decimal
import uuid
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg import sql as pgsql


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    row_count: int = field(init=False)

    def __post_init__(self) -> None:
        self.row_count = len(self.rows)


def _to_jsonable(value: Any) -> Any:
    """Turn PostgreSQL values into JSON-friendly Python values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, decimal.Decimal):
        # Keep integers exact and money-like values readable.
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    if isinstance(value, (uuid.UUID, memoryview, bytes)):
        return str(value) if isinstance(value, uuid.UUID) else "<binary>"
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v) for v in value]
    return str(value)


class Database:
    """Thin wrapper around psycopg that only ever runs read-only transactions."""

    def __init__(self, dsn: str, statement_timeout_ms: int = 5000) -> None:
        self.dsn = dsn
        self.statement_timeout_ms = statement_timeout_ms

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self.dsn, autocommit=False)

    def run(self, query: str) -> QueryResult:
        """Execute ``query`` in a READ ONLY transaction that is always rolled back."""
        with self.connect() as conn:
            conn.read_only = True
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        pgsql.SQL("SET LOCAL statement_timeout = {}").format(
                            pgsql.Literal(self.statement_timeout_ms)
                        )
                    )
                    cur.execute(query)  # type: ignore[arg-type]  # validated by guard
                    columns = [d.name for d in cur.description or []]
                    rows = [[_to_jsonable(v) for v in row] for row in cur.fetchall()]
            finally:
                conn.rollback()
        return QueryResult(columns=columns, rows=rows)

    def fetch(self, query: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        """Internal helper for trusted, parameterised metadata queries."""
        with self.connect() as conn:
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute(query, params)  # type: ignore[arg-type]
                return cur.fetchall()
