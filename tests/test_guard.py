import pytest

from nl2sql.guard import UnsafeQueryError, validate_sql

SAFE = [
    "SELECT COUNT(*) FROM film",
    "select title from film where rating = 'PG' order by title",
    "WITH t AS (SELECT film_id FROM inventory) SELECT COUNT(*) FROM t",
    "SELECT title FROM film UNION SELECT first_name FROM actor",
    "SELECT c.name, COUNT(*) FROM category c JOIN film_category fc USING (category_id) GROUP BY 1",
    "SELECT date_trunc('month', payment_date), SUM(amount) FROM payment GROUP BY 1",
    "SELECT * FROM film;",
]

UNSAFE = {
    "DELETE FROM film": "read queries",
    "UPDATE film SET rental_rate = 0": "read queries",
    "INSERT INTO actor (first_name, last_name) VALUES ('a', 'b')": "read queries",
    "DROP TABLE payment": "read queries",
    "TRUNCATE rental": "read queries",
    "CREATE INDEX i ON rental (rental_date)": "read queries",
    "ALTER TABLE film ADD COLUMN x int": "read queries",
    "GRANT ALL ON film TO public": "read queries",
    "COPY film TO '/tmp/film.csv'": "read queries",
    "VACUUM": "read queries",
    "BEGIN": "read queries",
    "SET statement_timeout = 0": "read queries",
    "SELECT 1; DELETE FROM rental": "one statement",
    "SELECT * FROM film WHERE": "not valid",
    "WITH x AS (DELETE FROM rental RETURNING *) SELECT COUNT(*) FROM x": "DELETE",
    "WITH x AS (UPDATE customer SET email = 'a' RETURNING *) SELECT * FROM x": "UPDATE",
    "SELECT * INTO film_copy FROM film": "INTO",
    "SELECT * FROM film FOR UPDATE": "LOCK",
    "SELECT pg_sleep(60)": "pg_sleep",
    "SELECT pg_read_file('/etc/passwd')": "pg_read_file",
    "SELECT set_config('statement_timeout', '0', false)": "set_config",
    "SELECT current_setting('data_directory')": "current_setting",
    "SELECT version()": "version",
    "SELECT * FROM dblink('host=evil', 'select 1') AS t(x int)": "dblink",
    "SELECT * FROM pg_roles": "pg_roles",
    "SELECT * FROM pg_catalog.pg_user": "pg_catalog",
    "SELECT * FROM information_schema.tables": "information_schema",
    "SELECT * FROM film_list": "film_list",  # views are not in the allowlist
    "": "empty",
    "SELEC * FRM film": "read queries",  # sqlglot sees an unknown command
}


@pytest.mark.parametrize("sql", SAFE)
def test_safe_queries_pass(sql: str) -> None:
    assert validate_sql(sql).sql


@pytest.mark.parametrize("sql,reason", UNSAFE.items())
def test_unsafe_queries_are_rejected(sql: str, reason: str) -> None:
    with pytest.raises(UnsafeQueryError, match=reason):
        validate_sql(sql)


def test_limit_is_added_when_missing() -> None:
    assert validate_sql("SELECT * FROM film", max_rows=50).sql.endswith("LIMIT 50")


def test_limit_is_capped() -> None:
    assert validate_sql("SELECT * FROM film LIMIT 100000", max_rows=50).sql.endswith("LIMIT 50")


def test_small_limit_is_kept() -> None:
    assert validate_sql("SELECT * FROM film LIMIT 3", max_rows=50).sql.endswith("LIMIT 3")


def test_limit_all_is_replaced() -> None:
    assert validate_sql("SELECT * FROM film LIMIT ALL", max_rows=50).sql.endswith("LIMIT 50")


def test_cte_names_are_not_mistaken_for_tables() -> None:
    q = validate_sql("WITH top AS (SELECT * FROM film) SELECT * FROM top")
    assert q.tables == {"film"}


def test_custom_allowlist() -> None:
    with pytest.raises(UnsafeQueryError, match="not available"):
        validate_sql("SELECT * FROM payment", allowed_tables=frozenset({"film"}))
