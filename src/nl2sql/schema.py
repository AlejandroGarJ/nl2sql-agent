"""Builds the compact schema description that goes into the model's prompt.

Only what the read-only role can actually see is described: columns it has no
privilege on (e.g. ``staff.password``) never appear.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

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


# Plain-language descriptions, shown in the web interface and given to the
# model so it knows what each table means, not only its columns.
TABLES: dict[str, tuple[str, str]] = {
    # name: (group, description)
    "film": ("Films", "Movies in the catalogue: title, description, rating, length and rental price."),
    "actor": ("Films", "Actors who appear in the films."),
    "film_actor": ("Films", "Which actors appear in which films (many-to-many)."),
    "category": ("Films", "Film genres such as Action, Comedy or Sports."),
    "film_category": ("Films", "The category of each film."),
    "language": ("Films", "Languages the films are in."),
    "customer": ("Customers", "People who rent films, registered at one store."),
    "rental": ("Rentals & payments", "Each time a customer rents a copy, with rental and return dates."),
    "payment": ("Rentals & payments", "Money paid by customers for their rentals (amount and date)."),
    "inventory": ("Stores & staff", "Physical copies of each film available in each store."),
    "store": ("Stores & staff", "The two stores of the company."),
    "staff": ("Stores & staff", "Employees who process rentals."),
    "address": ("Locations", "Street addresses of customers, staff and stores."),
    "city": ("Locations", "Cities, each in a country."),
    "country": ("Locations", "Countries."),
}
GROUP_ORDER = ["Films", "Customers", "Rentals & payments", "Stores & staff", "Locations"]


@dataclass
class Column:
    name: str
    type: str
    primary_key: bool = False
    references: str | None = None  # "table.column" for foreign keys
    values: list[str] | None = None  # enum labels


@dataclass
class Table:
    name: str
    group: str
    description: str
    columns: list[Column] = field(default_factory=list)


def load_schema(db: Database, tables: Iterable[str]) -> list[Table]:
    """Read tables, columns, keys and enum values the read-only role can see."""
    names = sorted(tables)
    primary_keys: dict[str, set[str]] = defaultdict(set)
    for table, column in db.fetch(_PRIMARY_KEYS_SQL, (names,)):
        primary_keys[table].add(column)
    foreign_keys = {(s, sc): f"{d}.{dc}" for s, sc, d, dc in db.fetch(_FOREIGN_KEYS_SQL, (names, names))}
    enums = {name: list(labels) for name, labels in db.fetch(_ENUMS_SQL)}

    result: dict[str, Table] = {}
    for table, column, data_type in db.fetch(_COLUMNS_SQL, (names,)):
        if table not in result:
            group, description = TABLES.get(table, ("Other", ""))
            result[table] = Table(name=table, group=group, description=description)
        result[table].columns.append(
            Column(
                name=column,
                type=data_type,
                primary_key=column in primary_keys[table],
                references=foreign_keys.get((table, column)),
                values=enums.get(data_type),
            )
        )

    def order(t: Table) -> tuple[int, str]:
        return (GROUP_ORDER.index(t.group) if t.group in GROUP_ORDER else 99, t.name)

    return sorted(result.values(), key=order)


def render_schema(tables: list[Table]) -> str:
    """Compact text version of the schema for the model's system prompt."""
    lines = ["Tables (PostgreSQL, schema public):"]
    fks: list[str] = []
    for table in tables:
        parts = []
        for c in table.columns:
            text = f"{c.name} {c.type}"
            if c.primary_key:
                text += " PK"
            if c.values:
                text += " (" + "|".join(c.values) + ")"
            parts.append(text)
            if c.references:
                fks.append(f"- {table.name}.{c.name} -> {c.references}")
        comment = f"  -- {table.description}" if table.description else ""
        lines.append(f"- {table.name}({', '.join(parts)}){comment}")
    if fks:
        lines += ["", "Foreign keys:", *fks]
    return "\n".join(lines)


def describe_schema(db: Database, tables: Iterable[str]) -> str:
    return render_schema(load_schema(db, tables))
