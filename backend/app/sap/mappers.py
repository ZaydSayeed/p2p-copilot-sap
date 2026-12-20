"""Map raw S/4HANA OData entities to domain models.

Business rules applied while mapping:
  - Only goods movements of type 101 (goods receipt for a purchase order) that are NOT
    cancelled count as received goods. Other movement types (561 initial stock entry,
    261 goods issue, ...) and cancelled receipts are dropped. Counting a cancelled
    receipt would let an invoice pass for goods the plant never kept.
  - Invoice tax comes from the tax lines (to_SupplierInvoiceTax). If they were not
    expanded, tax is derived as gross minus the sum of PO-reference lines.
"""

from __future__ import annotations

from decimal import Decimal

from app.domain.models import (
    GOODS_RECEIPT_MOVEMENT_TYPE,
    MaterialDocument,
    MaterialDocumentItem,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierInvoice,
    SupplierInvoiceItem,
)
from app.sap.odata import blank_to_none, decimal, nav, pad, parse_date

PO_ITEM_WIDTH = 5
GR_ITEM_WIDTH = 4
INVOICE_ITEM_WIDTH = 6


def supplier_from_sap(e: dict) -> Supplier:
    return Supplier(
        supplier=e["Supplier"],
        supplier_name=e.get("SupplierName") or e["Supplier"],
        country=e.get("Country") or "",
        tax_number=blank_to_none(e.get("TaxNumber1")),
        bank_account=blank_to_none(e.get("BankAccount")),
        payment_terms=blank_to_none(e.get("PaymentTerms")),
    )


def purchase_order_from_sap(e: dict) -> PurchaseOrder:
    items = [
        PurchaseOrderItem(
            purchase_order_item=pad(i["PurchaseOrderItem"], PO_ITEM_WIDTH),
            material=i.get("Material") or "",
            plant=i.get("Plant") or "",
            order_quantity=decimal(i.get("OrderQuantity")),
            purchase_order_quantity_unit=i.get("PurchaseOrderQuantityUnit") or "",
            net_price_amount=decimal(i.get("NetPriceAmount")),
            net_price_quantity=decimal(i.get("NetPriceQuantity"), default="1") or Decimal("1"),
            purchase_contract=blank_to_none(i.get("PurchaseContract")),
        )
        for i in nav(e, "to_PurchaseOrderItem")
    ]
    return PurchaseOrder(
        purchase_order=e["PurchaseOrder"],
        supplier=e["Supplier"],
        company_code=e.get("CompanyCode") or "",
        purchase_order_date=parse_date(e.get("PurchaseOrderDate")),
        document_currency=e.get("DocumentCurrency") or "",
        items=sorted(items, key=lambda i: i.purchase_order_item),
    )


def is_valid_goods_receipt(item: dict) -> bool:
    return (
        item.get("GoodsMovementType") == GOODS_RECEIPT_MOVEMENT_TYPE
        and not item.get("GoodsMovementIsCancelled", False)
        and bool(item.get("PurchaseOrder"))
    )


def goods_receipt_from_sap(e: dict) -> MaterialDocument | None:
    """Return the goods receipt, or None if no item is a valid PO goods receipt."""
    items = [
        MaterialDocumentItem(
            material_document_item=pad(i["MaterialDocumentItem"], GR_ITEM_WIDTH),
            purchase_order=i["PurchaseOrder"],
            purchase_order_item=pad(i["PurchaseOrderItem"], PO_ITEM_WIDTH),
            material=i.get("Material") or "",
            quantity_in_entry_unit=decimal(i.get("QuantityInEntryUnit")),
            entry_unit=i.get("EntryUnit") or "",
            goods_movement_type=i["GoodsMovementType"],
        )
        for i in nav(e, "to_MaterialDocumentItem")
        if is_valid_goods_receipt(i)
    ]
    if not items:
        return None
    return MaterialDocument(
        material_document=e["MaterialDocument"],
        material_document_year=e["MaterialDocumentYear"],
        posting_date=parse_date(e.get("PostingDate")),
        items=sorted(items, key=lambda i: i.material_document_item),
    )


def supplier_invoice_from_sap(e: dict) -> SupplierInvoice:
    items = [
        SupplierInvoiceItem(
            supplier_invoice_item=pad(i["SupplierInvoiceItem"], INVOICE_ITEM_WIDTH),
            purchase_order=i["PurchaseOrder"],
            purchase_order_item=pad(i["PurchaseOrderItem"], PO_ITEM_WIDTH),
            quantity_in_purchase_order_unit=decimal(i.get("QuantityInPurchaseOrderUnit")),
            purchase_order_quantity_unit=i.get("PurchaseOrderQuantityUnit") or "",
            supplier_invoice_item_amount=decimal(i.get("SupplierInvoiceItemAmount")),
        )
        for i in nav(e, "to_SuplrInvcItemPurOrdRef")
    ]
    gross = decimal(e.get("InvoiceGrossAmount"))
    tax_lines = nav(e, "to_SupplierInvoiceTax")
    if tax_lines:
        tax = sum((decimal(t.get("TaxAmount")) for t in tax_lines), Decimal("0"))
    else:
        tax = gross - sum((i.supplier_invoice_item_amount for i in items), Decimal("0"))
    return SupplierInvoice(
        supplier_invoice=e["SupplierInvoice"],
        fiscal_year=e["FiscalYear"],
        invoicing_party=e["InvoicingParty"],
        supplier_invoice_id_by_invcg_party=e.get("SupplierInvoiceIDByInvcgParty") or "",
        document_date=parse_date(e.get("DocumentDate")),
        document_currency=e.get("DocumentCurrency") or "",
        invoice_gross_amount=gross,
        tax_amount=tax,
        items=sorted(items, key=lambda i: i.supplier_invoice_item),
    )
