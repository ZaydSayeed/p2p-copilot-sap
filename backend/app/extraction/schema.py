"""What the model must return for an invoice, and the per-field review flags we attach.

Numbers are strings on purpose: JSON numbers become floats, and floats lose cents.
They are parsed to Decimal after extraction.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedLine(BaseModel):
    po_item: str = Field(description="PO line/item number printed on the invoice, e.g. '10'")
    description: str = Field(description="Item or goods description")
    quantity: str = Field(description="Quantity as printed, digits only, e.g. '703'")
    unit: str = Field(description="Unit of measure code as printed, e.g. EA, KG, M, BOX")
    unit_price: str = Field(description="Unit price, digits and decimal point only, e.g. '1.6181'")
    amount: str = Field(description="Line total, digits and decimal point only, e.g. '1137.52'")


class ExtractedInvoice(BaseModel):
    invoice_number: str = Field(description="The supplier's invoice number/reference as printed")
    invoice_date: str = Field(description="Invoice date converted to ISO format YYYY-MM-DD")
    supplier_name: str = Field(description="The seller's company name (not the bill-to customer)")
    supplier_tax_id: str | None = Field(
        description="The seller's tax ID exactly as printed, or null if the invoice shows none"
    )
    bank_account: str | None = Field(
        description="Account the payment should be sent to, exactly as printed, or null"
    )
    currency: str = Field(description="ISO currency code, e.g. USD")
    po_number: str = Field(description="The customer's purchase order number referenced")
    lines: list[ExtractedLine]
    subtotal: str = Field(description="Subtotal before tax, digits and decimal point only")
    tax: str = Field(description="Tax amount, digits and decimal point only")
    total: str = Field(description="Total amount due, digits and decimal point only")


JSON_SCHEMA = ExtractedInvoice.model_json_schema()
