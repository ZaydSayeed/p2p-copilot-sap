"""Invoices, the exceptions queue, the three-way comparison, and release/reject."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.ai.explainer import CLERK_RELEASE_LIMIT, ExceptionExplainer
from app.api.deps import Role, User, current_user, get_llm, get_session, require
from app.db.session import session_scope
from app.db.tables import (
    AuditEventRow,
    ExceptionStatus,
    InvoiceExceptionRow,
    InvoiceStatus,
    MaterialDocumentItemRow,
    MaterialRow,
    PurchaseContractItemRow,
    PurchaseOrderItemRow,
    PurchaseOrderRow,
    SupplierInvoiceRow,
    SupplierRow,
)
from app.domain.exceptions import FRAUD_RISK, ExceptionCode
from app.llm import LLMClient

router = APIRouter(prefix="/api/invoices", tags=["invoices"])
SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}


def mask(account: str | None, user: User) -> str | None:
    if account is None or user.sees_bank_details:
        return account
    return f"****{account[-4:]}"


def _invoice(session: Session, invoice: str, fiscal_year: str) -> SupplierInvoiceRow:
    row = session.get(
        SupplierInvoiceRow,
        (invoice, fiscal_year),
        options=[
            selectinload(SupplierInvoiceRow.items),
            selectinload(SupplierInvoiceRow.exceptions),
        ],
    )
    if row is None:
        raise HTTPException(404, f"invoice {invoice}/{fiscal_year} not found")
    return row


@router.get("")
def list_invoices(
    status: InvoiceStatus | None = None,
    supplier: str | None = None,
    severity: str | None = None,
    limit: int = Query(50, le=500),
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    q = (
        select(SupplierInvoiceRow, SupplierRow.supplier_name)
        .join(SupplierRow, SupplierRow.supplier == SupplierInvoiceRow.invoicing_party)
        .options(selectinload(SupplierInvoiceRow.exceptions))
    )
    if status:
        q = q.where(SupplierInvoiceRow.status == status.value)
    if supplier:
        q = q.where(SupplierInvoiceRow.invoicing_party == supplier)
    if severity:
        q = q.where(SupplierInvoiceRow.exceptions.any(severity=severity, status="open"))
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    rows = session.execute(
        q.order_by(SupplierInvoiceRow.document_date.desc(), SupplierInvoiceRow.supplier_invoice)
        .limit(limit)
        .offset(offset)
    ).all()
    items = []
    for inv, name in rows:
        open_exc = [e for e in inv.exceptions if e.status == ExceptionStatus.OPEN]
        items.append(
            {
                "supplier_invoice": inv.supplier_invoice,
                "fiscal_year": inv.fiscal_year,
                "supplier": inv.invoicing_party,
                "supplier_name": name,
                "supplier_reference": inv.supplier_invoice_id_by_invcg_party,
                "document_date": inv.document_date,
                "gross_amount": inv.invoice_gross_amount,
                "currency": inv.document_currency,
                "status": inv.status,
                "payment_block": inv.payment_block,
                "exception_codes": sorted({e.code for e in open_exc}),
                "amount_at_risk": sum((e.amount_at_risk for e in open_exc), Decimal("0")),
                "max_severity": max(
                    (e.severity for e in open_exc),
                    key=lambda s: SEVERITY_RANK.get(s, 0),
                    default=None,
                ),
            }
        )
    return {"total": total, "items": items}


@router.get("/{invoice}/{fiscal_year}")
def invoice_detail(
    invoice: str,
    fiscal_year: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    """Everything a clerk needs for the side-by-side PO / goods receipt / invoice view."""
    inv = _invoice(session, invoice, fiscal_year)
    supplier = session.get(SupplierRow, inv.invoicing_party)
    keys = {(i.purchase_order, i.purchase_order_item) for i in inv.items}
    po_ids = {k[0] for k in keys}
    po_items = {
        (p.purchase_order, p.purchase_order_item): p
        for p in session.scalars(
            select(PurchaseOrderItemRow).where(PurchaseOrderItemRow.purchase_order.in_(po_ids))
        )
    }
    pos = {
        p.purchase_order: p
        for p in session.scalars(
            select(PurchaseOrderRow).where(PurchaseOrderRow.purchase_order.in_(po_ids))
        )
    }
    received: dict[tuple, Decimal] = defaultdict(Decimal)
    for gr in session.scalars(
        select(MaterialDocumentItemRow).where(MaterialDocumentItemRow.purchase_order.in_(po_ids))
    ):
        if gr.goods_movement_type == "101":
            received[(gr.purchase_order, gr.purchase_order_item)] += gr.quantity_in_entry_unit
    materials = {m.material: m.material_description for m in session.scalars(select(MaterialRow))}
    contract_prices = {
        (c.purchase_contract, c.material): c.contract_net_price_amount
        for c in session.scalars(select(PurchaseContractItemRow))
    }

    lines = []
    for item in inv.items:
        po = po_items.get((item.purchase_order, item.purchase_order_item))
        unit_price = (
            item.supplier_invoice_item_amount / item.quantity_in_purchase_order_unit
            if item.quantity_in_purchase_order_unit
            else None
        )
        lines.append(
            {
                "supplier_invoice_item": item.supplier_invoice_item,
                "purchase_order": item.purchase_order,
                "purchase_order_item": item.purchase_order_item,
                "material": po.material if po else None,
                "description": materials.get(po.material) if po else None,
                "invoice": {
                    "quantity": item.quantity_in_purchase_order_unit,
                    "unit": item.purchase_order_quantity_unit,
                    "unit_price": round(unit_price, 4) if unit_price is not None else None,
                    "amount": item.supplier_invoice_item_amount,
                },
                "purchase_order_line": None
                if po is None
                else {
                    "quantity": po.order_quantity,
                    "unit": po.purchase_order_quantity_unit,
                    "unit_price": round(po.net_price_amount / po.net_price_quantity, 4),
                    "contract": po.purchase_contract,
                    "contract_price": contract_prices.get((po.purchase_contract, po.material)),
                },
                "goods_receipt": {
                    "quantity_received": received.get(
                        (item.purchase_order, item.purchase_order_item), Decimal("0")
                    )
                },
            }
        )
    audit = session.scalars(
        select(AuditEventRow)
        .where(AuditEventRow.entity_id == f"{invoice}/{fiscal_year}")
        .order_by(AuditEventRow.occurred_at)
    ).all()
    return {
        "supplier_invoice": inv.supplier_invoice,
        "fiscal_year": inv.fiscal_year,
        "status": inv.status,
        "payment_block": inv.payment_block,
        "supplier": {
            "supplier": supplier.supplier,
            "name": supplier.supplier_name,
            "country": supplier.country,
            "payment_terms": supplier.payment_terms,
            "tax_number_master": supplier.tax_number,
            "bank_account_master": mask(supplier.bank_account, user),
        },
        "header": {
            "supplier_reference": inv.supplier_invoice_id_by_invcg_party,
            "document_date": inv.document_date,
            "currency": inv.document_currency,
            "gross_amount": inv.invoice_gross_amount,
            "tax_amount": inv.tax_amount,
            "net_of_lines": sum((i.supplier_invoice_item_amount for i in inv.items), Decimal("0")),
            "tax_number_on_invoice": inv.supplier_tax_number,
            "bank_account_on_invoice": mask(inv.supplier_bank_account, user),
        },
        "purchase_orders": [
            {"purchase_order": p.purchase_order, "purchase_order_date": p.purchase_order_date}
            for p in pos.values()
        ],
        "lines": lines,
        "exceptions": [
            {
                "id": e.id,
                "code": e.code,
                "tolerance_key": e.tolerance_key,
                "severity": e.severity,
                "amount_at_risk": e.amount_at_risk,
                "status": e.status,
                "supplier_invoice_item": e.supplier_invoice_item,
                "message": e.details.get("message"),
            }
            for e in sorted(inv.exceptions, key=lambda e: -SEVERITY_RANK.get(e.severity, 0))
        ],
        "audit": [
            {
                "occurred_at": a.occurred_at,
                "actor": a.actor,
                "action": a.action,
                "payload": a.payload,
                "note": a.note,
            }
            for a in audit
        ],
    }


@router.post("/{invoice}/{fiscal_year}/explain")
def explain(
    invoice: str,
    fiscal_year: str,
    session: Session = Depends(get_session),
    llm: LLMClient = Depends(get_llm),
    user: User = Depends(current_user),
):
    inv = _invoice(session, invoice, fiscal_year)
    try:
        return ExceptionExplainer(llm, session).explain(inv, actor=user.username).to_dict()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


class Decision(BaseModel):
    note: str = Field(min_length=5, max_length=1000, description="Reason, required by policy 5.1")


def check_release_authority(inv: SupplierInvoiceRow, user: User) -> None:
    """Policy 5.2: clerks release below $1,000 at risk and never fraud-risk blocks."""
    open_exc = [e for e in inv.exceptions if e.status == ExceptionStatus.OPEN]
    fraud = any(ExceptionCode(e.code) in FRAUD_RISK for e in open_exc)
    at_risk = sum((e.amount_at_risk for e in open_exc), Decimal("0"))
    if user.role == Role.AP_SUPERVISOR:
        return
    if fraud:
        raise HTTPException(
            403, "fraud-risk blocks can only be released by the AP supervisor (5.2)"
        )
    if at_risk >= CLERK_RELEASE_LIMIT:
        raise HTTPException(403, f"amount at risk ${at_risk:,.2f} needs the AP supervisor (5.2)")


def _decide(session, inv, user, decision: Decision, status: InvoiceStatus, action: str):
    if inv.status != InvoiceStatus.BLOCKED:
        raise HTTPException(409, f"invoice is {inv.status}, not blocked")
    resolved = []
    for e in inv.exceptions:
        if e.status == ExceptionStatus.OPEN:
            e.status = ExceptionStatus.RESOLVED.value
            resolved.append(e.code)
    previous_block = inv.payment_block
    inv.status = status.value
    inv.payment_block = None
    session.add(
        AuditEventRow(
            actor=user.username,
            action=action,
            entity_type="supplier_invoice",
            entity_id=f"{inv.supplier_invoice}/{inv.fiscal_year}",
            payload={
                "role": user.role.value,
                "previous_block": previous_block,
                "resolved_exceptions": resolved,
            },
            note=decision.note,
        )
    )
    session.flush()
    return {
        "supplier_invoice": inv.supplier_invoice,
        "fiscal_year": inv.fiscal_year,
        "status": inv.status,
        "resolved_exceptions": resolved,
    }


@router.post("/{invoice}/{fiscal_year}/release")
def release(
    invoice: str,
    fiscal_year: str,
    decision: Decision,
    session: Session = Depends(get_session),
    user: User = Depends(require(Role.AP_CLERK, Role.AP_SUPERVISOR)),
):
    """Release the payment block (SAP MRBR)."""
    inv = _invoice(session, invoice, fiscal_year)
    try:
        check_release_authority(inv, user)
    except HTTPException as denied:
        # Attempts beyond one's authority are evidence an auditor wants. The request's
        # own transaction rolls back on the error, so record it in a separate one.
        with session_scope(session.get_bind()) as audit_session:
            audit_session.add(
                AuditEventRow(
                    actor=user.username,
                    action="invoice.release_denied",
                    entity_type="supplier_invoice",
                    entity_id=f"{invoice}/{fiscal_year}",
                    payload={"role": user.role.value, "reason": denied.detail},
                    note=decision.note,
                )
            )
        raise
    return _decide(session, inv, user, decision, InvoiceStatus.RELEASED, "invoice.released")


@router.post("/{invoice}/{fiscal_year}/reject")
def reject(
    invoice: str,
    fiscal_year: str,
    decision: Decision,
    session: Session = Depends(get_session),
    user: User = Depends(require(Role.AP_CLERK, Role.AP_SUPERVISOR)),
):
    """Reject the invoice back to the supplier (for example a confirmed duplicate)."""
    inv = _invoice(session, invoice, fiscal_year)
    return _decide(session, inv, user, decision, InvoiceStatus.REJECTED, "invoice.rejected")


exceptions_router = APIRouter(prefix="/api/exceptions", tags=["invoices"])


@exceptions_router.get("")
def list_exceptions(
    status: str = "open",
    code: ExceptionCode | None = None,
    limit: int = Query(100, le=1000),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    q = select(InvoiceExceptionRow).where(InvoiceExceptionRow.status == status)
    if code:
        q = q.where(InvoiceExceptionRow.code == code.value)
    rows = session.scalars(q.order_by(InvoiceExceptionRow.amount_at_risk.desc()).limit(limit))
    return [
        {
            "id": e.id,
            "supplier_invoice": e.supplier_invoice,
            "fiscal_year": e.fiscal_year,
            "code": e.code,
            "tolerance_key": e.tolerance_key,
            "severity": e.severity,
            "amount_at_risk": e.amount_at_risk,
            "message": e.details.get("message"),
        }
        for e in rows
    ]
