"""SAP S/4HANA-shaped procure-to-pay documents.

Python attributes are snake_case. Each field carries an alias with the S/4HANA OData API
field name (e.g. ``purchase_order`` <-> ``PurchaseOrder``), so the same models parse
payloads from the SAP APIs and serialize back to SAP's shape with ``by_alias=True``.

Reference APIs (SAP Business Accelerator Hub):
  - Purchase Order        API_PURCHASEORDER_PROCESS_SRV   (A_PurchaseOrder, A_PurchaseOrderItem)
  - Purchase Contract     API_PURCHASECONTRACT_PROCESS_SRV
  - Material Document     API_MATERIAL_DOCUMENT_SRV       (goods receipt, movement type 101)
  - Supplier Invoice      API_SUPPLIERINVOICE_PROCESS_SRV (A_SupplierInvoice,
                                                           A_SuplrInvcItemPurOrdRef)
  - Business Partner      API_BUSINESS_PARTNER            (A_Supplier)

All money and quantities are ``Decimal``. Floats are never used for amounts.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

GOODS_RECEIPT_MOVEMENT_TYPE = "101"


class SAPModel(BaseModel):
    """Base model: accepts either SAP aliases or Python names, and is immutable."""

    model_config = ConfigDict(populate_by_name=True, frozen=True)

    def to_sap(self) -> dict:
        """Serialize using SAP API field names."""
        return self.model_dump(by_alias=True, mode="json")


# --------------------------------------------------------------------------- master data


class Supplier(SAPModel):
    supplier: str = Field(alias="Supplier")
    supplier_name: str = Field(alias="SupplierName")
    country: str = Field(alias="Country")
    tax_number: str | None = Field(default=None, alias="TaxNumber1")
    # Not exposed by A_Supplier (bank data lives in A_BusinessPartnerBank), so optional.
    bank_account: str | None = Field(default=None, alias="BankAccount")
    payment_terms: str | None = Field(default=None, alias="PaymentTerms")


class Material(SAPModel):
    material: str = Field(alias="Material")
    material_description: str = Field(alias="MaterialDescription")
    base_unit: str = Field(alias="BaseUnit")


class PurchaseContractItem(SAPModel):
    purchase_contract_item: str = Field(alias="PurchaseContractItem")
    material: str = Field(alias="Material")
    contract_net_price_amount: Decimal = Field(alias="ContractNetPriceAmount")
    order_price_unit: str = Field(alias="OrderPriceUnit")


class PurchaseContract(SAPModel):
    """Outline agreement holding negotiated prices per material."""

    purchase_contract: str = Field(alias="PurchaseContract")
    supplier: str = Field(alias="Supplier")
    document_currency: str = Field(alias="DocumentCurrency")
    validity_start_date: date = Field(alias="ValidityStartDate")
    validity_end_date: date = Field(alias="ValidityEndDate")
    items: list[PurchaseContractItem] = Field(alias="to_PurchaseContractItem")

    def price_for(self, material: str) -> PurchaseContractItem | None:
        return next((i for i in self.items if i.material == material), None)


# --------------------------------------------------------------------------- purchase order


class PurchaseOrderItem(SAPModel):
    purchase_order_item: str = Field(alias="PurchaseOrderItem")
    material: str = Field(alias="Material")
    plant: str = Field(alias="Plant")
    order_quantity: Decimal = Field(alias="OrderQuantity")
    purchase_order_quantity_unit: str = Field(alias="PurchaseOrderQuantityUnit")
    net_price_amount: Decimal = Field(alias="NetPriceAmount")
    net_price_quantity: Decimal = Field(default=Decimal("1"), alias="NetPriceQuantity")
    purchase_contract: str | None = Field(default=None, alias="PurchaseContract")

    @property
    def unit_price(self) -> Decimal:
        """Net price per one order unit (SAP prices are per NetPriceQuantity units)."""
        return self.net_price_amount / self.net_price_quantity


class PurchaseOrder(SAPModel):
    purchase_order: str = Field(alias="PurchaseOrder")
    supplier: str = Field(alias="Supplier")
    company_code: str = Field(alias="CompanyCode")
    purchase_order_date: date = Field(alias="PurchaseOrderDate")
    document_currency: str = Field(alias="DocumentCurrency")
    items: list[PurchaseOrderItem] = Field(alias="to_PurchaseOrderItem")

    def item(self, item_number: str) -> PurchaseOrderItem | None:
        return next((i for i in self.items if i.purchase_order_item == item_number), None)


# --------------------------------------------------------------------------- goods receipt


class MaterialDocumentItem(SAPModel):
    material_document_item: str = Field(alias="MaterialDocumentItem")
    purchase_order: str = Field(alias="PurchaseOrder")
    purchase_order_item: str = Field(alias="PurchaseOrderItem")
    material: str = Field(alias="Material")
    quantity_in_entry_unit: Decimal = Field(alias="QuantityInEntryUnit")
    entry_unit: str = Field(alias="EntryUnit")
    goods_movement_type: str = Field(default=GOODS_RECEIPT_MOVEMENT_TYPE, alias="GoodsMovementType")


class MaterialDocument(SAPModel):
    """Goods receipt posted in MIGO (movement type 101)."""

    material_document: str = Field(alias="MaterialDocument")
    material_document_year: str = Field(alias="MaterialDocumentYear")
    posting_date: date = Field(alias="PostingDate")
    items: list[MaterialDocumentItem] = Field(alias="to_MaterialDocumentItem")


# --------------------------------------------------------------------------- supplier invoice


class SupplierInvoiceItem(SAPModel):
    """Invoice line with a purchase-order reference (A_SuplrInvcItemPurOrdRef)."""

    supplier_invoice_item: str = Field(alias="SupplierInvoiceItem")
    purchase_order: str = Field(alias="PurchaseOrder")
    purchase_order_item: str = Field(alias="PurchaseOrderItem")
    quantity_in_purchase_order_unit: Decimal = Field(alias="QuantityInPurchaseOrderUnit")
    purchase_order_quantity_unit: str = Field(alias="PurchaseOrderQuantityUnit")
    supplier_invoice_item_amount: Decimal = Field(alias="SupplierInvoiceItemAmount")

    @property
    def unit_price(self) -> Decimal:
        return self.supplier_invoice_item_amount / self.quantity_in_purchase_order_unit


class SupplierInvoice(SAPModel):
    """Supplier invoice as entered in MIRO.

    ``supplier_tax_number`` and ``supplier_bank_account`` are what the *invoice document*
    states. The matching engine compares them with supplier master data.
    """

    supplier_invoice: str = Field(alias="SupplierInvoice")
    fiscal_year: str = Field(alias="FiscalYear")
    invoicing_party: str = Field(alias="InvoicingParty")
    supplier_invoice_id_by_invcg_party: str = Field(alias="SupplierInvoiceIDByInvcgParty")
    document_date: date = Field(alias="DocumentDate")
    document_currency: str = Field(alias="DocumentCurrency")
    invoice_gross_amount: Decimal = Field(alias="InvoiceGrossAmount")
    tax_amount: Decimal = Field(alias="TaxAmount")
    supplier_tax_number: str | None = Field(default=None, alias="SupplierTaxNumber")
    supplier_bank_account: str | None = Field(default=None, alias="SupplierBankAccount")
    items: list[SupplierInvoiceItem] = Field(alias="to_SuplrInvcItemPurOrdRef")

    @property
    def net_amount(self) -> Decimal:
        return sum((i.supplier_invoice_item_amount for i in self.items), Decimal("0"))
