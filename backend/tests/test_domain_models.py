from decimal import Decimal

from app.domain.models import PurchaseOrder, SupplierInvoice

SAP_INVOICE = {
    "SupplierInvoice": "5105600001",
    "FiscalYear": "2026",
    "InvoicingParty": "0001000001",
    "SupplierInvoiceIDByInvcgParty": "INV-1001",
    "DocumentDate": "2026-03-10",
    "DocumentCurrency": "USD",
    "InvoiceGrossAmount": "1082.50",
    "TaxAmount": "82.50",
    "SupplierTaxNumber": "12-3456789",
    "SupplierBankAccount": "ACCT-1234567890",
    "to_SuplrInvcItemPurOrdRef": [
        {
            "SupplierInvoiceItem": "000001",
            "PurchaseOrder": "4500000001",
            "PurchaseOrderItem": "00010",
            "QuantityInPurchaseOrderUnit": "100",
            "PurchaseOrderQuantityUnit": "EA",
            "SupplierInvoiceItemAmount": "1000.00",
        }
    ],
}


def test_invoice_parses_sap_payload_and_round_trips():
    invoice = SupplierInvoice.model_validate(SAP_INVOICE)
    assert invoice.invoicing_party == "0001000001"
    assert invoice.items[0].unit_price == Decimal("10")
    assert invoice.net_amount == Decimal("1000.00")
    assert invoice.to_sap() == SAP_INVOICE


def test_amounts_are_decimal_not_float():
    invoice = SupplierInvoice.model_validate(SAP_INVOICE)
    assert isinstance(invoice.invoice_gross_amount, Decimal)
    assert isinstance(invoice.items[0].quantity_in_purchase_order_unit, Decimal)


def test_po_unit_price_respects_net_price_quantity():
    po = PurchaseOrder.model_validate(
        {
            "PurchaseOrder": "4500000001",
            "Supplier": "0001000001",
            "CompanyCode": "1000",
            "PurchaseOrderDate": "2026-03-01",
            "DocumentCurrency": "USD",
            "to_PurchaseOrderItem": [
                {
                    "PurchaseOrderItem": "00010",
                    "Material": "100000001",
                    "Plant": "1010",
                    "OrderQuantity": "500",
                    "PurchaseOrderQuantityUnit": "EA",
                    "NetPriceAmount": "25.00",
                    "NetPriceQuantity": "100",  # $25 per 100 units
                }
            ],
        }
    )
    assert po.items[0].unit_price == Decimal("0.25")
    assert po.item("00010") is po.items[0]
    assert po.item("00020") is None
