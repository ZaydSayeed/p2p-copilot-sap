"""Matching engine: one test per rule on hand-built documents, tolerance boundaries,
multi-seed evaluation, and real SAP S/4HANA sandbox invoices."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.exceptions import ExceptionCode as E
from app.domain.exceptions import PaymentBlock
from app.domain.models import (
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
from app.evaluation.matching import evaluate
from app.matching import MatchingContext, MatchingEngine, Severity, core_reference
from app.sap.mappers import (
    goods_receipt_from_sap,
    purchase_order_from_sap,
    supplier_invoice_from_sap,
)
from app.sap.odata import results

D = Decimal

# --------------------------------------------------------------------------- builders

SUPPLIER = Supplier(
    supplier="0001000001",
    supplier_name="Test Supplier Inc.",
    country="US",
    tax_number="12-3456789",
    bank_account="ACCT-1111111111",
    payment_terms="NT30",
)
CONTRACT = PurchaseContract(
    purchase_contract="4600000001",
    supplier=SUPPLIER.supplier,
    document_currency="USD",
    validity_start_date=date(2026, 1, 1),
    validity_end_date=date(2026, 12, 31),
    items=[
        PurchaseContractItem(
            purchase_contract_item="00010",
            material="M1",
            contract_net_price_amount=D("10.00"),
            order_price_unit="EA",
        )
    ],
)


def po(price="10.00", qty="100", contract="4600000001"):
    return PurchaseOrder(
        purchase_order="4500000001",
        supplier=SUPPLIER.supplier,
        company_code="1000",
        purchase_order_date=date(2026, 3, 1),
        document_currency="USD",
        items=[
            PurchaseOrderItem(
                purchase_order_item="00010",
                material="M1",
                plant="1010",
                order_quantity=D(qty),
                purchase_order_quantity_unit="EA",
                net_price_amount=D(price),
                purchase_contract=contract,
            )
        ],
    )


def gr(qty="100"):
    return MaterialDocument(
        material_document="5000000001",
        material_document_year="2026",
        posting_date=date(2026, 3, 10),
        items=[
            MaterialDocumentItem(
                material_document_item="0001",
                purchase_order="4500000001",
                purchase_order_item="00010",
                material="M1",
                quantity_in_entry_unit=D(qty),
                entry_unit="EA",
            )
        ],
    )


def invoice(
    amount="1000.00",
    qty="100",
    number="5105600001",
    ref="INV-1001",
    doc_date=date(2026, 3, 12),
    unit="EA",
    po_item="00010",
    tax="82.50",
    gross=None,
    tax_id="12-3456789",
    bank="ACCT-1111111111",
):
    net = D(amount)
    return SupplierInvoice(
        supplier_invoice=number,
        fiscal_year="2026",
        invoicing_party=SUPPLIER.supplier,
        supplier_invoice_id_by_invcg_party=ref,
        document_date=doc_date,
        document_currency="USD",
        invoice_gross_amount=D(gross) if gross else net + D(tax),
        tax_amount=D(tax),
        supplier_tax_number=tax_id,
        supplier_bank_account=bank,
        items=[
            SupplierInvoiceItem(
                supplier_invoice_item="000001",
                purchase_order="4500000001",
                purchase_order_item=po_item,
                quantity_in_purchase_order_unit=D(qty),
                purchase_order_quantity_unit=unit,
                supplier_invoice_item_amount=net,
            )
        ],
    )


def engine(purchase_order=None, receipts=None, **kwargs):
    ctx = MatchingContext.build(
        [purchase_order or po()],
        [gr()] if receipts is None else receipts,
        [CONTRACT],
        [SUPPLIER],
    )
    return MatchingEngine(ctx, **kwargs)


def codes(result):
    return set(result.codes)


# --------------------------------------------------------------------------- clean path


def test_clean_invoice_posts_without_block():
    result = engine().match(invoice())
    assert result.exceptions == ()
    assert not result.is_blocked
    assert result.payment_block is None


# --------------------------------------------------------------------------- price (PP)


@pytest.mark.parametrize(
    ("amount", "flagged"),
    [
        ("1020.00", False),  # exactly 2% and $20: inside both limits
        ("1020.01", True),  # just over 2%
        ("1015.00", False),  # 1.5%, $15
        ("990.00", False),  # underbilling is never blocked
    ],
)
def test_price_variance_percentage_boundary(amount, flagged):
    result = engine().match(invoice(amount=amount))
    assert (E.PRICE_VARIANCE in codes(result)) is flagged


def test_price_variance_absolute_limit_applies_on_large_lines():
    # 1% over on a $10,000 line is $100, inside 2% but beyond the $50 absolute limit.
    eng = engine(po(qty="1000"), [gr(qty="1000")])
    result = eng.match(invoice(amount="10100.00", qty="1000"))
    exc = next(e for e in result.exceptions if e.code == E.PRICE_VARIANCE)
    assert exc.amount_at_risk == D("100.00")
    assert exc.tolerance_key == "PP"
    assert result.payment_block == PaymentBlock.INVOICE_VERIFICATION


# --------------------------------------------------------------------------- quantity (DQ / DW)


def test_quantity_variance_against_partial_receipt():
    result = engine(receipts=[gr(qty="60")]).match(invoice())
    exc = next(e for e in result.exceptions if e.code == E.QUANTITY_VARIANCE)
    assert exc.tolerance_key == "DQ"
    assert exc.amount_at_risk == D("400.00")  # 40 excess units x $10
    assert codes(result) == {E.QUANTITY_VARIANCE}


def test_no_goods_receipt_uses_dw():
    result = engine(receipts=[]).match(invoice())
    assert codes(result) == {E.NO_GOODS_RECEIPT}
    assert result.exceptions[0].tolerance_key == "DW"


def test_already_invoiced_quantity_is_not_billable_again():
    eng = engine(receipts=[gr(qty="100")])
    first = eng.match(invoice(amount="600.00", qty="60"))
    second = eng.match(invoice(amount="600.00", qty="60", number="5105600002", ref="INV-1002"))
    assert first.exceptions == ()
    exc = next(e for e in second.exceptions if e.code == E.QUANTITY_VARIANCE)
    assert exc.details["already_invoiced"] == "60"
    assert exc.amount_at_risk == D("200.00")


# --------------------------------------------------------------------------- header checks


def test_small_header_difference_is_accepted_large_one_is_not():
    assert engine().match(invoice(gross="1092.50")).exceptions == ()  # $10 off: BD tolerance
    result = engine().match(invoice(gross="1182.50"))
    assert codes(result) == {E.HEADER_TOTAL_MISMATCH}
    assert result.exceptions[0].amount_at_risk == D("100.00")


def test_invoice_before_po():
    assert codes(engine().match(invoice(doc_date=date(2026, 2, 20)))) == {E.INVOICE_BEFORE_PO}


def test_missing_tax_id_and_bank_change():
    assert codes(engine().match(invoice(tax_id=None))) == {E.MISSING_TAX_ID}
    result = engine().match(invoice(bank="ACCT-9999999999"))
    assert codes(result) == {E.BANK_DETAILS_CHANGED}
    assert result.payment_block == PaymentBlock.BLOCKED_FOR_PAYMENT
    assert result.exceptions[0].severity == Severity.CRITICAL
    assert "9999999999" not in json.dumps(result.exceptions[0].details)  # only last 4 digits


def test_bank_check_skipped_when_either_side_unknown():
    assert engine().match(invoice(bank=None)).exceptions == ()


# --------------------------------------------------------------------------- line checks


def test_unmatched_po_line():
    result = engine().match(invoice(po_item="00990"))
    assert codes(result) == {E.UNMATCHED_PO_LINE}


def test_unit_mismatch_skips_price_and_quantity_comparison():
    result = engine(receipts=[]).match(invoice(unit="BOX", amount="5000.00"))
    assert codes(result) == {E.UNIT_OF_MEASURE_MISMATCH}


def test_off_contract_po_price_is_caught_even_when_invoice_matches_po():
    eng = engine(po(price="11.00"))
    result = eng.match(invoice(amount="1100.00"))
    exc = next(e for e in result.exceptions if e.code == E.OFF_CONTRACT_PRICE)
    assert exc.amount_at_risk == D("100.00")
    assert codes(result) == {E.OFF_CONTRACT_PRICE}


# --------------------------------------------------------------------------- duplicates


@pytest.mark.parametrize("variant", ["inv1001", "001001", "INV 1001", "1001-1", "SI/2026/1001"])
def test_reformatted_reference_is_detected_as_duplicate(variant):
    eng = engine(receipts=[gr(qty="200")])
    eng.match(invoice())
    dup = eng.match(invoice(number="5105600002", ref=variant, doc_date=date(2026, 3, 15)))
    assert codes(dup) == {E.DUPLICATE_INVOICE}
    assert dup.exceptions[0].details["original_invoice"] == "5105600001"


def test_same_reference_different_amount_is_not_a_duplicate():
    eng = engine(receipts=[gr(qty="200")])
    eng.match(invoice())
    other = eng.match(invoice(number="5105600002", amount="500.00", qty="50", tax="41.25"))
    assert E.DUPLICATE_INVOICE not in codes(other)


def test_duplicate_does_not_consume_received_quantity():
    eng = engine()
    eng.match(invoice())
    eng.match(invoice(number="5105600002", ref="inv1001"))  # duplicate
    assert eng.ctx.invoiced[("4500000001", "00010")] == D("100")


def test_standard_sap_baseline_only_catches_exact_duplicates():
    eng = engine(receipts=[gr(qty="200")], standard_sap_only=True)
    eng.match(invoice())
    reformatted = eng.match(invoice(number="5105600002", ref="inv1001"))
    exact = eng.match(invoice(number="5105600003"))
    assert E.DUPLICATE_INVOICE not in codes(reformatted)
    assert codes(exact) == {E.DUPLICATE_INVOICE}


@pytest.mark.parametrize(
    ("ref", "core"),
    [
        ("INV-5123", "5123"),
        ("SI/2026/5123", "5123"),
        ("005123", "5123"),
        ("5123-1", "5123"),
        ("POLARIS/2016/1", "1"),
        ("2026", "2026"),
        ("ABC", "ABC"),
    ],
)
def test_core_reference(ref, core):
    assert core_reference(ref) == core


# --------------------------------------------------------------------------- evaluation


@pytest.mark.parametrize("seed", [3, 42, 2026])
def test_engine_recovers_every_planted_exception(seed):
    report = evaluate(seed=seed, n_invoices=1200)
    assert report.micro.precision == 1.0
    assert report.micro.recall == 1.0
    assert report.false_blocks == 0


def test_baseline_misses_what_only_the_copilot_checks():
    baseline = evaluate(seed=42, n_invoices=1200, standard_sap_only=True)
    by_code = {s.code: s for s in baseline.scores}
    for code in (
        E.OFF_CONTRACT_PRICE,
        E.BANK_DETAILS_CHANGED,
        E.MISSING_TAX_ID,
        E.INVOICE_BEFORE_PO,
    ):
        assert by_code[code].recall == 0.0
    assert by_code[E.PRICE_VARIANCE].recall == 1.0
    assert baseline.block_rate < 0.8


# --------------------------------------------------------------------------- real SAP data

SAP_FIXTURES = Path(__file__).parent / "fixtures" / "sap"


def sap(name):
    return results(json.loads((SAP_FIXTURES / f"{name}.json").read_text()))


def test_real_sap_invoices_duplicate_and_price_variance():
    orders = [purchase_order_from_sap(e) for e in sap("purchase_orders")]
    receipts = [r for e in sap("material_documents") if (r := goods_receipt_from_sap(e))]
    invoices = [supplier_invoice_from_sap(e) for e in sap("supplier_invoices")]
    ctx = MatchingContext.build(orders, receipts)
    by_id = {r.supplier_invoice: r for r in MatchingEngine(ctx).match_all(invoices)}

    assert codes(by_id["5100000002"]) == {E.DUPLICATE_INVOICE}
    assert by_id["5100000002"].exceptions[0].details["original_invoice"] == "5100000001"

    variance = [e for e in by_id["5100000003"].exceptions if e.code == E.PRICE_VARIANCE]
    line_30 = next(e for e in variance if e.details["po_unit_price"] == "22.00")
    assert line_30.amount_at_risk == D("20.00")
