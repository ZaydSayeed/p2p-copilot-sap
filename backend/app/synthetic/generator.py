"""Synthetic SAP procure-to-pay data with planted, labeled exceptions.

Generates suppliers, materials, purchase contracts, purchase orders (ME21N), goods
receipts (MIGO), and supplier invoices (MIRO). A configurable share of invoices gets
exactly one planted defect, and the ground-truth label for every invoice is recorded.
That labeled set is what the matching engine and the AI extraction pipeline are
measured against.

Clean invoices are not always perfectly exact: some carry small rounding differences
that stay inside SAP tolerances, so a correct engine must not flag them.

Everything is driven by a seeded ``random.Random``, so the same seed always produces
the same dataset.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.domain.exceptions import ExceptionCode
from app.domain.models import (
    Material,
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
from app.synthetic import catalog

CENT = Decimal("0.01")
TAX_RATE = Decimal("0.0825")
FISCAL_YEAR = "2026"
PERIOD_START = date(2026, 1, 5)
PERIOD_END = date(2026, 10, 31)

# Planted-defect sizes, chosen well outside the default tolerances in the matching
# engine (price: 2% or $50 per line; small differences: $10).
PRICE_VARIANCE_RANGE = (0.06, 0.15)
OFF_CONTRACT_RANGE = (0.06, 0.15)
PARTIAL_RECEIPT_RANGE = (0.55, 0.90)
HEADER_MISMATCH_RANGE = (100, 900)
# Clean-invoice rounding noise: below 0.4% of the line and never above $5.
NOISE_MAX_SHARE = 0.004
NOISE_MAX_ABS = Decimal("5.00")


def money(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class P2PDataset:
    suppliers: list[Supplier] = field(default_factory=list)
    materials: list[Material] = field(default_factory=list)
    contracts: list[PurchaseContract] = field(default_factory=list)
    purchase_orders: list[PurchaseOrder] = field(default_factory=list)
    goods_receipts: list[MaterialDocument] = field(default_factory=list)
    invoices: list[SupplierInvoice] = field(default_factory=list)
    labels: dict[str, frozenset[ExceptionCode]] = field(default_factory=dict)

    def write_json(self, out_dir: Path) -> None:
        """Write each document type as SAP-shaped JSON, plus the ground-truth labels."""
        out_dir.mkdir(parents=True, exist_ok=True)
        collections = {
            "suppliers": self.suppliers,
            "materials": self.materials,
            "purchase_contracts": self.contracts,
            "purchase_orders": self.purchase_orders,
            "goods_receipts": self.goods_receipts,
            "supplier_invoices": self.invoices,
        }
        for name, docs in collections.items():
            payload = [d.to_sap() for d in docs]
            (out_dir / f"{name}.json").write_text(json.dumps(payload, indent=2))
        labels = {inv: sorted(codes) for inv, codes in self.labels.items()}
        (out_dir / "labels.json").write_text(json.dumps(labels, indent=2))


@dataclass
class _Draft:
    """A purchase order plus its receipt and invoice, before a defect is planted."""

    po: PurchaseOrder
    gr: MaterialDocument | None
    invoice: SupplierInvoice


class SyntheticP2PGenerator:
    def __init__(self, seed: int = 42, defect_rate: float = 0.35) -> None:
        if not 0 <= defect_rate <= 1:
            raise ValueError("defect_rate must be between 0 and 1")
        self.rng = random.Random(seed)
        self.defect_rate = defect_rate
        self._counters: dict[str, int] = {}
        self._ref_counters: dict[str, int] = {}
        self.dataset = P2PDataset()
        self._ref_style: dict[str, str] = {}

    # ------------------------------------------------------------------ public API

    def generate(self, n_invoices: int = 500, n_suppliers: int = 40) -> P2PDataset:
        self._make_materials()
        self._make_suppliers(n_suppliers)
        self._make_contracts()

        defects: dict[ExceptionCode, Callable[[_Draft], _Draft]] = {
            ExceptionCode.PRICE_VARIANCE: self._plant_price_variance,
            ExceptionCode.QUANTITY_VARIANCE: self._plant_quantity_variance,
            ExceptionCode.NO_GOODS_RECEIPT: self._plant_no_goods_receipt,
            ExceptionCode.HEADER_TOTAL_MISMATCH: self._plant_header_mismatch,
            ExceptionCode.UNIT_OF_MEASURE_MISMATCH: self._plant_uom_mismatch,
            ExceptionCode.UNMATCHED_PO_LINE: self._plant_unmatched_line,
            ExceptionCode.OFF_CONTRACT_PRICE: self._plant_off_contract,
            ExceptionCode.INVOICE_BEFORE_PO: self._plant_invoice_before_po,
            ExceptionCode.BANK_DETAILS_CHANGED: self._plant_bank_change,
            ExceptionCode.MISSING_TAX_ID: self._plant_missing_tax_id,
        }
        n_duplicates = round(n_invoices * self.defect_rate / (len(defects) + 1))
        n_originals = n_invoices - n_duplicates

        drafts: list[tuple[_Draft, frozenset[ExceptionCode]]] = []
        for _ in range(n_originals):
            draft = self._clean_draft()
            if self.rng.random() < self.defect_rate:
                code = self.rng.choice(list(defects))
                draft = defects[code](draft)
                drafts.append((draft, frozenset({code})))
            else:
                drafts.append((draft, frozenset()))

        # Duplicates re-submit an earlier clean invoice with a reformatted reference.
        clean = [d for d, codes in drafts if not codes]
        for original in self.rng.sample(clean, min(n_duplicates, len(clean))):
            drafts.append(
                (self._duplicate_of(original), frozenset({ExceptionCode.DUPLICATE_INVOICE}))
            )

        drafts.sort(
            key=lambda pair: (pair[0].invoice.document_date, pair[0].invoice.supplier_invoice)
        )
        seen_pos: set[str] = set()
        seen_grs: set[str] = set()
        for draft, codes in drafts:
            if draft.po.purchase_order not in seen_pos:
                seen_pos.add(draft.po.purchase_order)
                self.dataset.purchase_orders.append(draft.po)
            if draft.gr is not None and draft.gr.material_document not in seen_grs:
                seen_grs.add(draft.gr.material_document)
                self.dataset.goods_receipts.append(draft.gr)
            self.dataset.invoices.append(draft.invoice)
            self.dataset.labels[draft.invoice.supplier_invoice] = codes
        return self.dataset

    # ------------------------------------------------------------------ ids and helpers

    def _next_id(self, kind: str, start: int, width: int = 10) -> str:
        self._counters[kind] = self._counters.get(kind, start - 1) + 1
        return str(self._counters[kind]).zfill(width)

    def _random_date(self, start: date, end: date) -> date:
        return start + timedelta(days=self.rng.randint(0, (end - start).days))

    def _supplier(self, supplier_id: str) -> Supplier:
        return next(s for s in self.dataset.suppliers if s.supplier == supplier_id)

    def _contract_for(self, supplier_id: str) -> PurchaseContract:
        return next(c for c in self.dataset.contracts if c.supplier == supplier_id)

    def _invoice_reference(self, supplier_id: str) -> str:
        n = self._ref_counters.get(supplier_id, self.rng.randint(1000, 8000)) + 1
        self._ref_counters[supplier_id] = n
        style = self._ref_style[supplier_id]
        return style.format(n=n, year=FISCAL_YEAR)

    # ------------------------------------------------------------------ master data

    def _make_materials(self) -> None:
        for desc, unit, _ in catalog.MATERIALS:
            self.dataset.materials.append(
                Material(
                    material=self._next_id("material", 100001, width=9),
                    material_description=desc,
                    base_unit=unit,
                )
            )

    def _make_suppliers(self, n: int) -> None:
        names: set[str] = set()
        while len(names) < n:
            names.add(
                f"{self.rng.choice(catalog.SUPPLIER_PREFIXES)} "
                f"{self.rng.choice(catalog.SUPPLIER_SUFFIXES)} "
                f"{self.rng.choice(catalog.SUPPLIER_LEGAL)}"
            )
        ref_styles = ["INV-{n}", "{n}", "SI/{year}/{n}", "INV{n}"]
        for name in sorted(names):
            supplier_id = self._next_id("supplier", 1000001)
            self._ref_style[supplier_id] = self.rng.choice(ref_styles)
            self.dataset.suppliers.append(
                Supplier(
                    supplier=supplier_id,
                    supplier_name=name,
                    country=self.rng.choice(catalog.COUNTRIES),
                    tax_number=f"{self.rng.randint(10, 99)}-{self.rng.randint(1000000, 9999999)}",
                    bank_account=self._random_bank_account(),
                    payment_terms=self.rng.choice(catalog.PAYMENT_TERMS),
                )
            )

    def _random_bank_account(self) -> str:
        return f"ACCT-{self.rng.randint(10**9, 10**10 - 1)}"

    def _make_contracts(self) -> None:
        price_ranges = {desc: rng for desc, _, rng in catalog.MATERIALS}
        for supplier in self.dataset.suppliers:
            materials = self.rng.sample(self.dataset.materials, self.rng.randint(4, 8))
            items = [
                PurchaseContractItem(
                    purchase_contract_item=str(10 * (i + 1)).zfill(5),
                    material=m.material,
                    contract_net_price_amount=money(
                        self.rng.uniform(*price_ranges[m.material_description])
                    ),
                    order_price_unit=m.base_unit,
                )
                for i, m in enumerate(materials)
            ]
            self.dataset.contracts.append(
                PurchaseContract(
                    purchase_contract=self._next_id("contract", 4600000001),
                    supplier=supplier.supplier,
                    document_currency=catalog.CURRENCY,
                    validity_start_date=date(2026, 1, 1),
                    validity_end_date=date(2026, 12, 31),
                    items=items,
                )
            )

    # ------------------------------------------------------------------ clean document chain

    def _clean_draft(self) -> _Draft:
        supplier = self.rng.choice(self.dataset.suppliers)
        contract = self._contract_for(supplier.supplier)
        po_date = self._random_date(PERIOD_START, PERIOD_END)
        lines = self.rng.sample(contract.items, self.rng.randint(1, min(4, len(contract.items))))

        po_items = []
        for i, line in enumerate(lines):
            unit_price = line.contract_net_price_amount
            # Order enough units that each line is worth at least about $300.
            min_qty = max(2, int(300 / float(unit_price)) + 1)
            qty = Decimal(self.rng.randint(min_qty, min_qty * 4))
            po_items.append(
                PurchaseOrderItem(
                    purchase_order_item=str(10 * (i + 1)).zfill(5),
                    material=line.material,
                    plant=self.rng.choice(catalog.PLANTS),
                    order_quantity=qty,
                    purchase_order_quantity_unit=line.order_price_unit,
                    net_price_amount=unit_price,
                    purchase_contract=contract.purchase_contract,
                )
            )
        po = PurchaseOrder(
            purchase_order=self._next_id("po", 4500000001),
            supplier=supplier.supplier,
            company_code=catalog.COMPANY_CODE,
            purchase_order_date=po_date,
            document_currency=catalog.CURRENCY,
            items=po_items,
        )

        gr_date = po_date + timedelta(days=self.rng.randint(3, 20))
        gr = self._goods_receipt(
            po, gr_date, {i.purchase_order_item: i.order_quantity for i in po_items}
        )

        invoice_items = []
        for i, item in enumerate(po_items):
            amount = money(item.order_quantity * item.unit_price)
            if self.rng.random() < 0.3:  # small rounding difference, inside tolerance
                cap = min(NOISE_MAX_ABS, money(amount * Decimal(str(NOISE_MAX_SHARE))))
                amount += money(self.rng.uniform(-1, 1) * float(cap))
            invoice_items.append(self._invoice_item(i, po, item, item.order_quantity, amount))

        invoice = self._invoice(
            supplier=supplier,
            document_date=gr_date + timedelta(days=self.rng.randint(0, 10)),
            items=invoice_items,
        )
        return _Draft(po=po, gr=gr, invoice=invoice)

    def _goods_receipt(
        self, po: PurchaseOrder, posting_date: date, quantities: dict[str, Decimal]
    ) -> MaterialDocument:
        items = [
            MaterialDocumentItem(
                material_document_item=str(i + 1).zfill(4),
                purchase_order=po.purchase_order,
                purchase_order_item=item.purchase_order_item,
                material=item.material,
                quantity_in_entry_unit=quantities[item.purchase_order_item],
                entry_unit=item.purchase_order_quantity_unit,
            )
            for i, item in enumerate(po.items)
        ]
        return MaterialDocument(
            material_document=self._next_id("matdoc", 5000000001),
            material_document_year=FISCAL_YEAR,
            posting_date=posting_date,
            items=items,
        )

    @staticmethod
    def _invoice_item(
        index: int, po: PurchaseOrder, item: PurchaseOrderItem, qty: Decimal, amount: Decimal
    ) -> SupplierInvoiceItem:
        return SupplierInvoiceItem(
            supplier_invoice_item=str(index + 1).zfill(6),
            purchase_order=po.purchase_order,
            purchase_order_item=item.purchase_order_item,
            quantity_in_purchase_order_unit=qty,
            purchase_order_quantity_unit=item.purchase_order_quantity_unit,
            supplier_invoice_item_amount=amount,
        )

    def _invoice(
        self,
        supplier: Supplier,
        document_date: date,
        items: list[SupplierInvoiceItem],
        reference: str | None = None,
    ) -> SupplierInvoice:
        net = sum((i.supplier_invoice_item_amount for i in items), Decimal("0"))
        tax = money(net * TAX_RATE)
        return SupplierInvoice(
            supplier_invoice=self._next_id("invoice", 5105600001),
            fiscal_year=FISCAL_YEAR,
            invoicing_party=supplier.supplier,
            supplier_invoice_id_by_invcg_party=reference
            or self._invoice_reference(supplier.supplier),
            document_date=document_date,
            document_currency=catalog.CURRENCY,
            invoice_gross_amount=net + tax,
            tax_amount=tax,
            supplier_tax_number=supplier.tax_number,
            supplier_bank_account=supplier.bank_account,
            items=items,
        )

    def _rebuild_invoice(
        self, invoice: SupplierInvoice, items: list[SupplierInvoiceItem]
    ) -> SupplierInvoice:
        """Replace line items and recompute tax and gross so the header stays consistent."""
        net = sum((i.supplier_invoice_item_amount for i in items), Decimal("0"))
        tax = money(net * TAX_RATE)
        return invoice.model_copy(
            update={"items": items, "tax_amount": tax, "invoice_gross_amount": net + tax}
        )

    # ------------------------------------------------------------------ planted defects
    # Each method plants exactly one defect and leaves the rest of the chain consistent.

    def _pick_line(self, draft: _Draft) -> int:
        return self.rng.randrange(len(draft.invoice.items))

    def _plant_price_variance(self, draft: _Draft) -> _Draft:
        idx = self._pick_line(draft)
        po_item = draft.po.items[idx]
        factor = Decimal(str(1 + self.rng.uniform(*PRICE_VARIANCE_RANGE)))
        amount = money(po_item.order_quantity * po_item.unit_price * factor)
        items = list(draft.invoice.items)
        items[idx] = items[idx].model_copy(update={"supplier_invoice_item_amount": amount})
        return _Draft(draft.po, draft.gr, self._rebuild_invoice(draft.invoice, items))

    def _plant_quantity_variance(self, draft: _Draft) -> _Draft:
        """Goods only partly received, but the invoice bills the full ordered quantity."""
        idx = self._pick_line(draft)
        target = draft.po.items[idx].purchase_order_item
        quantities = {}
        for item in draft.po.items:
            qty = item.order_quantity
            if item.purchase_order_item == target:
                share = Decimal(str(self.rng.uniform(*PARTIAL_RECEIPT_RANGE)))
                qty = max(Decimal("1"), (qty * share).quantize(Decimal("1")))
                if qty >= item.order_quantity:
                    qty = item.order_quantity - 1
            quantities[item.purchase_order_item] = qty
        assert draft.gr is not None
        gr = self._goods_receipt(draft.po, draft.gr.posting_date, quantities)
        # Exact amounts on all lines so only the quantity check can fire.
        items = [
            i.model_copy(
                update={
                    "supplier_invoice_item_amount": money(po_i.order_quantity * po_i.unit_price)
                }
            )
            for i, po_i in zip(draft.invoice.items, draft.po.items, strict=True)
        ]
        return _Draft(draft.po, gr, self._rebuild_invoice(draft.invoice, items))

    def _plant_no_goods_receipt(self, draft: _Draft) -> _Draft:
        return _Draft(draft.po, None, draft.invoice)

    def _plant_header_mismatch(self, draft: _Draft) -> _Draft:
        extra = money(self.rng.uniform(*HEADER_MISMATCH_RANGE))
        invoice = draft.invoice.model_copy(
            update={"invoice_gross_amount": draft.invoice.invoice_gross_amount + extra}
        )
        return _Draft(draft.po, draft.gr, invoice)

    def _plant_uom_mismatch(self, draft: _Draft) -> _Draft:
        idx = self._pick_line(draft)
        items = list(draft.invoice.items)
        unit = items[idx].purchase_order_quantity_unit
        items[idx] = items[idx].model_copy(
            update={"purchase_order_quantity_unit": catalog.ALTERNATE_UNIT[unit]}
        )
        return _Draft(draft.po, draft.gr, self._rebuild_invoice(draft.invoice, items))

    def _plant_unmatched_line(self, draft: _Draft) -> _Draft:
        """Add a billed line that references a PO item that does not exist."""
        template = draft.invoice.items[0]
        ghost = template.model_copy(
            update={
                "supplier_invoice_item": str(len(draft.invoice.items) + 1).zfill(6),
                "purchase_order_item": "00990",
                "quantity_in_purchase_order_unit": Decimal(self.rng.randint(5, 40)),
                "supplier_invoice_item_amount": money(self.rng.uniform(150, 1200)),
            }
        )
        items = [*draft.invoice.items, ghost]
        return _Draft(draft.po, draft.gr, self._rebuild_invoice(draft.invoice, items))

    def _plant_off_contract(self, draft: _Draft) -> _Draft:
        """The PO itself was raised above the negotiated contract price; the invoice
        matches the PO, so standard MIRO tolerances would not catch it."""
        # Use the highest-priced line so the increase survives rounding to the cent
        # (6% of a $0.05 washer rounds back to $0.05).
        idx = max(range(len(draft.po.items)), key=lambda i: draft.po.items[i].net_price_amount)
        factor = Decimal(str(1 + self.rng.uniform(*OFF_CONTRACT_RANGE)))
        po_items = list(draft.po.items)
        new_price = money(po_items[idx].net_price_amount * factor)
        if new_price <= po_items[idx].net_price_amount * Decimal("1.05"):
            new_price = money(po_items[idx].net_price_amount * Decimal("1.06")) + CENT
        po_items[idx] = po_items[idx].model_copy(update={"net_price_amount": new_price})
        po = draft.po.model_copy(update={"items": po_items})
        items = [
            i.model_copy(
                update={
                    "supplier_invoice_item_amount": money(po_i.order_quantity * po_i.unit_price)
                }
            )
            for i, po_i in zip(draft.invoice.items, po.items, strict=True)
        ]
        return _Draft(po, draft.gr, self._rebuild_invoice(draft.invoice, items))

    def _plant_invoice_before_po(self, draft: _Draft) -> _Draft:
        early = draft.po.purchase_order_date - timedelta(days=self.rng.randint(1, 20))
        return _Draft(draft.po, draft.gr, draft.invoice.model_copy(update={"document_date": early}))

    def _plant_bank_change(self, draft: _Draft) -> _Draft:
        invoice = draft.invoice.model_copy(
            update={"supplier_bank_account": self._random_bank_account()}
        )
        return _Draft(draft.po, draft.gr, invoice)

    def _plant_missing_tax_id(self, draft: _Draft) -> _Draft:
        return _Draft(
            draft.po, draft.gr, draft.invoice.model_copy(update={"supplier_tax_number": None})
        )

    def _duplicate_of(self, original: _Draft) -> _Draft:
        """Same supplier and amount, resubmitted a few days later with the reference
        reformatted (case, separators, leading zeros), so an exact-match check misses it."""
        ref = original.invoice.supplier_invoice_id_by_invcg_party
        digits = "".join(ch for ch in ref if ch.isdigit())
        number = digits[-4:] if len(digits) > 4 else digits  # drop an embedded year
        variants = [f"inv{number}", f"00{number}", f"INV {number}", f"{number}-1", f"INV-{number}"]
        variants = [v for v in variants if v != ref]
        duplicate = original.invoice.model_copy(
            update={
                "supplier_invoice": self._next_id("invoice", 5105600001),
                "supplier_invoice_id_by_invcg_party": self.rng.choice(variants),
                "document_date": original.invoice.document_date
                + timedelta(days=self.rng.randint(1, 6)),
            }
        )
        return _Draft(original.po, original.gr, duplicate)
