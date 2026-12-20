"""Extraction pipeline, offline: PDF rendering, table rewriting, grounding checks, date
resolution, supplier determination, and the extractor with a scripted fake LLM. Docling
and Ollama are not needed."""

import json
from datetime import date
from decimal import Decimal

import pypdfium2 as pdfium
import pytest

from app.extraction import InvoiceExtractor, determine_supplier
from app.extraction.extractor import resolve_ambiguous_date
from app.extraction.parsing import tables_to_records
from app.extraction.schema import ExtractedInvoice
from app.extraction.validation import validate
from app.llm import LLMResponse
from app.synthetic import SyntheticP2PGenerator
from app.synthetic.pdf import LAYOUTS, render_invoice_pdf, scan

DOC = """## Invoice
Pinecrest Plastics Co. 669 Commerce Way Monterrey, NL 64000 MX
Tax ID: 64-1162230
Reference: INV6284
Issued: 26 Jan 2026
Customer PO: 4500000054
Row 1: Pos.: 10 | Qty: 703 | Unit: KG | Article: Polypropylene pellets | Rate: USD 1.6181 | Line Total: USD 1,137.52
Subtotal USD 1,137.52
Sales tax USD 93.85
Total due USD 1,231.37
Remit payment to account: ACCT-1480494664
"""

GOOD = {
    "invoice_number": "INV6284",
    "invoice_date": "2026-01-26",
    "supplier_name": "Pinecrest Plastics Co.",
    "supplier_tax_id": "64-1162230",
    "bank_account": "ACCT-1480494664",
    "currency": "USD",
    "po_number": "4500000054",
    "lines": [
        {
            "po_item": "10",
            "description": "Polypropylene pellets",
            "quantity": "703",
            "unit": "KG",
            "unit_price": "1.6181",
            "amount": "1,137.52",
        }
    ],
    "subtotal": "1,137.52",
    "tax": "93.85",
    "total": "1,231.37",
}


class FakeLLM:
    model = "fake"

    def __init__(self, payload):
        self.payload = payload

    def chat(self, system, user, json_schema=None):
        content = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        return LLMResponse(content, "fake", 1, 100, 50)


@pytest.fixture(scope="module")
def dataset():
    return SyntheticP2PGenerator(seed=11).generate(n_invoices=30)


def supplier_like(dataset, **overrides):
    s = dataset.suppliers[0]
    return s.model_copy(update=overrides)


# --------------------------------------------------------------------------- PDF rendering


def test_every_layout_renders_a_readable_pdf(dataset):
    pos = {p.purchase_order: p for p in dataset.purchase_orders}
    materials = {m.material: m for m in dataset.materials}
    by_layout = {}
    for inv in dataset.invoices:
        supplier = next(s for s in dataset.suppliers if s.supplier == inv.invoicing_party)
        by_layout.setdefault(int(supplier.supplier) % len(LAYOUTS), (inv, supplier))
    for inv, supplier in by_layout.values():
        pdf = render_invoice_pdf(inv, supplier, pos, materials)
        text = pdfium.PdfDocument(pdf)[0].get_textpage().get_text_range()
        assert inv.supplier_invoice_id_by_invcg_party in text
        assert f"{inv.invoice_gross_amount:,.2f}" in text
        assert supplier.supplier_name in text
        assert inv.supplier_invoice not in text  # SAP's internal number is not on the paper


def test_scanned_copy_has_no_text_layer(dataset):
    inv = dataset.invoices[0]
    supplier = next(s for s in dataset.suppliers if s.supplier == inv.invoicing_party)
    pdf = render_invoice_pdf(
        inv,
        supplier,
        {p.purchase_order: p for p in dataset.purchase_orders},
        {m.material: m for m in dataset.materials},
    )
    scanned = scan(pdf, seed=1)
    assert pdfium.PdfDocument(scanned)[0].get_textpage().get_text_range().strip() == ""


# --------------------------------------------------------------------------- table rewriting


def test_tables_become_labeled_rows():
    md = "Header\n\n| Pos. | Qty | Rate |\n|---|---|---|\n| 10 | 703 | 1.61 |\n| 20 | 5 | 2.00 |\n\nEnd"
    out = tables_to_records(md)
    assert "Row 1: Pos.: 10 | Qty: 703 | Rate: 1.61" in out
    assert "Row 2: Pos.: 20 | Qty: 5 | Rate: 2.00" in out
    assert out.startswith("Header") and out.endswith("End")


