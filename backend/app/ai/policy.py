"""Procurement policy as a retrievable knowledge base.

The policy is split at its numbered sections ("### 3.2 Price tolerance ..."), so every
chunk is one citable rule. Each chunk is embedded with IBM Granite Embedding and stored
in pgvector; retrieval is cosine similarity.

    python -m app.ai.policy      # (re)index the policy
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.tables import PolicyChunkRow
from app.llm import LLMClient

POLICY_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "ap-procurement-policy.md"
DOCUMENT = "AP and Procurement Policy v3.1"


@dataclass(frozen=True)
class PolicySection:
    section: str
    title: str
    chapter: str
    text: str

    @property
    def for_embedding(self) -> str:
        return f"{self.chapter} > {self.section} {self.title}\n{self.text}"


@dataclass(frozen=True)
class Retrieved:
    section: str
    title: str
    text: str
    similarity: float


def load_sections(path: Path = POLICY_PATH) -> list[PolicySection]:
    sections, chapter, current, body = [], "", None, []

    def flush():
        if current:
            sections.append(PolicySection(*current, chapter_of[current[0]], " ".join(body).strip()))

    chapter_of: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if m := re.match(r"^## (\d+)\. (.+)", line):
            flush()
            current, body, chapter = None, [], m.group(2).strip()
        elif m := re.match(r"^### (\d+\.\d+) (.+)", line):
            flush()
            current, body = (m.group(1), m.group(2).strip()), []
            chapter_of[m.group(1)] = chapter
        elif current and line.strip():
            body.append(line.strip())
    flush()
    return sections


def index_policy(session: Session, llm: LLMClient) -> int:
    sections = load_sections()
    vectors = llm.embed([s.for_embedding for s in sections])
    session.execute(delete(PolicyChunkRow).where(PolicyChunkRow.document == DOCUMENT))
    for s, v in zip(sections, vectors, strict=True):
        session.add(
            PolicyChunkRow(
                document=DOCUMENT,
                section=s.section,
                title=s.title,
                text=s.text,
                embedding_model=getattr(llm, "embedding_model", "unknown"),
                embedding=v,
            )
        )
    session.flush()
    return len(sections)


def retrieve(session: Session, llm: LLMClient, query: str, k: int = 4) -> list[Retrieved]:
    vector = llm.embed([query])[0]
    distance = PolicyChunkRow.embedding.cosine_distance(vector)
    rows = session.execute(
        select(PolicyChunkRow, distance.label("d")).order_by(distance).limit(k)
    ).all()
    return [Retrieved(r.section, r.title, r.text, round(1 - float(d), 4)) for r, d in rows]


def sections_by_id(session: Session, ids: list[str]) -> list[Retrieved]:
    rows = session.scalars(select(PolicyChunkRow).where(PolicyChunkRow.section.in_(ids))).all()
    order = {s: i for i, s in enumerate(ids)}
    return [
        Retrieved(r.section, r.title, r.text, 1.0)
        for r in sorted(rows, key=lambda r: order[r.section])
    ]


if __name__ == "__main__":
    from app.db.session import session_scope
    from app.llm import get_llm_client

    with session_scope() as session:
        print(f"Indexed {index_policy(session, get_llm_client())} policy sections.")
