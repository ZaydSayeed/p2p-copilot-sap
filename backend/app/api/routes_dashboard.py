"""KPIs, supplier scorecards, and the audit log."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.deps import User, current_user, get_session
from app.db.tables import (
    AuditEventRow,
    InvoiceExceptionRow,
    LLMCallRow,
    SupplierInvoiceRow,
    SupplierRow,
)

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/kpis")
def kpis(session: Session = Depends(get_session), user: User = Depends(current_user)):
    by_status = dict(
        session.execute(
            select(SupplierInvoiceRow.status, func.count()).group_by(SupplierInvoiceRow.status)
        ).all()
    )
    total = sum(by_status.values())
    processed = total - by_status.get("received", 0)
    touched = (
        session.scalar(select(func.count(func.distinct(InvoiceExceptionRow.supplier_invoice)))) or 0
    )
    open_q = select(InvoiceExceptionRow).where(InvoiceExceptionRow.status == "open").subquery()
    by_code = session.execute(
        select(open_q.c.code, func.count(), func.sum(open_q.c.amount_at_risk))
        .group_by(open_q.c.code)
        .order_by(func.sum(open_q.c.amount_at_risk).desc())
    ).all()
    by_severity = session.execute(
        select(open_q.c.severity, func.count(), func.sum(open_q.c.amount_at_risk)).group_by(
            open_q.c.severity
        )
    ).all()
    prevented = session.scalar(
        select(func.sum(InvoiceExceptionRow.amount_at_risk)).where(
            InvoiceExceptionRow.code.in_(["DUPLICATE_INVOICE", "BANK_DETAILS_CHANGED"])
        )
    ) or Decimal("0")
    llm = session.execute(
        select(
            func.count(),
            func.avg(LLMCallRow.latency_ms),
            func.sum(LLMCallRow.prompt_tokens + LLMCallRow.completion_tokens),
            func.avg(case((LLMCallRow.valid, 1.0), else_=0.0)),
        )
    ).one()
    return {
        "invoices": total,
        "by_status": by_status,
        "touchless_rate": (processed - touched) / processed if processed else None,
        "open_exceptions": sum(n for _, n, _ in by_code),
        "open_amount_at_risk": sum((a or 0 for _, _, a in by_code), Decimal("0")),
        "fraud_risk_amount_stopped": prevented,
        "by_code": [{"code": c, "count": n, "amount_at_risk": a} for c, n, a in by_code],
        "by_severity": [
            {"severity": s, "count": n, "amount_at_risk": a} for s, n, a in by_severity
        ],
        "ai": {
            "calls": llm[0],
            "avg_latency_ms": float(llm[1] or 0),
            "tokens": int(llm[2] or 0),
            "valid_output_rate": float(llm[3]) if llm[3] is not None else None,
        },
    }


@router.get("/suppliers/scorecards")
def scorecards(session: Session = Depends(get_session), user: User = Depends(current_user)):
    inv = (
        select(
            SupplierInvoiceRow.invoicing_party.label("supplier"),
            func.count().label("invoices"),
            func.sum(SupplierInvoiceRow.invoice_gross_amount).label("spend"),
        )
        .group_by(SupplierInvoiceRow.invoicing_party)
        .subquery()
    )
    exc = (
        select(
            SupplierInvoiceRow.invoicing_party.label("supplier"),
            func.count(func.distinct(InvoiceExceptionRow.supplier_invoice)).label("with_exc"),
            func.count().label("exceptions"),
            func.sum(InvoiceExceptionRow.amount_at_risk).label("at_risk"),
            func.count()
            .filter(InvoiceExceptionRow.code.in_(["DUPLICATE_INVOICE", "BANK_DETAILS_CHANGED"]))
            .label("fraud"),
            func.count()
            .filter(InvoiceExceptionRow.code.in_(["PRICE_VARIANCE", "OFF_CONTRACT_PRICE"]))
            .label("pricing"),
        )
        .join(
            SupplierInvoiceRow,
            (SupplierInvoiceRow.supplier_invoice == InvoiceExceptionRow.supplier_invoice)
            & (SupplierInvoiceRow.fiscal_year == InvoiceExceptionRow.fiscal_year),
        )
        .group_by(SupplierInvoiceRow.invoicing_party)
        .subquery()
    )
    rows = session.execute(
        select(
            SupplierRow.supplier,
            SupplierRow.supplier_name,
            SupplierRow.country,
            inv.c.invoices,
            inv.c.spend,
            exc.c.with_exc,
            exc.c.exceptions,
            exc.c.at_risk,
            exc.c.fraud,
            exc.c.pricing,
        )
        .join(inv, inv.c.supplier == SupplierRow.supplier)
        .outerjoin(exc, exc.c.supplier == SupplierRow.supplier)
    ).all()
    out = []
    for r in rows:
        clean_rate = 1 - (r.with_exc or 0) / r.invoices
        out.append(
            {
                "supplier": r.supplier,
                "supplier_name": r.supplier_name,
                "country": r.country,
                "invoices": r.invoices,
                "spend": r.spend,
                "clean_invoice_rate": round(clean_rate, 4),
                "exceptions": r.exceptions or 0,
                "amount_at_risk": r.at_risk or Decimal("0"),
                "fraud_flags": r.fraud or 0,
                "pricing_issues": r.pricing or 0,
            }
        )
    return sorted(out, key=lambda s: s["clean_invoice_rate"])


@router.get("/audit")
def audit_log(
    entity_id: str | None = None,
    action: str | None = None,
    actor: str | None = None,
    limit: int = Query(100, le=1000),
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    q = select(AuditEventRow)
    if entity_id:
        q = q.where(AuditEventRow.entity_id == entity_id)
    if action:
        q = q.where(AuditEventRow.action == action)
    if actor:
        q = q.where(AuditEventRow.actor == actor)
    rows = session.scalars(q.order_by(AuditEventRow.id.desc()).limit(limit).offset(offset))
    return [
        {
            "id": a.id,
            "occurred_at": a.occurred_at,
            "actor": a.actor,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "payload": a.payload,
            "note": a.note,
        }
        for a in rows
    ]