def test_misaligned_ocr_row_is_left_unlabeled():
    md = "| Product | Qty | Order Line Amount |\n|---|---|---|\n| Carton | 735 | 10 | 955.79 |"
    out = tables_to_records(md)
    assert "Qty: 735" not in out
    assert "Row 1 (unlabeled, in column order): Carton | 735 | 10 | 955.79" in out


# --------------------------------------------------------------------------- grounding


def test_faithful_extraction_passes_validation():
    report = validate(ExtractedInvoice.model_validate(GOOD), DOC)
    assert report.flags == {} and report.line_flags == {}
    assert not report.needs_review


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"total": "1231.36"}, "total"),  # misread by one cent
        ({"invoice_number": "INV6248"}, "invoice_number"),  # transposed digits
        ({"invoice_date": "2026-01-25"}, "invoice_date"),
        ({"bank_account": "ACCT-1480494665"}, "bank_account"),
        ({"po_number": "4500000045"}, "po_number"),
    ],
)
def test_values_not_in_the_document_are_flagged(change, field):
    report = validate(ExtractedInvoice.model_validate({**GOOD, **change}), DOC)
    assert field in report.flags


def test_line_arithmetic_and_grounding():
    bad_qty = {**GOOD, "lines": [{**GOOD["lines"][0], "quantity": "730"}]}
    assert validate(ExtractedInvoice.model_validate(bad_qty), DOC).line_flags
    swapped = {**GOOD, "lines": [{**GOOD["lines"][0], "po_item": "Polypropylene pellets"}]}
    assert (
        "not a line number" in validate(ExtractedInvoice.model_validate(swapped), DOC).line_flags[0]
    )
    model_number = {**GOOD, "lines": [{**GOOD["lines"][0], "po_item": "M18"}]}
    assert validate(ExtractedInvoice.model_validate(model_number), DOC).line_flags


def test_totals_that_do_not_add_up_go_to_review():
    # A swap (the subtotal read as the tax) is grounded, every number is on the page,
    # but the arithmetic exposes it.
    swapped = {**GOOD, "tax": "1,137.52", "subtotal": "93.85"}
    report = validate(ExtractedInvoice.model_validate(swapped), DOC)
    assert "totals" in report.flags and report.needs_review
    # A supplier whose own total is wrong also goes to a person: stopped either way.
    doc = DOC.replace("1,231.37", "1,331.37")
    report = validate(ExtractedInvoice.model_validate({**GOOD, "total": "1,331.37"}), doc)
    assert report.needs_review


@pytest.mark.parametrize("garbled", ["5,979.5ął", "1,137.5ź", "12O.00", "1.2.3", "abc"])
def test_ocr_noise_in_amounts_is_rejected_not_stripped(garbled):
    from app.extraction.validation import to_decimal

    assert to_decimal(garbled) is None


@pytest.mark.parametrize(
    ("printed", "value"),
    [("USD 1,137.52", "1137.52"), ("$59.00", "59.00"), ("703", "703"), ("1.6181", "1.6181")],
)
def test_clean_amounts_parse(printed, value):
    from app.extraction.validation import to_decimal

    assert to_decimal(printed) == Decimal(value)


def test_two_column_totals_table_becomes_label_value_pairs():
    md = "| Subtotal | $5,523.80 |\n|---|---|\n| Sales tax | $455.71 |\n| Total due | $5,979.52 |"
    assert tables_to_records(md).splitlines() == [
        "Subtotal: $5,523.80",
        "Sales tax: $455.71",
        "Total due: $5,979.52",
    ]


