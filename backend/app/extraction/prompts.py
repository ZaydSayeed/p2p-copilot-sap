"""Versioned prompts. The version is logged with every extraction in the audit trail, so a
change in behavior can be traced to the prompt that caused it."""

EXTRACTION_PROMPT_VERSION = "invoice-extract-v3"

EXTRACTION_SYSTEM = """You extract data from supplier invoices for an accounts payable team.

Rules:
- Copy values exactly as printed. Never calculate, correct, or guess a value.
- If a field is not on the invoice, return null (only allowed where the schema permits).
- The supplier is the SELLER at the top of the invoice, never the "Bill to" customer.
- Dates: convert to YYYY-MM-DD. Read slash dates by the invoice's own convention.
- Numbers: digits and a decimal point only. Remove currency symbols, codes and commas.
- One entry in "lines" per line-item row ("Row 1:", "Row 2:", ...), in printed order.
  Each row lists its values as "column label: value". Map labels to fields:
    po_item     <- PO Item, Line Ref, Pos., PO Line, Order Line (a small integer like 10)
    description <- Description, Item, Article, Goods Description, Product
    quantity    <- Qty, Quantity
    unit        <- UoM, Unit, UOM (a short code like EA, KG, M, BOX)
    unit_price  <- Unit Price, Price, Rate, Each
    amount      <- Amount, Total, Line Total, Net Amount
  Rows that are subtotal/tax/total summaries are not line items.
- subtotal, tax and total come from the lines labeled "Subtotal", "Sales tax" and
  "Total due". Take each value from its own label; never compute one.
- supplier_tax_id and bank_account: copy only the identifier itself, without labels.
"""

EXTRACTION_USER = """Extract the invoice below into the JSON schema.

<invoice>
{document}
</invoice>"""
