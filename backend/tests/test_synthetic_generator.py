"""The generator's planted defects are checked directly against the documents, without
the matching engine, so engine evaluations later rest on verified ground truth."""

from collections import Counter
from decimal import Decimal

import pytest

from app.domain.exceptions import ExceptionCode as E
from app.synthetic import SyntheticP2PGenerator
from app.synthetic.generator import TAX_RATE, money


@pytest.fixture(scope="module", params=[7, 13, 2026, 31337])
def dataset(request):
    return SyntheticP2PGenerator(seed=request.param).generate(n_invoices=800)


@pytest.fixture(scope="module")
def index(dataset):
    pos = {p.purchase_order: p for p in dataset.purchase_orders}
    received: dict[tuple[str, str], Decimal] = {}
    for gr in dataset.goods_receipts:
        for item in gr.items:
            key = (item.purchase_order, item.purchase_order_item)
            received[key] = received.get(key, Decimal(0)) + item.quantity_in_entry_unit
    suppliers = {s.supplier: s for s in dataset.suppliers}
    contracts = {c.supplier: c for c in dataset.contracts}
    return pos, received, suppliers, contracts


def invoices_with(dataset, code):
    return [i for i in dataset.invoices if dataset.labels[i.supplier_invoice] == {code}]


def test_same_seed_same_data_and_different_seed_differs():
    a = SyntheticP2PGenerator(seed=1).generate(n_invoices=120)
    b = SyntheticP2PGenerator(seed=1).generate(n_invoices=120)
    c = SyntheticP2PGenerator(seed=2).generate(n_invoices=120)
    assert [i.to_sap() for i in a.invoices] == [i.to_sap() for i in b.invoices]
    assert a.labels == b.labels
    assert [i.to_sap() for i in a.invoices] != [i.to_sap() for i in c.invoices]


def test_every_invoice_is_labeled_and_every_defect_type_appears(dataset):
    assert set(dataset.labels) == {i.supplier_invoice for i in dataset.invoices}
    counts = Counter(code for codes in dataset.labels.values() for code in codes)
    assert set(counts) == set(E)
    assert all(len(codes) <= 1 for codes in dataset.labels.values())
    clean_share = sum(1 for c in dataset.labels.values() if not c) / len(dataset.labels)
    assert 0.55 < clean_share < 0.75


def test_ids_are_unique(dataset):
    for docs, attr in [
        (dataset.invoices, "supplier_invoice"),
        (dataset.purchase_orders, "purchase_order"),
        (dataset.goods_receipts, "material_document"),
    ]:
        ids = [getattr(d, attr) for d in docs]
        assert len(ids) == len(set(ids))


def test_clean_invoices_are_within_tolerance(dataset, index):
    pos, received, suppliers, contracts = index
    clean = [i for i in dataset.invoices if not dataset.labels[i.supplier_invoice]]
    assert clean
    for inv in clean:
        supplier = suppliers[inv.invoicing_party]
        assert inv.supplier_bank_account == supplier.bank_account
        assert inv.supplier_tax_number == supplier.tax_number
        assert inv.invoice_gross_amount == inv.net_amount + inv.tax_amount
        assert inv.tax_amount == money(inv.net_amount * TAX_RATE)
        for line in inv.items:
            po = pos[line.purchase_order]
            assert inv.document_date >= po.purchase_order_date
            po_item = po.item(line.purchase_order_item)
            assert po_item is not None
            assert line.purchase_order_quantity_unit == po_item.purchase_order_quantity_unit
            assert (
                line.quantity_in_purchase_order_unit
                == received[(po.purchase_order, po_item.purchase_order_item)]
            )
            expected = money(po_item.order_quantity * po_item.unit_price)
            diff = abs(line.supplier_invoice_item_amount - expected)
            assert diff <= Decimal("5.00") and diff <= expected * Decimal("0.004") + Decimal("0.01")
            contract_item = contracts[po.supplier].price_for(po_item.material)
            assert po_item.net_price_amount == contract_item.contract_net_price_amount


def test_price_variance_is_well_outside_tolerance(dataset, index):
    pos, *_ = index
    for inv in invoices_with(dataset, E.PRICE_VARIANCE):
        worst = max(
            abs(
                line.unit_price / pos[line.purchase_order].item(line.purchase_order_item).unit_price
                - 1
            )
            for line in inv.items
        )
        assert worst > Decimal("0.05")


def test_quantity_variance_bills_more_than_received(dataset, index):
    pos, received, *_ = index
    for inv in invoices_with(dataset, E.QUANTITY_VARIANCE):
        over = [
            line
            for line in inv.items
            if line.quantity_in_purchase_order_unit
            > received[(line.purchase_order, line.purchase_order_item)]
            > 0
        ]
        assert over


def test_no_goods_receipt_has_nothing_received(dataset, index):
    _, received, *_ = index
    for inv in invoices_with(dataset, E.NO_GOODS_RECEIPT):
        for line in inv.items:
            assert (line.purchase_order, line.purchase_order_item) not in received


def test_header_mismatch_exceeds_small_difference(dataset):
    for inv in invoices_with(dataset, E.HEADER_TOTAL_MISMATCH):
        assert inv.invoice_gross_amount - (inv.net_amount + inv.tax_amount) >= Decimal("100")


def test_uom_and_unmatched_line_defects(dataset, index):
    pos, *_ = index
    for inv in invoices_with(dataset, E.UNIT_OF_MEASURE_MISMATCH):
        assert any(
            line.purchase_order_quantity_unit
            != pos[line.purchase_order].item(line.purchase_order_item).purchase_order_quantity_unit
            for line in inv.items
        )
    for inv in invoices_with(dataset, E.UNMATCHED_PO_LINE):
        assert any(
            pos[line.purchase_order].item(line.purchase_order_item) is None for line in inv.items
        )


def test_off_contract_po_is_above_contract_but_invoice_matches_po(dataset, index):
    pos, _, _, contracts = index
    for inv in invoices_with(dataset, E.OFF_CONTRACT_PRICE):
        po = pos[inv.items[0].purchase_order]
        contract = contracts[po.supplier]
        assert any(
            item.net_price_amount
            > contract.price_for(item.material).contract_net_price_amount * Decimal("1.05")
            for item in po.items
        )
        for line in inv.items:
            po_item = po.item(line.purchase_order_item)
            assert line.supplier_invoice_item_amount == money(
                po_item.order_quantity * po_item.unit_price
            )


def test_header_level_defects(dataset, index):
    pos, _, suppliers, _ = index
    for inv in invoices_with(dataset, E.INVOICE_BEFORE_PO):
        assert inv.document_date < pos[inv.items[0].purchase_order].purchase_order_date
    for inv in invoices_with(dataset, E.BANK_DETAILS_CHANGED):
        assert inv.supplier_bank_account != suppliers[inv.invoicing_party].bank_account
    for inv in invoices_with(dataset, E.MISSING_TAX_ID):
        assert inv.supplier_tax_number is None


def test_duplicates_reformat_reference_of_an_earlier_invoice(dataset):
    by_supplier_amount = {}
    for inv in dataset.invoices:
        if not dataset.labels[inv.supplier_invoice]:
            by_supplier_amount[(inv.invoicing_party, inv.invoice_gross_amount)] = inv
    for dup in invoices_with(dataset, E.DUPLICATE_INVOICE):
        original = by_supplier_amount[(dup.invoicing_party, dup.invoice_gross_amount)]
        assert original.supplier_invoice_id_by_invcg_party != dup.supplier_invoice_id_by_invcg_party
        assert original.document_date < dup.document_date
        assert original.supplier_invoice != dup.supplier_invoice
