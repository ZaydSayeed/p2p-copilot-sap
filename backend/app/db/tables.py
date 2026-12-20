"""PostgreSQL schema for SAP S/4HANA procure-to-pay data.

Tables mirror the S/4HANA business objects, and each column comment names the SAP API
field it holds. Keys follow SAP: invoices and material documents are keyed by document
number plus fiscal year.

Money is NUMERIC(15,2) and quantities are NUMERIC(13,3), the same precision SAP uses
(CURR and QUAN fields). Floating point is never used.

Invoice lines deliberately do NOT carry a foreign key to purchase-order items: a supplier
can bill a PO line that does not exist, and that is an exception to catch, not a row the
database should reject.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Money = Numeric(15, 2)
Quantity = Numeric(13, 3)


class Base(DeclarativeBase):
    pass


def sap(field: str) -> str:
    return f"SAP field: {field}"


class InvoiceStatus(StrEnum):
    RECEIVED = "received"  # loaded, not yet matched
    POSTED = "posted"  # matched within tolerance, ready for payment
    BLOCKED = "blocked"  # posted with a payment block, waiting in the exceptions queue
    RELEASED = "released"  # block released by a person (MRBR equivalent)
    REJECTED = "rejected"  # sent back to the supplier


class ExceptionStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


# --------------------------------------------------------------------------- master data


class SupplierRow(Base):
    __tablename__ = "suppliers"
    __table_args__ = {"comment": "Supplier master (API_BUSINESS_PARTNER / A_Supplier)"}

    supplier: Mapped[str] = mapped_column(String(10), primary_key=True, comment=sap("Supplier"))
    supplier_name: Mapped[str] = mapped_column(String(80), comment=sap("SupplierName"))
    country: Mapped[str] = mapped_column(String(3), comment=sap("Country"))
    tax_number: Mapped[str | None] = mapped_column(String(20), comment=sap("TaxNumber1"))
    bank_account: Mapped[str | None] = mapped_column(String(34), comment=sap("BankAccount"))
    payment_terms: Mapped[str | None] = mapped_column(String(12), comment=sap("PaymentTerms"))


class MaterialRow(Base):
    __tablename__ = "materials"
    __table_args__ = {"comment": "Material master"}

    material: Mapped[str] = mapped_column(String(18), primary_key=True, comment=sap("Material"))
    material_description: Mapped[str] = mapped_column(
        String(80), comment=sap("MaterialDescription")
    )
    base_unit: Mapped[str] = mapped_column(String(3), comment=sap("BaseUnit"))


class PurchaseContractRow(Base):
    __tablename__ = "purchase_contracts"
    __table_args__ = {"comment": "Outline agreements (API_PURCHASECONTRACT_PROCESS_SRV)"}

    purchase_contract: Mapped[str] = mapped_column(
        String(10), primary_key=True, comment=sap("PurchaseContract")
    )
    supplier: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier"), index=True)
    document_currency: Mapped[str] = mapped_column(String(5), comment=sap("DocumentCurrency"))
    validity_start_date: Mapped[date] = mapped_column(Date, comment=sap("ValidityStartDate"))
    validity_end_date: Mapped[date] = mapped_column(Date, comment=sap("ValidityEndDate"))

    items: Mapped[list[PurchaseContractItemRow]] = relationship(
        back_populates="contract",
        cascade="all, delete-orphan",
        order_by="PurchaseContractItemRow.purchase_contract_item",
    )


class PurchaseContractItemRow(Base):
    __tablename__ = "purchase_contract_items"

    purchase_contract: Mapped[str] = mapped_column(
        ForeignKey("purchase_contracts.purchase_contract", ondelete="CASCADE"), primary_key=True
    )
    purchase_contract_item: Mapped[str] = mapped_column(
        String(5), primary_key=True, comment=sap("PurchaseContractItem")
    )
    material: Mapped[str] = mapped_column(ForeignKey("materials.material"))
    contract_net_price_amount: Mapped[Decimal] = mapped_column(
        Money, comment=sap("ContractNetPriceAmount")
    )
    order_price_unit: Mapped[str] = mapped_column(String(3), comment=sap("OrderPriceUnit"))

    contract: Mapped[PurchaseContractRow] = relationship(back_populates="items")


# --------------------------------------------------------------------------- purchase orders


class PurchaseOrderRow(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = {"comment": "Purchase orders, ME21N (API_PURCHASEORDER_PROCESS_SRV)"}

    purchase_order: Mapped[str] = mapped_column(
        String(10), primary_key=True, comment=sap("PurchaseOrder")
    )
    supplier: Mapped[str] = mapped_column(ForeignKey("suppliers.supplier"), index=True)
    company_code: Mapped[str] = mapped_column(String(4), comment=sap("CompanyCode"))
    purchase_order_date: Mapped[date] = mapped_column(Date, comment=sap("PurchaseOrderDate"))
    document_currency: Mapped[str] = mapped_column(String(5), comment=sap("DocumentCurrency"))

    items: Mapped[list[PurchaseOrderItemRow]] = relationship(
        back_populates="purchase_order_row",
        cascade="all, delete-orphan",
        order_by="PurchaseOrderItemRow.purchase_order_item",
    )


class PurchaseOrderItemRow(Base):
    __tablename__ = "purchase_order_items"

    purchase_order: Mapped[str] = mapped_column(
        ForeignKey("purchase_orders.purchase_order", ondelete="CASCADE"), primary_key=True
    )
    purchase_order_item: Mapped[str] = mapped_column(
        String(5), primary_key=True, comment=sap("PurchaseOrderItem")
    )
    material: Mapped[str] = mapped_column(ForeignKey("materials.material"), index=True)
    plant: Mapped[str] = mapped_column(String(4), comment=sap("Plant"))
    order_quantity: Mapped[Decimal] = mapped_column(Quantity, comment=sap("OrderQuantity"))
    purchase_order_quantity_unit: Mapped[str] = mapped_column(
        String(3), comment=sap("PurchaseOrderQuantityUnit")
    )
    net_price_amount: Mapped[Decimal] = mapped_column(Money, comment=sap("NetPriceAmount"))
    net_price_quantity: Mapped[Decimal] = mapped_column(
        Quantity, default=Decimal("1"), comment=sap("NetPriceQuantity")
    )
    purchase_contract: Mapped[str | None] = mapped_column(
        ForeignKey("purchase_contracts.purchase_contract"), comment=sap("PurchaseContract")
    )

    purchase_order_row: Mapped[PurchaseOrderRow] = relationship(back_populates="items")


# --------------------------------------------------------------------------- goods receipts


class MaterialDocumentRow(Base):
    __tablename__ = "material_documents"
    __table_args__ = {"comment": "Goods receipts, MIGO movement type 101"}

    material_document: Mapped[str] = mapped_column(
        String(10), primary_key=True, comment=sap("MaterialDocument")
    )
    material_document_year: Mapped[str] = mapped_column(
        String(4), primary_key=True, comment=sap("MaterialDocumentYear")
    )
    posting_date: Mapped[date] = mapped_column(Date, comment=sap("PostingDate"))

    items: Mapped[list[MaterialDocumentItemRow]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="MaterialDocumentItemRow.material_document_item",
    )


class MaterialDocumentItemRow(Base):
    __tablename__ = "material_document_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["material_document", "material_document_year"],
            ["material_documents.material_document", "material_documents.material_document_year"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["purchase_order", "purchase_order_item"],
            ["purchase_order_items.purchase_order", "purchase_order_items.purchase_order_item"],
        ),
        Index("ix_gr_items_po_item", "purchase_order", "purchase_order_item"),
    )

    material_document: Mapped[str] = mapped_column(String(10), primary_key=True)
    material_document_year: Mapped[str] = mapped_column(String(4), primary_key=True)
    material_document_item: Mapped[str] = mapped_column(
        String(4), primary_key=True, comment=sap("MaterialDocumentItem")
    )
    purchase_order: Mapped[str] = mapped_column(String(10), comment=sap("PurchaseOrder"))
    purchase_order_item: Mapped[str] = mapped_column(String(5), comment=sap("PurchaseOrderItem"))
    material: Mapped[str] = mapped_column(ForeignKey("materials.material"))
    quantity_in_entry_unit: Mapped[Decimal] = mapped_column(
        Quantity, comment=sap("QuantityInEntryUnit")
    )
    entry_unit: Mapped[str] = mapped_column(String(3), comment=sap("EntryUnit"))
    goods_movement_type: Mapped[str] = mapped_column(String(3), comment=sap("GoodsMovementType"))

    document: Mapped[MaterialDocumentRow] = relationship(back_populates="items")


# --------------------------------------------------------------------------- supplier invoices


class SupplierInvoiceRow(Base):
    __tablename__ = "supplier_invoices"
    __table_args__ = (
        Index(
            "ix_invoices_supplier_reference",
            "invoicing_party",
            "supplier_invoice_id_by_invcg_party",
        ),
        {"comment": "Supplier invoices, MIRO (API_SUPPLIERINVOICE_PROCESS_SRV)"},
    )

    supplier_invoice: Mapped[str] = mapped_column(
        String(10), primary_key=True, comment=sap("SupplierInvoice")
    )
    fiscal_year: Mapped[str] = mapped_column(String(4), primary_key=True, comment=sap("FiscalYear"))
    invoicing_party: Mapped[str] = mapped_column(
        ForeignKey("suppliers.supplier"), comment=sap("InvoicingParty")
    )
    supplier_invoice_id_by_invcg_party: Mapped[str] = mapped_column(
        String(16), comment=sap("SupplierInvoiceIDByInvcgParty")
    )
    document_date: Mapped[date] = mapped_column(Date, index=True, comment=sap("DocumentDate"))
    document_currency: Mapped[str] = mapped_column(String(5), comment=sap("DocumentCurrency"))
    invoice_gross_amount: Mapped[Decimal] = mapped_column(Money, comment=sap("InvoiceGrossAmount"))
    tax_amount: Mapped[Decimal] = mapped_column(Money, comment=sap("TaxAmount"))
    supplier_tax_number: Mapped[str | None] = mapped_column(
        String(20), comment="Tax number as printed on the invoice"
    )
    supplier_bank_account: Mapped[str | None] = mapped_column(
        String(34), comment="Bank account as printed on the invoice"
    )
    status: Mapped[str] = mapped_column(String(12), default=InvoiceStatus.RECEIVED, index=True)
    payment_block: Mapped[str | None] = mapped_column(
        String(1), comment=sap("PaymentBlockingReason")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list[SupplierInvoiceItemRow]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="SupplierInvoiceItemRow.supplier_invoice_item",
    )
    exceptions: Mapped[list[InvoiceExceptionRow]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )


class SupplierInvoiceItemRow(Base):
    __tablename__ = "supplier_invoice_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["supplier_invoice", "fiscal_year"],
            ["supplier_invoices.supplier_invoice", "supplier_invoices.fiscal_year"],
            ondelete="CASCADE",
        ),
        Index("ix_invoice_items_po_item", "purchase_order", "purchase_order_item"),
        {"comment": "Invoice lines with PO reference (A_SuplrInvcItemPurOrdRef)"},
    )

    supplier_invoice: Mapped[str] = mapped_column(String(10), primary_key=True)
    fiscal_year: Mapped[str] = mapped_column(String(4), primary_key=True)
    supplier_invoice_item: Mapped[str] = mapped_column(
        String(6), primary_key=True, comment=sap("SupplierInvoiceItem")
    )
    purchase_order: Mapped[str] = mapped_column(String(10), comment=sap("PurchaseOrder"))
    purchase_order_item: Mapped[str] = mapped_column(String(5), comment=sap("PurchaseOrderItem"))
    quantity_in_purchase_order_unit: Mapped[Decimal] = mapped_column(
        Quantity, comment=sap("QuantityInPurchaseOrderUnit")
    )
    purchase_order_quantity_unit: Mapped[str] = mapped_column(
        String(3), comment=sap("PurchaseOrderQuantityUnit")
    )
    supplier_invoice_item_amount: Mapped[Decimal] = mapped_column(
        Money, comment=sap("SupplierInvoiceItemAmount")
    )

    invoice: Mapped[SupplierInvoiceRow] = relationship(back_populates="items")


# --------------------------------------------------------------------------- exceptions and audit


class InvoiceExceptionRow(Base):
    __tablename__ = "invoice_exceptions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["supplier_invoice", "fiscal_year"],
            ["supplier_invoices.supplier_invoice", "supplier_invoices.fiscal_year"],
            ondelete="CASCADE",
        ),
        Index("ix_exceptions_invoice", "supplier_invoice", "fiscal_year"),
        {"comment": "Exceptions raised by the matching engine"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    supplier_invoice: Mapped[str] = mapped_column(String(10))
    fiscal_year: Mapped[str] = mapped_column(String(4))
    supplier_invoice_item: Mapped[str | None] = mapped_column(String(6))
    code: Mapped[str] = mapped_column(String(32), index=True)
    tolerance_key: Mapped[str | None] = mapped_column(String(2), comment="SAP OMR6 tolerance key")
    severity: Mapped[str] = mapped_column(String(10), index=True)
    amount_at_risk: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(10), default=ExceptionStatus.OPEN, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    invoice: Mapped[SupplierInvoiceRow] = relationship(back_populates="exceptions")


class AuditEventRow(Base):
    """Append-only audit trail. A database trigger (see the initial migration) rejects
    UPDATE and DELETE, so the history cannot be rewritten through the application."""

    __tablename__ = "audit_events"
    __table_args__ = {"comment": "Append-only: UPDATE and DELETE are blocked by trigger"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    actor: Mapped[str] = mapped_column(String(64), comment="User or 'system' / 'ai:<model>'")
    action: Mapped[str] = mapped_column(String(48), index=True)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    note: Mapped[str | None] = mapped_column(Text)


class EvaluationLabelRow(Base):
    """Ground-truth exception labels for synthetic invoices, used only by the evaluation
    harness. Kept separate so the application itself never reads them."""

    __tablename__ = "eval_labels"

    supplier_invoice: Mapped[str] = mapped_column(String(10), primary_key=True)
    fiscal_year: Mapped[str] = mapped_column(String(4), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), primary_key=True)


# --------------------------------------------------------------------------- AI layer

EMBEDDING_DIM = 768  # IBM granite-embedding:278m


class PolicyChunkRow(Base):
    """One section of the procurement policy, embedded for retrieval (RAG)."""

    __tablename__ = "policy_chunks"
    __table_args__ = {"comment": "Policy sections with embeddings (pgvector) for RAG"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    document: Mapped[str] = mapped_column(String(64))
    section: Mapped[str] = mapped_column(String(16), index=True, comment="e.g. 3.2")
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))


class LLMCallRow(Base):
    """Every model call, for governance: what was asked, which model and prompt version
    answered, how long it took, what it cost in tokens, and whether its output passed
    validation."""

    __tablename__ = "llm_calls"
    __table_args__ = {"comment": "Log of every LLM call (model, prompt version, tokens)"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    purpose: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(48))
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(32), index=True)
    latency_ms: Mapped[int] = mapped_column(Integer)
    prompt_tokens: Mapped[int] = mapped_column(Integer)
    completion_tokens: Mapped[int] = mapped_column(Integer)
    valid: Mapped[bool] = mapped_column(Boolean)
    output: Mapped[dict] = mapped_column(JSONB, default=dict)
