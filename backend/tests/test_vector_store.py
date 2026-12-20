"""SAP HANA Cloud vector store.

Without a HANA instance, the store's real SQL runs on SQLite through a thin shim that
translates the three HANA-only constructs it uses (CREATE COLUMN TABLE, SELECT TOP n,
CURRENT_SCHEMA) and supplies TO_REAL_VECTOR and COSINE_SIMILARITY as functions. The
store must then rank exactly as pgvector does on the same embeddings.

With HANA_HOST, HANA_USER and HANA_PASSWORD set, the last test runs against a real SAP
HANA Cloud instance (BTP trial or free tier) instead.
"""

import json
import math
import os
import re
import sqlite3

import pytest

from app.ai.policy import DOCUMENT, load_sections
from app.ai.vector_store import HanaVectorStore, PgVectorStore
from app.db.session import session_scope
from tests.fakes import FakeLLM

QUERIES = [
    "Who can release a payment block on a suspected duplicate invoice?",
    "What is the price variance tolerance?",
    "Can a buyer change supplier bank details?",
    "How long are invoices retained?",
]


def _cosine(a: str, b: str) -> float:
    x, y = json.loads(a), json.loads(b)
    dot = sum(p * q for p, q in zip(x, y, strict=True))
    return dot / ((math.sqrt(sum(p * p for p in x)) * math.sqrt(sum(q * q for q in y))) or 1.0)


class HanaOnSqliteCursor:
    def __init__(self, cur):
        self.cur = cur
        self.statements = []

    @staticmethod
    def translate(sql: str) -> str:
        sql = sql.replace("CREATE COLUMN TABLE", "CREATE TABLE").replace("CURRENT_SCHEMA", "'MAIN'")
        if m := re.match(r"SELECT TOP (\d+) (.*)$", sql, re.S):
            sql = f"SELECT {m.group(2)} LIMIT {m.group(1)}"
        return sql

    def execute(self, sql, params=()):
        self.statements.append(sql)
        self.cur.execute(self.translate(sql), params)

    def executemany(self, sql, rows):
        self.statements.append(sql)
        self.cur.executemany(self.translate(sql), rows)

    def fetchone(self):
        return self.cur.fetchone()

    def fetchall(self):
        return self.cur.fetchall()

    def close(self):
        pass


class HanaOnSqlite:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("ATTACH ':memory:' AS SYS")
        self.db.execute("CREATE TABLE SYS.TABLES (SCHEMA_NAME TEXT, TABLE_NAME TEXT)")
        self.db.create_function("TO_REAL_VECTOR", 1, lambda s: s, deterministic=True)
        self.db.create_function("COSINE_SIMILARITY", 2, _cosine, deterministic=True)
        self.cursors = []

    def cursor(self):
        c = HanaOnSqliteCursor(self.db.cursor())
        self.cursors.append(c)
        return c

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    @property
    def sql(self):
        return [s for c in self.cursors for s in c.statements]


@pytest.fixture(scope="module")
def indexed(engine):
    llm, sections = FakeLLM(), load_sections()
    vectors = llm.embed([s.for_embedding for s in sections])
    conn = HanaOnSqlite()
    hana = HanaVectorStore(conn)
    assert hana.replace(DOCUMENT, sections, vectors, llm.embedding_model) == len(sections)
    with session_scope(engine) as session:
        PgVectorStore(session).replace(DOCUMENT, sections, vectors, llm.embedding_model)
    return llm, hana, conn


def test_hana_ranks_exactly_like_pgvector(engine, indexed):
    llm, hana, _ = indexed
    for q in QUERIES:
        v = llm.embed([q])[0]
        with session_scope(engine) as session:
            pg = PgVectorStore(session).search(v, 4)
        hn = hana.search(v, 4)
        # Same scores in the same order; sections may swap only where scores tie exactly.
        assert [r.similarity for r in hn] == pytest.approx([r.similarity for r in pg], abs=1e-3), q
        for a, b in zip(hn, pg, strict=True):
            if a.section != b.section:
                tied = [r.section for r in pg if abs(r.similarity - a.similarity) < 1e-3]
                assert a.section in tied, q


def test_hana_uses_its_vector_engine(indexed):
    _, _, conn = indexed
    ddl = next(s for s in conn.sql if s.startswith("CREATE COLUMN TABLE"))
    assert "REAL_VECTOR(768)" in ddl
    assert any("COSINE_SIMILARITY(EMBEDDING, TO_REAL_VECTOR(?))" in s for s in conn.sql)
    assert any("TO_REAL_VECTOR(?))" in s and s.startswith("INSERT") for s in conn.sql)


def test_hana_reindex_replaces_and_lookup_keeps_order(indexed):
    llm, hana, _ = indexed
    sections = load_sections()
    hana.replace(DOCUMENT, sections, llm.embed([s.for_embedding for s in sections]), "x")
    assert len(hana.search(llm.embed(["invoice"])[0], 500)) == len(sections)  # no duplicates
    got = hana.by_ids(["5.2", "3.2", "4.1"])
    assert [r.section for r in got] == ["5.2", "3.2", "4.1"] and got[0].text
    assert hana.by_ids([]) == []


def test_hana_refuses_unsafe_schema_names():
    with pytest.raises(ValueError):
        HanaVectorStore(HanaOnSqlite(), schema='P2P"; DROP TABLE X; --')
    assert (
        HanaVectorStore(HanaOnSqlite(), schema="P2P_COPILOT").table
        == '"P2P_COPILOT"."P2P_POLICY_CHUNKS"'
    )


@pytest.mark.skipif(not os.environ.get("HANA_HOST"), reason="no SAP HANA Cloud instance configured")
def test_against_real_hana_cloud():
    from app.ai.vector_store import hana_connection

    llm, sections = FakeLLM(), load_sections()
    hana = HanaVectorStore(hana_connection(), schema=os.environ.get("HANA_SCHEMA") or None)
    hana.replace(DOCUMENT, sections, llm.embed([s.for_embedding for s in sections]), "fake-embed")
    top = hana.search(llm.embed(["duplicate invoice payment block release"])[0], 4)
    assert len(top) == 4 and top[0].similarity >= top[-1].similarity
