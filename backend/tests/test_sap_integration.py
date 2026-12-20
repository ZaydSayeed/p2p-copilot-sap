"""SAP S/4HANA integration tests.

Offline tests replay real responses recorded from the SAP Business Accelerator Hub
sandbox (tests/fixtures/sap/, public SAP demo data), so they need no API key. One live
test hits the sandbox and runs only when SAP_API_KEY is configured.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from app.config import get_settings
from app.sap import SapApiError, SapClient
from app.sap.mappers import (
    goods_receipt_from_sap,
    purchase_order_from_sap,
    supplier_from_sap,
    supplier_invoice_from_sap,
)
from app.sap.odata import nav, pad, parse_date, results

FIXTURES = Path(__file__).parent / "fixtures" / "sap"


def fixture(name: str) -> list[dict]:
    return results(json.loads((FIXTURES / f"{name}.json").read_text()))


# --------------------------------------------------------------------------- OData helpers


def test_parse_odata_v2_date():
    assert parse_date("/Date(1470268800000)/") == date(2016, 8, 4)
    assert parse_date("/Date(1470268800000+0000)/") == date(2016, 8, 4)
    assert parse_date("2026-03-01") == date(2026, 3, 1)
    assert parse_date("") is None


def test_item_numbers_are_zero_padded():
    assert pad("30", 5) == "00030"
    assert pad("1", 4) == "0001"


# --------------------------------------------------------------- mappers on real SAP data


def test_purchase_order_maps_real_sandbox_po():
    po = purchase_order_from_sap(fixture("purchase_orders")[0])
    assert po.purchase_order == "4500000012"
    assert [i.purchase_order_item for i in po.items] == ["00030", "00040", "00060"]
    item_30 = po.item("00030")
    assert item_30.unit_price == Decimal("22.00")
    assert item_30.purchase_contract is None  # SAP sends "" for no contract
    assert po.item("00060").purchase_contract == "4600000006"


def test_only_uncancelled_101_movements_count_as_goods_receipts():
    docs = {d["MaterialDocument"]: d for d in fixture("material_documents")}
    assert goods_receipt_from_sap(docs["4900000121"]) is None  # movement type 561, not a GR
    assert goods_receipt_from_sap(docs["5000000050"]) is None  # GR, but cancelled
    gr = goods_receipt_from_sap(docs["5000000054"])
    assert gr is not None
    assert {i.purchase_order for i in gr.items} == {"4500000012"}
    assert all(i.goods_movement_type == "101" for i in gr.items)
    assert all(len(i.purchase_order_item) == 5 for i in gr.items)


def test_supplier_invoice_maps_items_and_tax():
    invoices = {
        i.supplier_invoice: i for i in map(supplier_invoice_from_sap, fixture("supplier_invoices"))
    }
    inv = invoices["5100000001"]
    assert inv.invoicing_party == "USSU-VSF01"
    assert inv.document_date == date(2016, 7, 2)
    assert inv.tax_amount == Decimal("121.63")
    assert inv.net_amount + inv.tax_amount == inv.invoice_gross_amount
    assert [i.purchase_order_item for i in inv.items] == ["00030", "00040", "00050", "00060"]


def test_sandbox_contains_a_real_duplicate_and_a_real_price_variance():
    """The SAP demo system itself has exceptions worth catching: invoices 5100000001 and
    5100000002 are identical, and 5100000003 bills PO line 30 at $460 against a PO
    value of 20 x $22 = $440."""
    invoices = {
        i.supplier_invoice: i for i in map(supplier_invoice_from_sap, fixture("supplier_invoices"))
    }
    a, b, c = invoices["5100000001"], invoices["5100000002"], invoices["5100000003"]
    assert a.supplier_invoice_id_by_invcg_party == b.supplier_invoice_id_by_invcg_party
    assert a.invoice_gross_amount == b.invoice_gross_amount
    line_30 = next(i for i in c.items if i.purchase_order_item == "00030")
    po = purchase_order_from_sap(fixture("purchase_orders")[0])
    po_value = po.item("00030").order_quantity * po.item("00030").unit_price
    assert line_30.supplier_invoice_item_amount - po_value == Decimal("20.00")


def test_supplier_maps_with_optional_fields():
    supplier = supplier_from_sap(fixture("suppliers")[0])
    assert supplier.supplier == "1018"
    assert supplier.tax_number is None  # "" in SAP
    assert supplier.bank_account is None


def test_tax_falls_back_to_gross_minus_net_without_tax_lines():
    raw = dict(fixture("supplier_invoices")[0])
    raw.pop("to_SupplierInvoiceTax")
    inv = supplier_invoice_from_sap(raw)
    assert inv.tax_amount == inv.invoice_gross_amount - inv.net_amount
    assert nav(raw, "to_SupplierInvoiceTax") == []


# --------------------------------------------------------------------------- client


def _mock_transport(seen: list[httpx.Request]) -> httpx.MockTransport:
    routes = {
        "A_PurchaseOrder": "purchase_orders",
        "A_SupplierInvoice": "supplier_invoices",
        "A_MaterialDocumentHeader": "material_documents",
        "A_Supplier": "suppliers",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        name = routes[request.url.path.rsplit("/", 1)[-1]]
        return httpx.Response(200, json=json.loads((FIXTURES / f"{name}.json").read_text()))

    return httpx.MockTransport(handler)


def test_client_sends_api_key_and_expands_items():
    seen: list[httpx.Request] = []
    with SapClient(api_key="test-key", transport=_mock_transport(seen)) as client:
        invoices = client.supplier_invoices(limit=10)
        receipts = client.goods_receipts(limit=10)
    assert len(invoices) == 3
    assert [r.material_document for r in receipts] == ["5000000054"]
    assert seen[0].headers["APIKey"] == "test-key"
    assert "to_SuplrInvcItemPurOrdRef" in seen[0].url.params["$expand"]
    assert seen[0].url.path.endswith(
        "/sap/opu/odata/sap/API_SUPPLIERINVOICE_PROCESS_SRV/A_SupplierInvoice"
    )


def test_client_pages_with_top_and_skip():
    rows = [{"Supplier": str(n), "SupplierName": f"S{n}"} for n in range(5)]
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        top, skip = int(request.url.params["$top"]), int(request.url.params.get("$skip", 0))
        return httpx.Response(200, json={"d": {"results": rows[skip : skip + top]}})

    with SapClient(api_key="k", page_size=2, transport=httpx.MockTransport(handler)) as client:
        suppliers = client.suppliers(limit=10)
    assert [s.supplier for s in suppliers] == ["0", "1", "2", "3", "4"]
    assert [r.url.params.get("$skip") for r in seen] == [None, "2", "4"]


def test_client_raises_on_http_error():
    transport = httpx.MockTransport(lambda r: httpx.Response(401, text="Invalid API key"))
    with (
        SapClient(api_key="bad", transport=transport) as client,
        pytest.raises(SapApiError, match="401"),
    ):
        client.suppliers(limit=1)


def test_client_requires_an_api_key(monkeypatch):
    monkeypatch.setenv("SAP_API_KEY", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(SapApiError, match="SAP_API_KEY"):
            SapClient()
    finally:
        get_settings.cache_clear()


# --------------------------------------------------------------------------- live sandbox


@pytest.mark.skipif(not get_settings().sap_api_key, reason="SAP_API_KEY not configured")
def test_live_sandbox_returns_real_s4hana_documents():
    with SapClient() as client:
        invoices = client.supplier_invoices(limit=3)
        orders = client.purchase_orders(limit=2, filter="PurchaseOrder eq '4500000012'")
    assert invoices and all(i.supplier_invoice.startswith("51") for i in invoices)
    assert orders and orders[0].items
