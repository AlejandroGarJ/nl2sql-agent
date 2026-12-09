"""Load Pagila into any PostgreSQL server and create the agent's read-only role.

Used for hosted databases such as Neon, where the Docker init scripts don't
run. Works from Windows, macOS or Linux; only needs Python (no psql).

    nl2sql setup-db --admin-url "postgresql://owner:...@host/db?sslmode=require"

The admin URL can also come from the ADMIN_DATABASE_URL environment variable,
which keeps the password out of your shell history. The command prints the
DATABASE_URL the application should use.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import urllib.request
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

# Same pinned version and checksums as db/Dockerfile.
PAGILA_URL = "https://raw.githubusercontent.com/devrimgunduz/pagila/fef9675714cfba1756df4719b5e36075a7ddf90e"
FILES = {
    "pagila-schema.sql": "8ce358e4c8014087b85296694a0893887bd7a4190e3ce407f2721b86b98e5707",
    "pagila-data.sql": "fb81bec377687c83e11d2a24916ae28656d85550bf0ada798305bf7e2af9823b",
}
STAFF_READABLE_COLUMNS = [
    "staff_id",
    "first_name",
    "last_name",
    "address_id",
    "email",
    "store_id",
    "active",
    "username",
    "last_update",
]


def download(name: str) -> str:
    with urllib.request.urlopen(f"{PAGILA_URL}/{name}", timeout=60) as r:  # noqa: S310 (fixed https URL)
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != FILES[name]:
        raise RuntimeError(f"Checksum mismatch for {name}: got {digest}")
    return data.decode("utf-8")


def clean_schema(text: str) -> str:
    """Drop ownership statements: hosted databases have no 'postgres' role."""
    return re.sub(r"^ALTER .* OWNER TO .*;$", "", text, flags=re.MULTILINE)


def split_dump(text: str) -> Iterator[tuple[str, str | None]]:
    """Yield (sql, copy_data) chunks from a pg_dump file with COPY ... FROM stdin blocks."""
    statements: list[str] = []
    lines = iter(text.splitlines())
    for line in lines:
        if line.startswith("COPY ") and line.rstrip().endswith("FROM stdin;"):
            if statements:
                yield "\n".join(statements), None
                statements = []
            rows = []
            for row in lines:
                if row == "\\.":
                    break
                rows.append(row)
            yield line.rstrip().rstrip(";"), "\n".join(rows) + ("\n" if rows else "")
        else:
            statements.append(line)
    if statements:
        yield "\n".join(statements), None


def run_dump(conn: psycopg.Connection, text: str) -> None:
    # ClientCursor uses the simple query protocol, which accepts many statements at once.
    with psycopg.ClientCursor(conn) as cur:
        for statement, data in split_dump(text):
            if data is None:
                if statement.strip():
                    cur.execute(statement)
            else:
                with cur.copy(statement) as copy:
                    copy.write(data)


def create_reader(conn: psycopg.Connection, user: str, password: str, database: str) -> None:
    u = sql.Identifier(user)
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    if exists:  # re-running: just reset the password
        create = sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(u, sql.Literal(password))
    else:
        create = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOCREATEDB NOCREATEROLE NOINHERIT").format(
            u, sql.Literal(password)
        )
    statements = [
        create,
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM PUBLIC"),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), u),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(u),
        sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(u),
        sql.SQL("REVOKE SELECT ON public.staff FROM {}").format(u),
        sql.SQL("GRANT SELECT ({}) ON public.staff TO {}").format(
            sql.SQL(", ").join(map(sql.Identifier, STAFF_READABLE_COLUMNS)), u
        ),
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(u),
        sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(u),
        sql.SQL("ALTER ROLE {} SET idle_in_transaction_session_timeout = '10s'").format(u),
    ]
    with conn.cursor() as cur:
        for statement in statements:
            cur.execute(statement)


def reader_url(admin_url: str, user: str, password: str) -> str:
    parts = urlsplit(admin_url)
    host = parts.hostname or "localhost"
    endpoint, _, domain = host.partition(".")
    if domain.endswith("neon.tech") and not endpoint.endswith("-pooler"):
        # The app opens a connection per query: go through Neon's pooler.
        host = f"{endpoint}-pooler.{domain}"
    netloc = f"{user}:{password}@{host}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def setup(
    admin_url: str, user: str = "nl2sql_reader", password: str | None = None, force: bool = False
) -> str:
    password = password or secrets.token_urlsafe(24)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        database = conn.info.dbname
        exists = conn.execute("SELECT to_regclass('public.rental') IS NOT NULL").fetchone()[0]
        if exists and not force:
            print("Pagila is already loaded; skipping the data (use --force to reload).")
        else:
            if exists:
                print("Dropping existing Pagila tables...")
                conn.execute("DROP SCHEMA public CASCADE")
                conn.execute("CREATE SCHEMA public")
            print("Downloading Pagila v3.1.0...")
            schema, data = download("pagila-schema.sql"), download("pagila-data.sql")
            print("Creating tables...")
            run_dump(conn, clean_schema(schema))
            print("Loading data (about 46,000 rows)...")
            run_dump(conn, data)
    # New connection: the dump changes search_path for its session.
    with psycopg.connect(admin_url, autocommit=True) as conn:
        print(f"Creating read-only role {user}...")
        create_reader(conn, user, password, database)
    return reader_url(admin_url, user, password)
