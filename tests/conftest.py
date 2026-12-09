import os

import psycopg
import pytest

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://nl2sql_reader:nl2sql_reader@localhost:5432/pagila"
)


@pytest.fixture(scope="session")
def database_url() -> str:
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=3):
            pass
    except psycopg.OperationalError:
        pytest.skip("Pagila database not reachable (run `docker compose up -d db`)")
    return DATABASE_URL
