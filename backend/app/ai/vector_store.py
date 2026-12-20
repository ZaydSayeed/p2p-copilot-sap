"""Where policy embeddings live: PostgreSQL + pgvector (default) or the SAP HANA Cloud
vector engine. Both expose the same three operations, so retrieval, the policy copilot
and the explainer do not know which one is behind them.

    VECTOR_BACKEND=pgvector   # default: the app database
    VECTOR_BACKEND=hana       # SAP HANA Cloud (BTP): REAL_VECTOR + COSINE_SIMILARITY

The HANA store uses SAP's own Python driver (``hdbcli``, the ``hana`` extra).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.tables import PolicyChunkRow

if TYPE_CHECKING:
    from app.ai.policy import PolicySection


@dataclass(frozen=True)
class Retrieved:
    section: str
    title: str
    text: str
    similarity: float


class VectorStore(Protocol):
    name: str

    def replace(
        self, document: str, sections: list[PolicySection], vectors: list[list[float]], model: str
    ) -> int:
        """Drop the document's chunks and store these instead. Returns the count stored."""

    def search(self, vector: list[float], k: int) -> list[Retrieved]:
        """The k most similar chunks, most similar first; similarity is cosine."""

    def by_ids(self, sections: list[str]) -> list[Retrieved]:
        """Chunks by section number, in the order asked for."""


class PgVectorStore:
    name = "pgvector"

    def __init__(self, session: Session) -> None:
        self.session = session

    def replace(self, document, sections, vectors, model):
        self.session.execute(delete(PolicyChunkRow).where(PolicyChunkRow.document == document))
        for s, v in zip(sections, vectors, strict=True):
            self.session.add(
                PolicyChunkRow(
                    document=document,
                    section=s.section,
                    title=s.title,
                    text=s.text,
                    embedding_model=model,
                    embedding=v,
                )
            )
        self.session.flush()
        return len(sections)

    def search(self, vector, k):
        distance = PolicyChunkRow.embedding.cosine_distance(vector)
        rows = self.session.execute(
            select(PolicyChunkRow, distance.label("d")).order_by(distance).limit(k)
        ).all()
        return [Retrieved(r.section, r.title, r.text, round(1 - float(d), 4)) for r, d in rows]

    def by_ids(self, sections):
        rows = self.session.scalars(
            select(PolicyChunkRow).where(PolicyChunkRow.section.in_(sections))
        ).all()
        order = {s: i for i, s in enumerate(sections)}
        return [
            Retrieved(r.section, r.title, r.text, 1.0)
            for r in sorted(rows, key=lambda r: order[r.section])
        ]


class HanaVectorStore:
    """SAP HANA Cloud vector engine. Embeddings are REAL_VECTOR(dim) columns; similarity
    is HANA's built-in COSINE_SIMILARITY, computed in the database."""

    name = "hana"
    TABLE = "P2P_POLICY_CHUNKS"

    def __init__(self, connection, dimensions: int = 768, schema: str | None = None) -> None:
        self.conn = connection
        self.dimensions = dimensions
        if schema is not None and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,126}", schema):
            raise ValueError(f"unsafe HANA schema name: {schema!r}")
        self.table = f'"{schema}"."{self.TABLE}"' if schema else f'"{self.TABLE}"'
        self.schema = schema
        self._ready = False

    @staticmethod
    def vector_literal(vector: list[float]) -> str:
        """HANA's TO_REAL_VECTOR takes the vector as a '[v1,v2,...]' string."""
        return json.dumps([float(x) for x in vector], separators=(",", ":"))

    def _ensure_table(self) -> None:
        if self._ready:
            return
        cur = self.conn.cursor()
        try:
            cur.execute(
                "SELECT COUNT(*) FROM SYS.TABLES WHERE SCHEMA_NAME = "
                + ("?" if self.schema else "CURRENT_SCHEMA")
                + " AND TABLE_NAME = ?",
                (self.schema, self.TABLE) if self.schema else (self.TABLE,),
            )
            if cur.fetchone()[0] == 0:
                cur.execute(
                    f"CREATE COLUMN TABLE {self.table} ("
                    " DOCUMENT NVARCHAR(200) NOT NULL,"
                    " SECTION NVARCHAR(20) NOT NULL,"
                    " TITLE NVARCHAR(300) NOT NULL,"
                    " TEXT NCLOB NOT NULL,"
                    " EMBEDDING_MODEL NVARCHAR(100) NOT NULL,"
                    f" EMBEDDING REAL_VECTOR({int(self.dimensions)}) NOT NULL,"
                    " PRIMARY KEY (DOCUMENT, SECTION))"
                )
        finally:
            cur.close()
        self._ready = True

    def replace(self, document, sections, vectors, model):
        self._ensure_table()
        cur = self.conn.cursor()
        try:
            cur.execute(f"DELETE FROM {self.table} WHERE DOCUMENT = ?", (document,))
            cur.executemany(
                f"INSERT INTO {self.table}"
                " (DOCUMENT, SECTION, TITLE, TEXT, EMBEDDING_MODEL, EMBEDDING)"
                " VALUES (?, ?, ?, ?, ?, TO_REAL_VECTOR(?))",
                [
                    (document, s.section, s.title, s.text, model, self.vector_literal(v))
                    for s, v in zip(sections, vectors, strict=True)
                ],
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cur.close()
        return len(sections)

    def search(self, vector, k):
        self._ensure_table()
        cur = self.conn.cursor()
        try:
            cur.execute(
                f"SELECT TOP {int(k)} SECTION, TITLE, TEXT,"
                " COSINE_SIMILARITY(EMBEDDING, TO_REAL_VECTOR(?)) AS SIMILARITY"
                f" FROM {self.table} ORDER BY SIMILARITY DESC",
                (self.vector_literal(vector),),
            )
            rows = cur.fetchall()
        finally:
            cur.close()
        return [Retrieved(s, t, _text(x), round(float(sim), 4)) for s, t, x, sim in rows]

    def by_ids(self, sections):
        if not sections:
            return []
        self._ensure_table()
        cur = self.conn.cursor()
        try:
            marks = ", ".join("?" for _ in sections)
            cur.execute(
                f"SELECT SECTION, TITLE, TEXT FROM {self.table} WHERE SECTION IN ({marks})",
                tuple(sections),
            )
            rows = cur.fetchall()
        finally:
            cur.close()
        order = {s: i for i, s in enumerate(sections)}
        return [
            Retrieved(s, t, _text(x), 1.0) for s, t, x in sorted(rows, key=lambda r: order[r[0]])
        ]


def _text(value) -> str:
    """NCLOB columns come back as LOB objects from hdbcli."""
    return value.read() if hasattr(value, "read") else str(value)


_hana_connection = None


def hana_connection():
    global _hana_connection
    if _hana_connection is None:
        from hdbcli import dbapi  # optional dependency: uv sync --extra hana

        s = get_settings()
        if not (s.hana_host and s.hana_user and s.hana_password):
            raise ValueError(
                "HANA_HOST, HANA_USER and HANA_PASSWORD are required for VECTOR_BACKEND=hana"
            )
        _hana_connection = dbapi.connect(
            address=s.hana_host,
            port=s.hana_port,
            user=s.hana_user,
            password=s.hana_password,
            encrypt=True,
            sslValidateCertificate=True,
        )
    return _hana_connection


def get_vector_store(session: Session) -> VectorStore:
    s = get_settings()
    if s.vector_backend == "hana":
        return HanaVectorStore(hana_connection(), schema=s.hana_schema or None)
    return PgVectorStore(session)
