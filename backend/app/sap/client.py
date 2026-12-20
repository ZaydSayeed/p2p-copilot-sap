"""Client for SAP S/4HANA Cloud OData APIs.

Points at the SAP Business Accelerator Hub sandbox by default (API key in the
``APIKey`` header). Pointed at a real S/4HANA system, only the base URL and the
authentication change; the API paths and payloads are the same.

The sandbox is read-only, so this client only reads.
"""

from __future__ import annotations

from collections.abc import Iterator

import httpx

from app.config import get_settings
from app.domain.models import MaterialDocument, PurchaseOrder, Supplier, SupplierInvoice
from app.sap import mappers
from app.sap.odata import results

ODATA_ROOT = "/sap/opu/odata/sap"
PURCHASE_ORDER = "API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder"
SUPPLIER_INVOICE = "API_SUPPLIERINVOICE_PROCESS_SRV/A_SupplierInvoice"
MATERIAL_DOCUMENT = "API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader"
SUPPLIER = "API_BUSINESS_PARTNER/A_Supplier"


class SapApiError(RuntimeError):
    pass


class SapClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        page_size: int = 100,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        key = api_key if api_key is not None else settings.sap_api_key
        if not key:
            raise SapApiError("SAP_API_KEY is not set (see .env.example)")
        self.page_size = page_size
        self._http = httpx.Client(
            base_url=(base_url or settings.sap_sandbox_base_url).rstrip("/") + ODATA_ROOT,
            headers={"APIKey": key, "Accept": "application/json"},
            timeout=30,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> SapClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------ transport

    def _pages(
        self, path: str, *, expand: str | None = None, filter: str | None = None, limit: int = 100
    ) -> Iterator[dict]:
        """Yield raw entities, paging with $top/$skip until ``limit`` rows are read."""
        skip = 0
        while skip < limit:
            params = {"$format": "json", "$top": str(min(self.page_size, limit - skip))}
            if skip:
                params["$skip"] = str(skip)
            if expand:
                params["$expand"] = expand
            if filter:
                params["$filter"] = filter
            response = self._http.get(path, params=params)
            if response.status_code != 200:
                raise SapApiError(f"{path}: HTTP {response.status_code} {response.text[:200]}")
            rows = results(response.json())
            yield from rows
            if len(rows) < int(params["$top"]):
                return
            skip += len(rows)

    # ------------------------------------------------------------------ business objects

    def suppliers(self, limit: int = 100, filter: str | None = None) -> list[Supplier]:
        return [
            mappers.supplier_from_sap(e) for e in self._pages(SUPPLIER, filter=filter, limit=limit)
        ]

    def purchase_orders(self, limit: int = 100, filter: str | None = None) -> list[PurchaseOrder]:
        rows = self._pages(
            PURCHASE_ORDER, expand="to_PurchaseOrderItem", filter=filter, limit=limit
        )
        return [mappers.purchase_order_from_sap(e) for e in rows]

    def goods_receipts(self, limit: int = 100, filter: str | None = None) -> list[MaterialDocument]:
        rows = self._pages(
            MATERIAL_DOCUMENT, expand="to_MaterialDocumentItem", filter=filter, limit=limit
        )
        receipts = (mappers.goods_receipt_from_sap(e) for e in rows)
        return [r for r in receipts if r is not None]

    def supplier_invoices(
        self, limit: int = 100, filter: str | None = None
    ) -> list[SupplierInvoice]:
        rows = self._pages(
            SUPPLIER_INVOICE,
            expand="to_SuplrInvcItemPurOrdRef,to_SupplierInvoiceTax",
            filter=filter,
            limit=limit,
        )
        return [mappers.supplier_invoice_from_sap(e) for e in rows]
