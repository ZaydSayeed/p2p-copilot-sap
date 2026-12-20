"""Copilot: policy Q&A with citations and natural-language analytics."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.analytics import AnalyticsAssistant
from app.ai.rag import PolicyAssistant
from app.api.deps import User, current_user, get_llm, get_session
from app.llm import LLMClient

router = APIRouter(prefix="/api/copilot", tags=["copilot"])


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.post("/policy")
def ask_policy(
    body: Question,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm),
    user: User = Depends(current_user),
):
    a = PolicyAssistant(llm, session).ask(body.question)
    return {
        "answer": a.answer,
        "citations": a.citations,
        "declined": a.declined,
        "reason": a.reason,
        "sources": [
            {"section": r.section, "title": r.title, "text": r.text, "similarity": r.similarity}
            for r in a.retrieved
            if r.section in a.citations
        ],
    }


@router.post("/analytics")
def ask_analytics(
    body: Question,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm),
    user: User = Depends(current_user),
):
    a = AnalyticsAssistant(llm, session).ask(body.question)
    return {
        "sql": a.sql,
        "columns": a.columns,
        "rows": a.rows,
        "explanation": a.explanation,
        "error": a.error,
        "attempts": a.attempts,
    }
