"""Static validation of LLM-generated SQL before it reaches the database.

The model's output is treated like untrusted user input. A query is only
executed if it passes every rule below; otherwise the agent gets the reason back
and can try again. The database role is read-only as well, so this module is
one layer of defence, not the only one.

Rules:
1. Exactly one statement, and it must parse as PostgreSQL.
2. It must be a read query (SELECT / WITH ... SELECT / UNION ...).
3. No write, DDL, transaction or session commands anywhere in the tree
   (this also catches data-modifying CTEs such as ``WITH x AS (DELETE ...)``).
4. No ``SELECT ... INTO`` and no row locks (``FOR UPDATE``).
5. Only tables from an allowlist; no system catalogs.
6. No dangerous functions (``pg_sleep``, ``pg_read_file``, ``dblink`` ...).
7. A ``LIMIT`` is always present and never above ``max_rows``.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

# Base tables of the Pagila sample database the agent may read.
# Views and partitions are left out on purpose so the schema the model sees
# is small and unambiguous.
DEFAULT_ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "actor",
        "address",
        "category",
        "city",
        "country",
        "customer",
        "film",
        "film_actor",
        "film_category",
        "inventory",
        "language",
        "payment",
        "rental",
        "staff",
        "store",
    }
)

# Node types that must never appear anywhere in a query.
_FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.TruncateTable,
    exp.Grant,
    exp.Copy,
    exp.Set,
    exp.Command,  # anything sqlglot can't model: VACUUM, DO, CALL, ...
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Into,  # SELECT ... INTO new_table
    exp.Lock,  # SELECT ... FOR UPDATE / FOR SHARE
)

# Functions that read files, sleep, open connections or change settings.
_FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "set_config",
        "current_setting",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "table_to_xml",
        "database_to_xml",
        "version",
    }
)
_FORBIDDEN_FUNCTION_PREFIXES: tuple[str, ...] = ("pg_", "lo_", "dblink", "txid_")

_ALLOWED_SCHEMAS: frozenset[str] = frozenset({"", "public"})


class UnsafeQueryError(ValueError):
    """Raised when a query breaks one of the guard's rules."""


@dataclass(frozen=True)
class GuardedQuery:
    original: str
    sql: str  # the rewritten query that will actually run
    tables: frozenset[str]


def _function_names(node: exp.Func) -> set[str]:
    """Every name a function node can go by (sqlglot's own and the PostgreSQL one)."""
    if isinstance(node, exp.Anonymous):
        return {str(node.name).lower()}
    rendered = node.sql(dialect="postgres").split("(", 1)[0].strip().lower()
    return {node.sql_name().lower(), rendered}


def _enforce_limit(query: exp.Query, max_rows: int) -> exp.Query:
    limit = query.args.get("limit")
    if limit is None:
        return query.limit(max_rows)

    value = limit.expression
    if isinstance(value, exp.Literal) and value.is_int:
        if int(value.this) > max_rows:
            return query.limit(max_rows)
        return query
    # LIMIT ALL, LIMIT (subquery), LIMIT $1 ... replace with a safe constant.
    return query.limit(max_rows)


def validate_sql(
    sql: str,
    *,
    allowed_tables: frozenset[str] = DEFAULT_ALLOWED_TABLES,
    max_rows: int = 200,
) -> GuardedQuery:
    """Return a safe, rewritten version of ``sql`` or raise ``UnsafeQueryError``."""
    if not sql or not sql.strip():
        raise UnsafeQueryError("The query is empty.")

    try:
        statements = [s for s in sqlglot.parse(sql, dialect="postgres") if s is not None]
    except ParseError as e:
        raise UnsafeQueryError(f"The query is not valid PostgreSQL: {e.errors[0]['description']}") from e

    if len(statements) != 1:
        raise UnsafeQueryError("Only one statement is allowed per query.")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise UnsafeQueryError("Only read queries (SELECT) are allowed.")

    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise UnsafeQueryError(f"'{node.key.upper()}' is not allowed: the agent can only read data.")
        if isinstance(node, exp.Func):
            for name in _function_names(node):
                if name in _FORBIDDEN_FUNCTIONS or name.startswith(_FORBIDDEN_FUNCTION_PREFIXES):
                    raise UnsafeQueryError(f"The function '{name}' is not allowed.")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    tables: set[str] = set()
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        schema = (table.db or "").lower()
        if not name:
            # Table-valued function, e.g. FROM generate_series(1, 10)
            continue
        if schema not in _ALLOWED_SCHEMAS:
            raise UnsafeQueryError(f"Access to schema '{schema}' is not allowed.")
        if not schema and name in cte_names:
            continue
        if name not in allowed_tables:
            raise UnsafeQueryError(
                f"Table '{name}' is not available. Allowed tables: {', '.join(sorted(allowed_tables))}."
            )
        tables.add(name)

    safe = _enforce_limit(tree, max_rows)
    return GuardedQuery(original=sql, sql=safe.sql(dialect="postgres"), tables=frozenset(tables))