def test_totals_rows_folded_into_item_table_are_not_line_items():
    md = (
        "| Item | Line Ref | Quantity | Unit | Price | Total |\n|---|---|---|---|---|---|\n"
        "| Proximity sensor M18 | 10 | 16 | EA | $44.70 | $715.20 |\n"
        "|  |  |  | Subtotal |  | $715.20 |\n|  |  |  | Sales tax |  | $59.00 |\n"
        "|  |  |  | Total due |  | $774.20 |"
    )
    out = tables_to_records(md).splitlines()
    assert out[0].startswith("Row 1: Item: Proximity sensor M18 | Line Ref: 10")
    assert out[1:] == ["Subtotal: $715.20", "Sales tax: $59.00", "Total due: $774.20"]


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("CA Tax ID: 30-2844290", "30-2844290"),
        ("Remit payment to account: ACCT-9321359594 Currency: USD.", "ACCT-9321359594"),
        ("64-1162230", "64-1162230"),
        (None, None),
    ],
)
def test_identifiers_are_stripped_of_surrounding_text(raw, clean):
    from app.extraction.extractor import clean_identifier

    assert clean_identifier(raw) == clean


# --------------------------------------------------------------------------- dates


@pytest.mark.parametrize(
    ("model_date", "text", "po_date", "expected", "ambiguous"),
    [
        (date(2026, 9, 2), "Dated: 09/02/2026", date(2026, 1, 20), date(2026, 2, 9), True),
        (date(2026, 2, 9), "Dated: 09/02/2026", date(2026, 1, 20), date(2026, 2, 9), True),
        (date(2026, 1, 25), "Date: 01/25/2026", date(2026, 1, 3), date(2026, 1, 25), False),
        (date(2026, 2, 9), "Issued: 09 Feb 2026", date(2026, 1, 3), date(2026, 2, 9), False),
    ],
)
def test_ambiguous_slash_dates_resolve_against_po_date(
    model_date, text, po_date, expected, ambiguous
):
    assert resolve_ambiguous_date(model_date, text, po_date) == (expected, ambiguous)


# --------------------------------------------------------------------------- supplier + extractor


def test_supplier_determined_by_tax_id_then_name(dataset):
    target = dataset.suppliers[3]
    by_tax = ExtractedInvoice.model_validate(
        {**GOOD, "supplier_name": "Totally Different LLC", "supplier_tax_id": target.tax_number}
    )
    assert determine_supplier(by_tax, dataset.suppliers) == target
    by_name = ExtractedInvoice.model_validate(
        {**GOOD, "supplier_name": target.supplier_name.upper(), "supplier_tax_id": None}
    )
    assert determine_supplier(by_name, dataset.suppliers) == target
    nobody = ExtractedInvoice.model_validate(
        {**GOOD, "supplier_name": "Unknown Vendor", "supplier_tax_id": None}
    )
    assert determine_supplier(nobody, dataset.suppliers) is None


def test_extractor_builds_sap_invoice(dataset):
    supplier = supplier_like(
        dataset, supplier_name="Pinecrest Plastics Co.", tax_number="64-1162230"
    )
    result = InvoiceExtractor(FakeLLM(GOOD), [supplier]).extract(DOC, "5105600054")
    inv = result.invoice
    assert not result.needs_review
    assert inv.invoicing_party == supplier.supplier
    assert inv.supplier_invoice_id_by_invcg_party == "INV6284"
    assert inv.invoice_gross_amount == Decimal("1231.37")
    item = inv.items[0]
    assert (item.purchase_order, item.purchase_order_item) == ("4500000054", "00010")
    assert item.supplier_invoice_item_amount == Decimal("1137.52")
    assert result.prompt_version.startswith("invoice-extract-")


def test_unparseable_model_output_goes_to_review(dataset):
    result = InvoiceExtractor(FakeLLM("not json"), dataset.suppliers).extract(DOC, "1")
    assert result.invoice is None and result.needs_review and result.errors


def test_unknown_supplier_goes_to_review(dataset):
    payload = {**GOOD, "supplier_tax_id": None}
    result = InvoiceExtractor(FakeLLM(payload), dataset.suppliers).extract(
        DOC.replace("Tax ID: 64-1162230", ""), "1"
    )
    assert result.needs_review and "supplier" in result.report.flags


