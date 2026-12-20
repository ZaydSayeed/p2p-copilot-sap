"""Decide how far to trust each extracted field.

The model's own confidence is not used. Each value is checked against the document:

  - grounding: the value must appear in the source text (after normalizing currency
    symbols, thousands separators and date formats). A value the model "computed" or
    invented will usually fail this.
  - parsing: dates and numbers must parse.
  - parsing: numbers must be ONLY digits, separators and a currency mark. OCR noise such
    as "5,979.5ął" is rejected, never silently stripped to a different number.
  - line arithmetic: quantity x unit price must equal the line amount, within the
    rounding of a printed unit price.
  - totals arithmetic: the lines must add up to the subtotal, and subtotal + tax to the
    total. Grounding alone cannot catch a swap (the subtotal read as the tax is still a
    number on the page); arithmetic can.

A document whose own totals do not add up is sent to a person too. That costs nothing
in safety: the invoice is stopped either way, and a person sees why.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from app.extraction.schema import ExtractedInvoice

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"]

# Fields that must be trustworthy before an invoice can be matched without a person.
CRITICAL_FIELDS = {
    "invoice_number",
    "invoice_date",
    "supplier",
    "subtotal",
    "tax",
    "total",
    "totals",
    "po_number",
    "lines",
    # The fraud and tax checks compare these with the supplier master record. A value the
    # model invented, or one printed but not read, would switch those checks off silently.
    "supplier_tax_id",
    "bank_account",
}
PRINTED = {
    "bank_account": re.compile(r"(?i)\b(?:account|acct|iban)\b[^\n]{0,40}?\d[\d\- ]{5,}"),
    "supplier_tax_id": re.compile(r"(?i)\b(?:tax\s*id|vat|ein|tin)\b[^\n]{0,20}?\d[\d\- ]{5,}"),
}
NUMBER = re.compile(
    r"^\s*(?:USD|\$)?\s*-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*$|^\s*(?:USD|\$)?\s*-?\d+(?:\.\d+)?\s*$"
)
CENT = Decimal("0.01")


def to_decimal(value: str | None) -> Decimal | None:
    """Parse a printed amount strictly. Anything but digits, thousands separators, one
    decimal point and a currency mark returns None (and so goes to review)."""
    if value is None or not NUMBER.match(str(value)):
        return None
    try:
        return Decimal(re.sub(r"[^\d.\-]", "", str(value)))
    except InvalidOperation:
        return None


def normalize_text(text: str) -> str:
    """Lowercase, drop currency marks and thousands separators, collapse whitespace."""
    t = text.lower().replace("usd", " ").replace("$", " ")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    return re.sub(r"\s+", " ", t)


def number_in_text(value: Decimal, text_norm: str) -> bool:
    candidates = {f"{value:.2f}", f"{value.normalize():f}"}
    if value == value.to_integral_value():
        candidates.add(str(int(value)))
    q4 = f"{value:.4f}".rstrip("0").rstrip(".")
    candidates.add(q4)
    return any(re.search(rf"(?<![\d.]){re.escape(c)}(?![\d])", text_norm) for c in candidates)


def string_in_text(value: str, text_norm: str) -> bool:
    v = re.sub(r"\s+", " ", value.lower()).strip()
    return bool(v) and v in text_norm


def parse_iso_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def date_in_text(d: date, text: str) -> bool:
    lowered = text.lower()
    renders = {d.strftime(fmt).lower() for fmt in DATE_FORMATS}
    renders.add(d.strftime("%d %b %Y").lower().lstrip("0"))
    return any(r in lowered for r in renders)


@dataclass
class ValidationReport:
    flags: dict[str, str] = field(default_factory=dict)  # field -> reason it needs review
    line_flags: dict[int, str] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)  # informational, no review needed

    @property
    def needs_review(self) -> bool:
        return bool(CRITICAL_FIELDS & set(self.flags)) or bool(self.line_flags)

    def flag(self, name: str, reason: str) -> None:
        self.flags.setdefault(name, reason)


def validate(extracted: ExtractedInvoice, source_text: str) -> ValidationReport:
    report = ValidationReport()
    norm = normalize_text(source_text)

    if not string_in_text(extracted.invoice_number, norm):
        report.flag("invoice_number", "not found in document")

    d = parse_iso_date(extracted.invoice_date)
    if d is None:
        report.flag("invoice_date", "not a valid date")
    elif not date_in_text(d, source_text):
        report.flag("invoice_date", "date not found in document in any known format")

    if not string_in_text(extracted.po_number, norm):
        report.flag("po_number", "not found in document")

    for name in ("supplier_tax_id", "bank_account"):
        value = getattr(extracted, name)
        if value is not None and not string_in_text(value, norm):
            report.flag(name, "not found in document")
        elif value is None and PRINTED[name].search(source_text):
            report.flag(name, "printed on the invoice but not read")

    for name in ("subtotal", "tax", "total"):
        value = to_decimal(getattr(extracted, name))
        if value is None:
            report.flag(name, "not a number")
        elif not number_in_text(value, norm):
            report.flag(name, "amount not found in document")

    if not extracted.lines:
        report.flag("lines", "no line items extracted")
    amounts = [to_decimal(line.amount) for line in extracted.lines]
    subtotal, tax, total = map(to_decimal, (extracted.subtotal, extracted.tax, extracted.total))
    if None not in (subtotal, tax, total) and amounts and None not in amounts:
        if abs(sum(amounts) - subtotal) >= CENT:
            report.flag("totals", f"lines add up to {sum(amounts)}, subtotal says {subtotal}")
        elif abs(subtotal + tax - total) >= CENT:
            report.flag("totals", f"subtotal {subtotal} + tax {tax} != total {total}")
    for i, line in enumerate(extracted.lines):
        if not re.fullmatch(r"\d{1,5}", line.po_item.strip()):
            report.line_flags[i] = f"PO line '{line.po_item}' is not a line number"
            continue
        qty, price, amount = map(to_decimal, (line.quantity, line.unit_price, line.amount))
        if None in (qty, price, amount):
            report.line_flags[i] = "quantity, price or amount is not a number"
            continue
        if not (number_in_text(qty, norm) and number_in_text(amount, norm)):
            report.line_flags[i] = "quantity or amount not found in document"
            continue
        # A printed unit price is rounded (up to 4 decimals), so allow that rounding.
        if abs(qty * price - amount) > max(Decimal("0.02"), qty * Decimal("0.00006")):
            report.line_flags[i] = f"{qty} x {price} != {amount}"
    return report
