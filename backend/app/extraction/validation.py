"""Decide how far to trust each extracted field.

The model's own confidence is not used. Each value is checked against the document:

  - grounding: the value must appear in the source text (after normalizing currency
    symbols, thousands separators and date formats). A value the model "computed" or
    invented will usually fail this.
  - parsing: dates and numbers must parse.
  - line arithmetic: quantity x unit price must equal the line amount, within the
    rounding of a printed unit price.

Header arithmetic (lines + tax = total) is deliberately NOT a reliability signal: when
every number is grounded but they do not add up, the document itself is inconsistent,
and that is an exception for the matching engine (BD), not an extraction error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from app.extraction.schema import ExtractedInvoice

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"]

# Fields that must be trustworthy before an invoice can be matched without a person.
CRITICAL_FIELDS = {"invoice_number", "invoice_date", "supplier", "total", "po_number", "lines"}


def to_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", str(value))
    try:
        return Decimal(cleaned) if cleaned not in ("", ".", "-") else None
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

    for name in ("subtotal", "tax", "total"):
        value = to_decimal(getattr(extracted, name))
        if value is None:
            report.flag(name, "not a number")
        elif not number_in_text(value, norm):
            report.flag(name, "amount not found in document")

    if not extracted.lines:
        report.flag("lines", "no line items extracted")
    for i, line in enumerate(extracted.lines):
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
