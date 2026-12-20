"""Guardrails for model-written SQL.

Layer 1 (this module, before execution): parse the SQL with sqlglot and accept it only if
  - it is exactly one statement, and that statement is a read (SELECT / UNION / WITH ...
    SELECT) with no data-changing or DDL node anywhere inside it,
  - every table it reads is one of the analytics views (or a CTE it defines itself),
  - it calls no dangerous function (sleep, file access, settings, dblink, large objects),
  - it returns at most MAX_ROWS rows (a LIMIT is added or lowered).

Layer 2 (in the analytics service, at execution): the query runs in a read-only
transaction, as the SELECT-only role p2p_analyst, with a statement timeout. Layer 1 keeps
mistakes out; layer 2 means a mistake in layer 1 still cannot write or reach base tables.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

SCHEMA = "analytics"
ALLOWED_VIEWS = {"suppliers", "purchase_orders", "invoices", "invoice_lines", "exceptions"}
MAX_ROWS = 200
FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Grant,
    exp.TruncateTable,
    exp.Set,
    exp.Copy,
    exp.Into,
    exp.Lock,
)
FORBIDDEN_FUNCTION_PREFIXES = (
    "pg_",
    "dblink",
    "lo_",
    "set_config",
    "current_setting",
    "query_to_xml",
    "xpath",
    "txid_",
    "version",
    "inet_",
    "has_",
    "copy",
    "nextval",
    "setval",
)


class UnsafeSQL(ValueError):
    pass


@dataclass(frozen=True)
class GuardedSQL:
    sql: str
    views: frozenset[str]


def guard(sql: str) -> GuardedSQL:
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"not valid SQL: {str(e).splitlines()[0]}") from e
    if len(statements) != 1:
        raise UnsafeSQL("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSQL(f"only SELECT queries are allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeSQL(f"{node.key.upper()} is not allowed")

    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    views = set()
    for table in tree.find_all(exp.Table):
        name, db = table.name.lower(), (table.db or "").lower()
        if not db and name in ctes:
            continue
        if db not in ("", SCHEMA) or table.catalog or name not in ALLOWED_VIEWS:
            raise UnsafeSQL(
                f"table {table.sql()} is not allowed; use only: {', '.join(sorted(ALLOWED_VIEWS))}"
            )
        table.set("db", exp.to_identifier(SCHEMA))
        views.add(name)
    if not views:
        raise UnsafeSQL("the query must read from at least one analytics view")

    for fn in tree.find_all(exp.Func):
        name = (fn.name if isinstance(fn, exp.Anonymous) else fn.sql_name()).lower()
        if name.startswith(FORBIDDEN_FUNCTION_PREFIXES):
            raise UnsafeSQL(f"function {name} is not allowed")

    limit = tree.args.get("limit")
    current = None
    if limit is not None and isinstance(limit.expression, exp.Literal):
        current = int(limit.expression.this) if limit.expression.is_int else None
    if current is None or current > MAX_ROWS:
        tree = tree.limit(MAX_ROWS)
    return GuardedSQL(tree.sql(dialect="postgres"), frozenset(views))