def test_po_line_must_exist_on_the_po_and_unit_must_be_present():
    """Both silent errors of the 120-invoice evaluation: a part number from the item
    description read as the PO line, and a unit lost by OCR."""
    from app.extraction.extractor import InvoiceExtractor
    from app.synthetic.generator import SyntheticP2PGenerator

    ds = SyntheticP2PGenerator(seed=3).generate(n_invoices=5)
    inv = ds.invoices[0]
    po = next(p for p in ds.purchase_orders if p.purchase_order == inv.items[0].purchase_order)
    supplier = next(s for s in ds.suppliers if s.supplier == inv.invoicing_party)
    item = po.items[0]
    amount = (item.net_price_amount * item.order_quantity).quantize(Decimal("0.01"))
    text = (
        f"Invoice INV-1 Date 2026-03-01 PO {po.purchase_order} Tax ID {supplier.tax_number}\n"
        f"Row 1: Item: Bearing 30206 | Line Ref: 10 | Quantity: {item.order_quantity} | "
        f"Price: {item.net_price_amount} | Total: {amount}\n"
        f"Subtotal: {amount} Tax: 0.00 Total: {amount}"
    )

    def run(po_item, unit):
        reply = {
            "invoice_number": "INV-1",
            "invoice_date": "2026-03-01",
            "po_number": po.purchase_order,
            "supplier_name": supplier.supplier_name,
            "supplier_tax_id": supplier.tax_number,
            "bank_account": None,
            "currency": "USD",
            "subtotal": str(amount),
            "tax": "0.00",
            "total": str(amount),
            "lines": [
                {
                    "po_item": po_item,
                    "description": "Bearing",
                    "quantity": str(item.order_quantity),
                    "unit": unit,
                    "unit_price": str(item.net_price_amount),
                    "amount": str(amount),
                }
            ],
        }
        return InvoiceExtractor(FakeLLM(reply), ds.suppliers, ds.purchase_orders).extract(text, "X")

    assert run("30206", "EA").report.line_flags[0].startswith(f"PO {po.purchase_order} has no line")
    assert (
        run(str(int(item.purchase_order_item)), "").report.line_flags[0]
        == "unit of measure missing"
    )
    assert 0 not in run(str(int(item.purchase_order_item)), "EA").report.line_flags


@pytest.mark.parametrize(
    ("change", "field", "reason"),
    [
        ({"bank_account": None}, "bank_account", "printed on the invoice but not read"),
        ({"supplier_tax_id": None}, "supplier_tax_id", "printed on the invoice but not read"),
        ({"bank_account": "ACCT-14804946640"}, "bank_account", "not found in document"),
        ({"supplier_tax_id": "64-1162299"}, "supplier_tax_id", "not found in document"),
    ],
)
def test_identifiers_the_fraud_checks_depend_on_must_be_read_faithfully(change, field, reason):
    """A missing or invented account would switch the bank-change check off silently."""
    report = validate(ExtractedInvoice.model_validate({**GOOD, **change}), DOC)
    assert report.flags[field] == reason and report.needs_review


def test_no_identifier_printed_means_none_is_correct():
    doc = DOC.replace("Tax ID: 64-1162230\n", "").replace(
        "Remit payment to account: ACCT-1480494664\n", ""
    )
    report = validate(
        ExtractedInvoice.model_validate({**GOOD, "supplier_tax_id": None, "bank_account": None}),
        doc,
    )
    assert "bank_account" not in report.flags and "supplier_tax_id" not in report.flags


def test_po_number_must_exist_in_sap(dataset):
    """Held-out silent error: OCR turned PO 4500000005 into '450000000śł', which is on the
    page (so grounding passed) but is not a purchase order."""
    from app.extraction.extractor import InvoiceExtractor

    pos = dataset.purchase_orders
    doc = DOC.replace("4500000054", "4599999999")
    unknown = InvoiceExtractor(FakeLLM({**GOOD, "po_number": "4599999999"}), dataset.suppliers, pos)
    report = unknown.extract(doc, "X").report
    assert report.flags["po_number"] == "no purchase order 4599999999 in SAP"
    assert report.needs_review
    garbled = InvoiceExtractor(
        FakeLLM({**GOOD, "po_number": "450000000śł"}), dataset.suppliers, pos
    )
    assert (
        "po_number" in garbled.extract(DOC.replace("4500000054", "450000000śł"), "X").report.flags
    )
    known = pos[0].purchase_order
    ok = InvoiceExtractor(FakeLLM({**GOOD, "po_number": known}), dataset.suppliers, pos)
    assert "po_number" not in ok.extract(DOC.replace("4500000054", known), "X").report.flags
