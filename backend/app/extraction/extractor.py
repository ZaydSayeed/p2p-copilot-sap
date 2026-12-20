"""Invoice extraction: PDF text -> Granite structured output -> validated SAP invoice.

The output is a SAP-shaped ``SupplierInvoice`` plus a review decision. Two lookups turn
what the supplier printed into SAP keys:

  - Supplier determination: the printed tax ID is matched against supplier master data;
    if there is none, the printed name is fuzzy-matched. No confident match means a
    person must assign the supplier.
  - PO references: the printed PO number and line number ('10') become the SAP PO item
    key ('00010').
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from pydantic import ValidationError

from app.domain.models import PurchaseOrder, Supplier, SupplierInvoice, SupplierInvoiceItem
from app.extraction.prompts import EXTRACTION_PROMPT_VERSION, EXTRACTION_SYSTEM, EXTRACTION_USER
from app.extraction.schema import JSON_SCHEMA, ExtractedInvoice
from app.extraction.validation import ValidationReport, parse_iso_date, to_decimal, validate
from app.llm import LLMClient, LLMResponse

NAME_MATCH_THRESHOLD = 0.85


@dataclass
class ExtractionResult:
    supplier_invoice: str
    invoice: SupplierInvoice | None
    extracted: ExtractedInvoice | None
    report: ValidationReport
    llm: LLMResponse | None
    prompt_version: str = EXTRACTION_PROMPT_VERSION
    errors: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return self.invoice is None or self.report.needs_review


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def resolve_ambiguous_date(
    model_date: date, source_text: str, po_date: date | None
) -> tuple[date, bool]:
    """A slash date such as 09/02/2026 reads as Sept 2 (US) or 9 Feb (day first). When the
    document is ambiguous, pick the reading on or after the PO date and closest to it: an
    invoice cannot predate its order by months. Returns (date, was_ambiguous)."""
    if model_date.day > 12 or model_date.day == model_date.month:
        return model_date, False
    swapped = date(model_date.year, model_date.day, model_date.month)
    printed = {model_date.strftime("%m/%d/%Y"), model_date.strftime("%d/%m/%Y")}
    if not any(p in source_text for p in printed):
        return model_date, False  # not printed as a slash date, so not ambiguous
    if po_date is None:
        return model_date, True
    candidates = [d for d in (model_date, swapped) if d >= po_date] or [model_date, swapped]
    return min(candidates, key=lambda d: abs((d - po_date).days)), True


def clean_identifier(value: str | None) -> str | None:
    """Tax IDs and bank accounts are sometimes copied with surrounding text ("CA Tax ID:
    30-2844290", "Remit payment to account: ACCT-93213 Currency: USD."). Keep the token
    that holds the identifier: the longest one with at least four digits."""
    if value is None:
        return None
    tokens = [t.strip(".,;:") for t in value.split()]
    candidates = [t for t in tokens if sum(ch.isdigit() for ch in t) >= 4]
    return max(candidates, key=len) if candidates else value.strip() or None


def determine_supplier(extracted: ExtractedInvoice, suppliers: list[Supplier]) -> Supplier | None:
    tax = _digits(extracted.supplier_tax_id)
    if tax:
        for s in suppliers:
            if _digits(s.tax_number) == tax:
                return s
    best, score = None, 0.0
    name = extracted.supplier_name.lower().strip()
    for s in suppliers:
        ratio = SequenceMatcher(None, name, s.supplier_name.lower()).ratio()
        if ratio > score:
            best, score = s, ratio
    return best if score >= NAME_MATCH_THRESHOLD else None


class InvoiceExtractor:
    def __init__(
        self,
        llm: LLMClient,
        suppliers: list[Supplier],
        purchase_orders: list[PurchaseOrder] | None = None,
    ) -> None:
        self.llm = llm
        self.suppliers = suppliers
        self.po_dates = {p.purchase_order: p.purchase_order_date for p in purchase_orders or []}
        self.po_items = {
            p.purchase_order: {i.purchase_order_item for i in p.items}
            for p in purchase_orders or []
        }

    def extract(self, document_text: str, supplier_invoice: str) -> ExtractionResult:
        response = self.llm.chat(
            EXTRACTION_SYSTEM, EXTRACTION_USER.format(document=document_text), JSON_SCHEMA
        )
        return self.from_response(response, document_text, supplier_invoice)

    def from_response(
        self, response: LLMResponse, document_text: str, supplier_invoice: str
    ) -> ExtractionResult:
        """Validate and convert a model response (also used to re-score cached responses)."""
        try:
            extracted = ExtractedInvoice.model_validate_json(response.content)
            extracted = extracted.model_copy(
                update={
                    "supplier_tax_id": clean_identifier(extracted.supplier_tax_id),
                    "bank_account": clean_identifier(extracted.bank_account),
                }
            )
        except ValidationError as exc:
            report = ValidationReport()
            report.flag("lines", "model output did not match the schema")
            return ExtractionResult(
                supplier_invoice, None, None, report, response, errors=[str(exc)]
            )

        report = validate(extracted, document_text)
        invoice = self.to_sap_invoice(extracted, supplier_invoice, report, document_text)
        return ExtractionResult(supplier_invoice, invoice, extracted, report, response)

    def to_sap_invoice(
        self,
        extracted: ExtractedInvoice,
        supplier_invoice: str,
        report: ValidationReport,
        document_text: str = "",
    ) -> SupplierInvoice | None:
        po_number = _digits(extracted.po_number)
        # OCR can garble a PO number into something that is on the page but is not a PO
        # ("4500000005" read as "450000000śł"); grounding alone does not catch that.
        # Checked before any early return so the flag never depends on the supplier match.
        if self.po_items and po_number not in self.po_items:
            report.flag("po_number", f"no purchase order {po_number or '(blank)'} in SAP")

        supplier = determine_supplier(extracted, self.suppliers)
        if supplier is None:
            report.flag("supplier", "no confident match in supplier master data")
            return None
        doc_date = parse_iso_date(extracted.invoice_date)
        total, tax = to_decimal(extracted.total), to_decimal(extracted.tax)
        if doc_date is None or total is None or tax is None:
            return None
        resolved, ambiguous = resolve_ambiguous_date(
            doc_date, document_text, self.po_dates.get(po_number)
        )
        if ambiguous:
            report.notes["invoice_date"] = (
                f"ambiguous slash date; read as {resolved.isoformat()} using the PO date"
            )
            doc_date = resolved

        items = []
        for i, line in enumerate(extracted.lines):
            qty, amount = to_decimal(line.quantity), to_decimal(line.amount)
            if qty is None or amount is None or not _digits(line.po_item):
                report.line_flags.setdefault(i, "line cannot be converted")
                continue
            po, po_item = _digits(extracted.po_number), _digits(line.po_item).zfill(5)
            # A number that is on the page but not a line of the PO is usually a part
            # number read from the description (e.g. bearing "30206").
            if po in self.po_items and po_item not in self.po_items[po]:
                report.line_flags.setdefault(i, f"PO {po} has no line {po_item}")
            if not line.unit.strip():
                report.line_flags.setdefault(i, "unit of measure missing")
            items.append(
                SupplierInvoiceItem(
                    supplier_invoice_item=str(i + 1).zfill(6),
                    purchase_order=_digits(extracted.po_number),
                    purchase_order_item=_digits(line.po_item).zfill(5),
                    quantity_in_purchase_order_unit=qty,
                    purchase_order_quantity_unit=line.unit.strip().upper(),
                    supplier_invoice_item_amount=amount,
                )
            )
        return SupplierInvoice(
            supplier_invoice=supplier_invoice,
            fiscal_year=str(doc_date.year),
            invoicing_party=supplier.supplier,
            supplier_invoice_id_by_invcg_party=extracted.invoice_number.strip(),
            document_date=doc_date,
            document_currency=(extracted.currency or "USD").upper(),
            invoice_gross_amount=total,
            tax_amount=tax,
            supplier_tax_number=extracted.supplier_tax_id,
            supplier_bank_account=extracted.bank_account,
            items=items,
        )
