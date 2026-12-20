"""Procurement policy as a retrievable knowledge base.

The policy is split at its numbered sections ("### 3.2 Price tolerance ..."), so every
chunk is one citable rule. Each chunk is embedded with IBM Granite Embedding and stored
in a vector store (pgvector, or the SAP HANA Cloud vector engine: see vector_store.py);
retrieval is cosine similarity.

    python -m app.ai.policy      # (re)index the policy
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.ai.vector_store import Retrieved, get_vector_store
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


_SECTION_REF = re.compile(r"^\W*(\d{1,2}\.\d{1,2})(?!\d)")


def section_number(citation: str) -> str | None:
    """The section number a citation points at. Models cite in many shapes for the same
    section: "3.2", "§3.2", "[3.2]", "3.2 Price tolerance", "3.2: <quoted text>". The
    number is what is checked; anything after it is ignored."""
    m = _SECTION_REF.match(citation)
    return m.group(1) if m else None


def index_policy(session: Session, llm: LLMClient) -> int:
    sections = load_sections()
    vectors = llm.embed([s.for_embedding for s in sections])
    model = getattr(llm, "embedding_model", "unknown")
    return get_vector_store(session).replace(DOCUMENT, sections, vectors, model)


def retrieve(session: Session, llm: LLMClient, query: str, k: int = 4) -> list[Retrieved]:
    return get_vector_store(session).search(llm.embed([query])[0], k)


def sections_by_id(session: Session, ids: list[str]) -> list[Retrieved]:
    return get_vector_store(session).by_ids(ids)


__all__ = [
    "DOCUMENT",
    "PolicySection",
    "Retrieved",
    "index_policy",
    "load_sections",
    "retrieve",
    "section_number",
    "sections_by_id",
]


if __name__ == "__main__":
    from app.db.session import session_scope
    from app.llm import get_llm_client

    with session_scope() as session:
        store = get_vector_store(session).name
        print(f"Indexed {index_policy(session, get_llm_client())} policy sections in {store}.")
