"""Mapping between domain models (SAP-shaped Pydantic) and database rows.

The matching engine works only on domain models, so it never depends on the database.
These functions are the single place where the two meet.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.tables import (
    EvaluationLabelRow,
    MaterialDocumentItemRow,
    MaterialDocumentRow,
    MaterialRow,
    PurchaseContractItemRow,
    PurchaseContractRow,
    PurchaseOrderItemRow,
    PurchaseOrderRow,
    SupplierInvoiceItemRow,
    SupplierInvoiceRow,
    SupplierRow,
)
from app.domain.exceptions import ExceptionCode
from app.domain.models import (
    Material,
    MaterialDocument,
    MaterialDocumentItem,
    PurchaseContract,
    PurchaseContractItem,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierInvoice,
    SupplierInvoiceItem,
)
from app.synthetic.generator import P2PDataset


def _fields(model) -> dict:
    """Domain model -> column values (Python field names match column names)."""
    return model.model_dump(exclude={"items"})


# --------------------------------------------------------------------------- write


def save_dataset(session: Session, dataset: P2PDataset) -> None:
    """Insert a full dataset. Master data first, then documents, so foreign keys hold."""
    session.add_all(SupplierRow(**_fields(s)) for s in dataset.suppliers)
    session.add_all(MaterialRow(**_fields(m)) for m in dataset.materials)
    session.flush()

    for c in dataset.contracts:
        row = PurchaseContractRow(**_fields(c))
        row.items = [PurchaseContractItemRow(**_fields(i)) for i in c.items]
        session.add(row)
    session.flush()

    for po in dataset.purchase_orders:
        row = PurchaseOrderRow(**_fields(po))
        row.items = [PurchaseOrderItemRow(**_fields(i)) for i in po.items]
        session.add(row)
    session.flush()

    for gr in dataset.goods_receipts:
        row = MaterialDocumentRow(**_fields(gr))
        row.items = [MaterialDocumentItemRow(**_fields(i)) for i in gr.items]
        session.add(row)

    for inv in dataset.invoices:
        save_invoice(session, inv)

    fiscal_year = {i.supplier_invoice: i.fiscal_year for i in dataset.invoices}
    session.add_all(
        EvaluationLabelRow(supplier_invoice=inv, fiscal_year=fiscal_year[inv], code=code)
        for inv, codes in dataset.labels.items()
        for code in codes
    )
    session.flush()


def save_invoice(session: Session, invoice: SupplierInvoice) -> SupplierInvoiceRow:
    row = SupplierInvoiceRow(**_fields(invoice))
    row.items = [SupplierInvoiceItemRow(**_fields(i)) for i in invoice.items]
    session.add(row)
    return row


# --------------------------------------------------------------------------- read


def _columns(row, model) -> dict:
    return {name: getattr(row, name) for name in model.model_fields if name != "items"}


def to_supplier(row: SupplierRow) -> Supplier:
    return Supplier(**_columns(row, Supplier))


def to_material(row: MaterialRow) -> Material:
    return Material(**_columns(row, Material))


def to_contract(row: PurchaseContractRow) -> PurchaseContract:
    return PurchaseContract(
        **_columns(row, PurchaseContract),
        items=[PurchaseContractItem(**_columns(i, PurchaseContractItem)) for i in row.items],
    )


def to_purchase_order(row: PurchaseOrderRow) -> PurchaseOrder:
    return PurchaseOrder(
        **_columns(row, PurchaseOrder),
        items=[PurchaseOrderItem(**_columns(i, PurchaseOrderItem)) for i in row.items],
    )


def to_goods_receipt(row: MaterialDocumentRow) -> MaterialDocument:
    return MaterialDocument(
        **_columns(row, MaterialDocument),
        items=[MaterialDocumentItem(**_columns(i, MaterialDocumentItem)) for i in row.items],
    )


def to_invoice(row: SupplierInvoiceRow) -> SupplierInvoice:
    return SupplierInvoice(
        **_columns(row, SupplierInvoice),
        items=[SupplierInvoiceItem(**_columns(i, SupplierInvoiceItem)) for i in row.items],
    )


def load_dataset(session: Session) -> P2PDataset:
    """Read everything back into domain models (used by the engine and evaluation)."""
    dataset = P2PDataset(
        suppliers=[
            to_supplier(r) for r in session.scalars(select(SupplierRow).order_by("supplier"))
        ],
        materials=[
            to_material(r) for r in session.scalars(select(MaterialRow).order_by("material"))
        ],
        contracts=[
            to_contract(r)
            for r in session.scalars(
                select(PurchaseContractRow)
                .options(selectinload(PurchaseContractRow.items))
                .order_by("purchase_contract")
            )
        ],
        purchase_orders=[
            to_purchase_order(r)
            for r in session.scalars(
                select(PurchaseOrderRow)
                .options(selectinload(PurchaseOrderRow.items))
                .order_by("purchase_order")
            )
        ],
        goods_receipts=[
            to_goods_receipt(r)
            for r in session.scalars(
                select(MaterialDocumentRow)
                .options(selectinload(MaterialDocumentRow.items))
                .order_by("material_document")
            )
        ],
        invoices=[
            to_invoice(r)
            for r in session.scalars(
                select(SupplierInvoiceRow)
                .options(selectinload(SupplierInvoiceRow.items))
                .order_by(SupplierInvoiceRow.document_date, SupplierInvoiceRow.supplier_invoice)
            )
        ],
    )
    labels: dict[str, set[ExceptionCode]] = {i.supplier_invoice: set() for i in dataset.invoices}
    for row in session.scalars(select(EvaluationLabelRow)):
        labels.setdefault(row.supplier_invoice, set()).add(ExceptionCode(row.code))
    dataset.labels = {k: frozenset(v) for k, v in labels.items()}
    return dataset
