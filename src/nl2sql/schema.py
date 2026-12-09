"""Builds the compact schema description that goes into the model's prompt.

Only what the read-only role can actually see is described: columns it has no
privilege on (e.g. ``staff.password``) never appear.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from .db import Database

_COLUMNS_SQL = """
SELECT c.table_name, c.column_name,
       CASE WHEN c.data_type = 'USER-DEFINED' THEN c.udt_name ELSE c.data_type END
FROM information_schema.columns c
WHERE c.table_schema = 'public' AND c.table_name = ANY(%s)
ORDER BY c.table_name, c.ordinal_position
"""

# pg_catalog is used instead of information_schema for keys because the
# latter hides constraints from roles that only have SELECT.
_PRIMARY_KEYS_SQL = """
SELECT c.relname, a.attname
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey)
WHERE con.contype = 'p' AND n.nspname = 'public' AND c.relname = ANY(%s)
"""

# Foreign keys declared on partitions (Pagila's payment_p2022_01, ...) are
# reported on their parent table, which is the one the model can query.
_FOREIGN_KEYS_SQL = """
SELECT DISTINCT COALESCE(parent.relname, src.relname), sa.attname, dst.relname, da.attname
FROM pg_constraint con
JOIN pg_class src ON src.oid = con.conrelid
JOIN pg_class dst ON dst.oid = con.confrelid
JOIN pg_namespace n ON n.oid = src.relnamespace
LEFT JOIN pg_inherits inh ON inh.inhrelid = src.oid
LEFT JOIN pg_class parent ON parent.oid = inh.inhparent
JOIN LATERAL unnest(con.conkey, con.confkey) AS k(src_col, dst_col) ON true
JOIN pg_attribute sa ON sa.attrelid = con.conrelid AND sa.attnum = k.src_col
JOIN pg_attribute da ON da.attrelid = con.confrelid AND da.attnum = k.dst_col
WHERE con.contype = 'f' AND n.nspname = 'public'
  AND COALESCE(parent.relname, src.relname) = ANY(%s) AND dst.relname = ANY(%s)
ORDER BY 1, 2
"""

_ENUMS_SQL = """
SELECT t.typname, array_agg(e.enumlabel ORDER BY e.enumsortorder)
FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
GROUP BY t.typname
"""


def describe_schema(db: Database, tables: Iterable[str]) -> str:
    names = sorted(tables)
    columns: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for table, column, data_type in db.fetch(_COLUMNS_SQL, (names,)):
        columns[table].append((column, data_type))

    primary_keys: dict[str, set[str]] = defaultdict(set)
    for table, column in db.fetch(_PRIMARY_KEYS_SQL, (names,)):
        primary_keys[table].add(column)

    enums = {name: labels for name, labels in db.fetch(_ENUMS_SQL)}

    lines = ["Tables (PostgreSQL, schema public):"]
    for table in names:
        if table not in columns:
            continue
        parts = []
        for column, data_type in columns[table]:
            text = f"{column} {data_type}"
            if column in primary_keys[table]:
                text += " PK"
            if data_type in enums:
                text += " (" + "|".join(enums[data_type]) + ")"
            parts.append(text)
        lines.append(f"- {table}({', '.join(parts)})")

    fks = db.fetch(_FOREIGN_KEYS_SQL, (names, names))
    if fks:
        lines.append("")
        lines.append("Foreign keys:")
        lines.extend(f"- {s}.{sc} -> {d}.{dc}" for s, sc, d, dc in fks)
    return "\n".join(lines)
