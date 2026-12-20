"""Run the matching engine over the database and persist the outcome.

For every invoice not yet decided by a person, the run:
  - replaces its open exceptions with the engine's current findings,
  - sets status POSTED (no exceptions) or BLOCKED with SAP payment block R or A,
  - writes an audit event for each blocked invoice plus one summary event.

Invoices a person already RELEASED or REJECTED keep their status and exceptions. They
are still matched, so their quantities count against later invoices.

    python -m app.matching
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.repository import load_dataset
from app.db.tables import (
    AuditEventRow,
    ExceptionStatus,
    InvoiceExceptionRow,
    InvoiceStatus,
    SupplierInvoiceRow,
)
from app.matching.engine import MatchingContext, MatchingEngine
from app.matching.tolerances import DEFAULT_TOLERANCES, Tolerances

ENGINE_ACTOR = "system:matching-engine"
HUMAN_DECIDED = {InvoiceStatus.RELEASED.value, InvoiceStatus.REJECTED.value}


@dataclass(frozen=True)
class RunSummary:
    invoices: int
    posted: int
    blocked: int
    skipped_decided: int
    by_code: dict[str, int]


def run_matching(session: Session, tolerances: Tolerances = DEFAULT_TOLERANCES) -> RunSummary:
    dataset = load_dataset(session)
    context = MatchingContext.build(
        dataset.purchase_orders, dataset.goods_receipts, dataset.contracts, dataset.suppliers
    )
    results = MatchingEngine(context, tolerances).match_all(dataset.invoices)

    rows = {
        (r.supplier_invoice, r.fiscal_year): r for r in session.scalars(select(SupplierInvoiceRow))
    }
    posted = blocked = skipped = 0
    by_code: Counter[str] = Counter()

    for result in results:
        row = rows[(result.supplier_invoice, result.fiscal_year)]
        if row.status in HUMAN_DECIDED:
            skipped += 1
            continue

        session.execute(
            delete(InvoiceExceptionRow).where(
                InvoiceExceptionRow.supplier_invoice == row.supplier_invoice,
                InvoiceExceptionRow.fiscal_year == row.fiscal_year,
                InvoiceExceptionRow.status == ExceptionStatus.OPEN.value,
            )
        )
        for exc in result.exceptions:
            by_code[exc.code.value] += 1
            session.add(
                InvoiceExceptionRow(
                    supplier_invoice=row.supplier_invoice,
                    fiscal_year=row.fiscal_year,
                    supplier_invoice_item=exc.supplier_invoice_item,
                    code=exc.code.value,
                    tolerance_key=exc.tolerance_key,
                    severity=exc.severity.value,
                    amount_at_risk=exc.amount_at_risk,
                    details={**exc.details, "message": exc.message},
                    status=ExceptionStatus.OPEN.value,
                )
            )

        if result.is_blocked:
            blocked += 1
            row.status = InvoiceStatus.BLOCKED.value
            row.payment_block = result.payment_block.value
            session.add(
                AuditEventRow(
                    actor=ENGINE_ACTOR,
                    action="invoice.blocked",
                    entity_type="supplier_invoice",
                    entity_id=f"{row.supplier_invoice}/{row.fiscal_year}",
                    payload={
                        "payment_block": result.payment_block.value,
                        "codes": sorted(result.codes),
                        "amount_at_risk": str(result.amount_at_risk),
                    },
                )
            )
        else:
            posted += 1
            row.status = InvoiceStatus.POSTED.value
            row.payment_block = None

    summary = RunSummary(len(results), posted, blocked, skipped, dict(by_code))
    session.add(
        AuditEventRow(
            actor=ENGINE_ACTOR,
            action="matching.run",
            entity_type="batch",
            entity_id="all",
            payload={
                "invoices": summary.invoices,
                "posted": posted,
                "blocked": blocked,
                "skipped_decided": skipped,
                "by_code": summary.by_code,
                "tolerances": {k: str(v) for k, v in vars(tolerances).items()},
            },
        )
    )
    session.flush()
    return summary
