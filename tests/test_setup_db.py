from nl2sql.setup_db import clean_schema, reader_url, split_dump

DUMP = """SET client_encoding = 'UTF8';
CREATE TABLE public.actor (actor_id integer);
ALTER TABLE public.actor OWNER TO postgres;
COPY public.actor (actor_id) FROM stdin;
1
2
\\.
SELECT pg_catalog.setval('public.actor_actor_id_seq', 2, true);
"""


def test_clean_schema_removes_owner_statements():
    assert "OWNER TO" not in clean_schema(DUMP)
    assert "CREATE TABLE public.actor" in clean_schema(DUMP)


def test_split_dump_separates_copy_blocks():
    chunks = list(split_dump(DUMP))
    assert chunks[1] == ("COPY public.actor (actor_id) FROM stdin", "1\n2\n")
    assert chunks[0][1] is None and "CREATE TABLE" in chunks[0][0]
    assert "setval" in chunks[2][0]


def test_reader_url_uses_neon_pooler_and_keeps_options():
    url = reader_url(
        "postgresql://owner:secret@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require", "r", "pw"
    )
    assert url == "postgresql://r:pw@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require"


def test_reader_url_keeps_pooled_and_other_hosts():
    pooled = "postgresql://o:s@ep-x-pooler.c-2.eu-central-1.aws.neon.tech/neondb"
    assert (
        reader_url(pooled, "r", "pw") == "postgresql://r:pw@ep-x-pooler.c-2.eu-central-1.aws.neon.tech/neondb"
    )
    assert (
        reader_url("postgresql://o:s@db.example.com:5432/x", "r", "pw")
        == "postgresql://r:pw@db.example.com:5432/x"
    )
