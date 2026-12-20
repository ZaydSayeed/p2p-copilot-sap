"""Governance: public client configuration and the AI call log for oversight."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.deps import Role, User, get_session, require
from app.config import get_settings
from app.db.tables import LLMCallRow

router = APIRouter(prefix="/api", tags=["governance"])
OVERSIGHT = (Role.AUDITOR, Role.AP_SUPERVISOR)


@router.get("/config")
def client_config() -> dict:
    """What the web app needs before sign-in. Contains no secrets."""
    s = get_settings()
    return {
        "auth_mode": s.auth_mode,
        "cognito": {
            "region": s.cognito_region,
            "domain": s.cognito_domain,
            "client_id": s.cognito_app_client_id,
        }
        if s.auth_mode == "cognito"
        else None,
        "llm_model": s.llm_model,
        "llm_provider": s.llm_provider,
    }


@router.get("/governance/ai")
def ai_oversight(
    limit: int = Query(50, le=500),
    session: Session = Depends(get_session),
    user: User = Depends(require(*OVERSIGHT)),
):
    """Per purpose: volume, share of outputs that passed validation, latency, tokens, and
    the model and prompt versions in use. Plus the most recent calls."""
    rows = session.execute(
        select(
            LLMCallRow.purpose,
            LLMCallRow.model,
            LLMCallRow.prompt_version,
            func.count(),
            func.avg(case((LLMCallRow.valid, 1.0), else_=0.0)),
            func.avg(LLMCallRow.latency_ms),
            func.percentile_cont(0.95).within_group(LLMCallRow.latency_ms),
            func.sum(LLMCallRow.prompt_tokens),
            func.sum(LLMCallRow.completion_tokens),
            func.max(LLMCallRow.occurred_at),
        )
        .group_by(LLMCallRow.purpose, LLMCallRow.model, LLMCallRow.prompt_version)
        .order_by(LLMCallRow.purpose)
    ).all()
    recent = session.scalars(select(LLMCallRow).order_by(LLMCallRow.id.desc()).limit(limit))
    return {
        "by_purpose": [
            {
                "purpose": p,
                "model": m,
                "prompt_version": v,
                "calls": n,
                "valid_rate": float(valid),
                "avg_latency_ms": float(avg),
                "p95_latency_ms": float(p95),
                "prompt_tokens": int(pt),
                "completion_tokens": int(ct),
                "last_call": last,
            }
            for p, m, v, n, valid, avg, p95, pt, ct, last in rows
        ],
        "recent": [
            {
                "id": c.id,
                "occurred_at": c.occurred_at,
                "purpose": c.purpose,
                "model": c.model,
                "prompt_version": c.prompt_version,
                "entity_id": c.entity_id,
                "valid": c.valid,
                "latency_ms": c.latency_ms,
                "tokens": c.prompt_tokens + c.completion_tokens,
                "summary": _summary(c),
            }
            for c in recent
        ],
    }


def _summary(call: LLMCallRow) -> str:
    o = call.output or {}
    if call.purpose == "policy_qa":
        return f"Q: {o.get('question')}  " + (
            f"Declined ({o.get('declined_reason')})"
            if o.get("declined_reason")
            else f"Cited {', '.join(o.get('citations') or [])}"
        )
    if call.purpose == "nl_analytics":
        return f"Q: {o.get('question')}  " + (
            f"Error: {o['error']}" if o.get("error") else f"{o.get('rows')} rows"
        )
    if call.purpose == "exception_explainer":
        rec = o.get("recommendation") or {}
        errors = rec.get("validation_errors") or []
        return f"{rec.get('recommended_action')}" + (
            f"  Failed: {'; '.join(errors)}" if errors else ""
        )
    return ""
