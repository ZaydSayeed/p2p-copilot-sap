"""Governance logging for every model call (see LLMCallRow)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.tables import LLMCallRow
from app.llm import LLMResponse


def log_llm_call(
    session: Session | None,
    purpose: str,
    response: LLMResponse,
    prompt_version: str,
    valid: bool,
    output: dict,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> None:
    if session is None:
        return
    session.add(
        LLMCallRow(
            purpose=purpose,
            model=response.model,
            prompt_version=prompt_version,
            entity_type=entity_type,
            entity_id=entity_id,
            latency_ms=response.latency_ms,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            valid=valid,
            output=output,
        )
    )
