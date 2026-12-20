"""Deterministic three-way match for SAP S/4HANA supplier invoices.

Compares each invoice with its purchase order (ME21N), goods receipts (MIGO, movement
type 101), and the purchase contract, applying SAP-style tolerances. No language model
is involved: every number in an exception is computed here and can be re-checked by hand.

Order of checks for one invoice:
  1. Duplicate: same supplier, same core reference number, same gross amount as an
     earlier invoice. A duplicate is the root cause, so no further checks run and its
     quantities are not counted as invoiced.
  2. Header: total consistency (BD), invoice dated before its PO, tax ID and bank
     account against supplier master data.
  3. Lines: PO line exists, unit of measure, price (PP), quantity against open received
     quantity (DQ, or DW when nothing was received), and contract price compliance.

Invoices must be matched in posting order (``match_all`` sorts them), because the
quantity check subtracts what earlier invoices already billed, as SAP does.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.domain.exceptions import ExceptionCode as E
from app.domain.models import (
    MaterialDocument,
    PurchaseContract,
    PurchaseOrder,
    Supplier,
    SupplierInvoice,
    SupplierInvoiceItem,
)
from app.matching.results import MatchException, MatchResult
from app.matching.tolerances import DEFAULT_TOLERANCES, Tolerances

CENT = Decimal("0.01")
_DIGIT_RUNS = re.compile(r"\d+")


def core_reference(reference: str) -> str:
    """Reduce a supplier's invoice reference to its core number, so reformatted
    resubmissions compare equal: 'INV-5123', 'inv5123', '005123', 'SI/2026/5123' and
    '5123-1' all give '5123'.

    Takes the longest run of digits, ignoring year-like runs (1990-2099) when another
    run exists, and strips leading zeros. A reference with no digits is compared as
    upper-case letters only.
    """
    runs = _DIGIT_RUNS.findall(reference)
    if not runs:
        return re.sub(r"[^A-Z]", "", reference.upper())
    non_year = [r for r in runs if not (len(r) == 4 and 1990 <= int(r) <= 2099)]
    candidates = non_year or runs
    longest = max(len(r) for r in candidates)
    core = [r for r in candidates if len(r) == longest][-1]
    return core.lstrip("0") or "0"


@dataclass
class MatchingContext:
    """Reference data the engine matches against, plus running state across invoices."""

    purchase_orders: dict[str, PurchaseOrder]
    received: dict[tuple[str, str], Decimal]
    contracts: dict[str, PurchaseContract]
    suppliers: dict[str, Supplier]
    invoiced: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    history: list[SupplierInvoice] = field(default_factory=list)

    @classmethod
    def build(
        cls,
        purchase_orders: Iterable[PurchaseOrder],
        goods_receipts: Iterable[MaterialDocument],
        contracts: Iterable[PurchaseContract] = (),
        suppliers: Iterable[Supplier] = (),
    ) -> MatchingContext:
        received: dict[tuple[str, str], Decimal] = {}
        for gr in goods_receipts:
            for item in gr.items:
                key = (item.purchase_order, item.purchase_order_item)
                received[key] = received.get(key, Decimal("0")) + item.quantity_in_entry_unit
        return cls(
            purchase_orders={p.purchase_order: p for p in purchase_orders},
            received=received,
            contracts={c.purchase_contract: c for c in contracts},
            suppliers={s.supplier: s for s in suppliers},
        )


# Checks that standard SAP MIRO performs out of the box. Everything else is what the
# copilot adds: contract compliance, fuzzy duplicate detection, bank and tax-ID checks
# against master data, and invoice-before-PO detection.
STANDARD_SAP_CHECKS = frozenset(
    {
        E.PRICE_VARIANCE,
        E.QUANTITY_VARIANCE,
        E.NO_GOODS_RECEIPT,
        E.HEADER_TOTAL_MISMATCH,
        E.UNMATCHED_PO_LINE,
        E.UNIT_OF_MEASURE_MISMATCH,
        E.DUPLICATE_INVOICE,
    }
)


class MatchingEngine:
    """``standard_sap_only=True`` reproduces out-of-the-box MIRO as a baseline: only the
    standard tolerance checks, and SAP's exact duplicate check (same supplier, same
    reference text, same amount, same invoice date)."""

    def __init__(
        self,
        context: MatchingContext,
        tolerances: Tolerances = DEFAULT_TOLERANCES,
        standard_sap_only: bool = False,
    ):
        self.ctx = context
        self.tol = tolerances
        self.standard_sap_only = standard_sap_only

    # ------------------------------------------------------------------ entry points

    def match_all(self, invoices: Iterable[SupplierInvoice]) -> list[MatchResult]:
        ordered = sorted(invoices, key=lambda i: (i.document_date, i.supplier_invoice))
        return [self.match(inv) for inv in ordered]

    def match(self, invoice: SupplierInvoice) -> MatchResult:
        duplicate = self._check_duplicate(invoice)
        if duplicate:
            return self._result(invoice, [duplicate])

        found = self._check_header(invoice)
        for line in invoice.items:
            found.extend(self._check_line(line))
        if self.standard_sap_only:
            found = [f for f in found if f.code in STANDARD_SAP_CHECKS]

        for line in invoice.items:  # only non-duplicates consume received quantity
            key = (line.purchase_order, line.purchase_order_item)
            self.ctx.invoiced[key] = (
                self.ctx.invoiced.get(key, Decimal("0")) + line.quantity_in_purchase_order_unit
            )
        self.ctx.history.append(invoice)
        return self._result(invoice, found)

    @staticmethod
    def _result(invoice: SupplierInvoice, found: list[MatchException]) -> MatchResult:
        return MatchResult(invoice.supplier_invoice, invoice.fiscal_year, tuple(found))

    # ------------------------------------------------------------------ duplicate

    def _is_duplicate_pair(
        self, invoice: SupplierInvoice, earlier: SupplierInvoice, core: str
    ) -> bool:
        same_amount = (
            abs(invoice.invoice_gross_amount - earlier.invoice_gross_amount)
            <= self.tol.duplicate_amount_abs
        )
        if self.standard_sap_only:
            return (
                invoice.invoice_gross_amount == earlier.invoice_gross_amount
                and invoice.supplier_invoice_id_by_invcg_party
                == earlier.supplier_invoice_id_by_invcg_party
                and invoice.document_date == earlier.document_date
            )
        return same_amount and core_reference(earlier.supplier_invoice_id_by_invcg_party) == core

    def _check_duplicate(self, invoice: SupplierInvoice) -> MatchException | None:
        core = core_reference(invoice.supplier_invoice_id_by_invcg_party)
        for earlier in reversed(self.ctx.history):
            if earlier.invoicing_party != invoice.invoicing_party:
                continue
            if (
                abs((invoice.document_date - earlier.document_date).days)
                > self.tol.duplicate_window_days
            ):
                continue
            if self._is_duplicate_pair(invoice, earlier, core):
                return MatchException(
                    code=E.DUPLICATE_INVOICE,
                    message=(
                        f"Possible duplicate of invoice {earlier.supplier_invoice} "
                        f"(reference '{earlier.supplier_invoice_id_by_invcg_party}', "
                        f"{earlier.document_date}): same supplier, same reference number "
                        f"{core}, same amount {invoice.invoice_gross_amount} "
                        f"{invoice.document_currency}."
                    ),
                    amount_at_risk=invoice.invoice_gross_amount,
                    details={
                        "original_invoice": earlier.supplier_invoice,
                        "original_reference": earlier.supplier_invoice_id_by_invcg_party,
                        "reference": invoice.supplier_invoice_id_by_invcg_party,
                        "core_reference": core,
                    },
                )
        return None

    # ------------------------------------------------------------------ header

    def _check_header(self, invoice: SupplierInvoice) -> list[MatchException]:
        found: list[MatchException] = []
        cur = invoice.document_currency

        difference = invoice.invoice_gross_amount - (invoice.net_amount + invoice.tax_amount)
        if abs(difference) > self.tol.small_difference_abs:
            found.append(
                MatchException(
                    code=E.HEADER_TOTAL_MISMATCH,
                    message=(
                        f"Invoice total {invoice.invoice_gross_amount} {cur} does not equal "
                        f"lines {invoice.net_amount} + tax {invoice.tax_amount}; difference "
                        f"{difference} exceeds the small-difference tolerance "
                        f"{self.tol.small_difference_abs}."
                    ),
                    amount_at_risk=abs(difference),
                    details={"difference": str(difference)},
                )
            )

        po_dates: list[date] = [
            po.purchase_order_date
            for po_id in {line.purchase_order for line in invoice.items}
            if (po := self.ctx.purchase_orders.get(po_id)) is not None
        ]
        if po_dates and invoice.document_date < min(po_dates):
            found.append(
                MatchException(
                    code=E.INVOICE_BEFORE_PO,
                    message=(
                        f"Invoice dated {invoice.document_date} is earlier than its purchase "
                        f"order ({min(po_dates)}). Goods or services may have been ordered "
                        f"outside the purchasing process."
                    ),
                    details={
                        "invoice_date": str(invoice.document_date),
                        "po_date": str(min(po_dates)),
                    },
                )
            )

        supplier = self.ctx.suppliers.get(invoice.invoicing_party)
        if supplier is not None:
            if supplier.tax_number and not invoice.supplier_tax_number:
                found.append(
                    MatchException(
                        code=E.MISSING_TAX_ID,
                        message=(
                            "The invoice does not show the supplier's tax ID, which a valid "
                            "tax invoice requires. Request a corrected invoice."
                        ),
                    )
                )
            if (
                supplier.bank_account
                and invoice.supplier_bank_account
                and invoice.supplier_bank_account != supplier.bank_account
            ):
                found.append(
                    MatchException(
                        code=E.BANK_DETAILS_CHANGED,
                        message=(
                            "The bank account on the invoice differs from the supplier master "
                            "record. Verify the change with the supplier through a known contact "
                            "before paying; this is a common payment-fraud pattern."
                        ),
                        amount_at_risk=invoice.invoice_gross_amount,
                        details={
                            "master_account_last4": supplier.bank_account[-4:],
                            "invoice_account_last4": invoice.supplier_bank_account[-4:],
                        },
                    )
                )
        return found

    # ------------------------------------------------------------------ lines

    def _check_line(self, line: SupplierInvoiceItem) -> list[MatchException]:
        po = self.ctx.purchase_orders.get(line.purchase_order)
        po_item = po.item(line.purchase_order_item) if po else None
        item_no = line.supplier_invoice_item
        if po is None or po_item is None:
            return [
                MatchException(
                    code=E.UNMATCHED_PO_LINE,
                    message=(
                        f"Line {item_no} references PO {line.purchase_order} item "
                        f"{line.purchase_order_item}, which does not exist."
                    ),
                    amount_at_risk=line.supplier_invoice_item_amount,
                    supplier_invoice_item=item_no,
                )
            ]

        if line.purchase_order_quantity_unit != po_item.purchase_order_quantity_unit:
            # Price and quantity cannot be compared across units without a conversion.
            return [
                MatchException(
                    code=E.UNIT_OF_MEASURE_MISMATCH,
                    message=(
                        f"Line {item_no} is billed in {line.purchase_order_quantity_unit} but "
                        f"PO item {po_item.purchase_order_item} was ordered in "
                        f"{po_item.purchase_order_quantity_unit}."
                    ),
                    supplier_invoice_item=item_no,
                    details={
                        "invoice_unit": line.purchase_order_quantity_unit,
                        "po_unit": po_item.purchase_order_quantity_unit,
                    },
                )
            ]

        found: list[MatchException] = []
        qty = line.quantity_in_purchase_order_unit
        po_price = po_item.unit_price

        expected = (qty * po_price).quantize(CENT)
        over = line.supplier_invoice_item_amount - expected
        over_pct = (over / expected * 100) if expected else Decimal("0")
        if over > 0 and (over > self.tol.price_upper_abs or over_pct > self.tol.price_upper_pct):
            found.append(
                MatchException(
                    code=E.PRICE_VARIANCE,
                    message=(
                        f"Line {item_no} bills {line.supplier_invoice_item_amount} for {qty} "
                        f"{po_item.purchase_order_quantity_unit} (unit price "
                        f"{line.unit_price.quantize(CENT, ROUND_HALF_UP)}) against PO price "
                        f"{po_price.quantize(CENT)}: "
                        f"{over} ({over_pct.quantize(Decimal('0.1'))}%) over, beyond tolerance "
                        f"PP ({self.tol.price_upper_pct}% / {self.tol.price_upper_abs})."
                    ),
                    amount_at_risk=over,
                    supplier_invoice_item=item_no,
                    details={
                        "po_unit_price": str(po_price),
                        "invoice_unit_price": str(line.unit_price.quantize(Decimal("0.0001"))),
                        "variance_pct": str(over_pct.quantize(Decimal("0.01"))),
                    },
                )
            )

        key = (line.purchase_order, line.purchase_order_item)
        received = self.ctx.received.get(key, Decimal("0"))
        already = self.ctx.invoiced.get(key, Decimal("0"))
        open_qty = received - already
        if received == 0:
            found.append(
                MatchException(
                    code=E.NO_GOODS_RECEIPT,
                    message=(
                        f"Line {item_no} bills {qty} {po_item.purchase_order_quantity_unit} but "
                        f"no goods receipt has been posted for PO item "
                        f"{po_item.purchase_order_item}."
                    ),
                    amount_at_risk=line.supplier_invoice_item_amount,
                    supplier_invoice_item=item_no,
                )
            )
        elif qty > open_qty:
            excess = qty - max(open_qty, Decimal("0"))
            value = (excess * po_price).quantize(CENT)
            if value > self.tol.quantity_excess_abs:
                found.append(
                    MatchException(
                        code=E.QUANTITY_VARIANCE,
                        message=(
                            f"Line {item_no} bills {qty} but only {open_qty} "
                            f"{po_item.purchase_order_quantity_unit} are received and not yet "
                            f"invoiced (received {received}, already invoiced {already}). "
                            f"Excess {excess} worth {value}."
                        ),
                        amount_at_risk=value,
                        supplier_invoice_item=item_no,
                        details={
                            "received": str(received),
                            "already_invoiced": str(already),
                            "excess_quantity": str(excess),
                        },
                    )
                )

        contract = self.ctx.contracts.get(po_item.purchase_contract or "")
        contract_item = contract.price_for(po_item.material) if contract else None
        if contract_item is not None:
            agreed = contract_item.contract_net_price_amount
            limit = agreed * (1 + self.tol.contract_upper_pct / 100)
            if po_price > limit:
                value = ((po_price - agreed) * qty).quantize(CENT)
                found.append(
                    MatchException(
                        code=E.OFF_CONTRACT_PRICE,
                        message=(
                            f"PO item {po_item.purchase_order_item} was ordered at "
                            f"{po_price.quantize(CENT)}, above the contract price {agreed} in "
                            f"contract {contract.purchase_contract}. The invoice matches the PO, "
                            f"so standard MIRO tolerances would not catch this. Overpayment on "
                            f"this line: {value}."
                        ),
                        amount_at_risk=value,
                        supplier_invoice_item=item_no,
                        details={
                            "contract": contract.purchase_contract,
                            "contract_price": str(agreed),
                            "po_price": str(po_price),
                        },
                    )
                )
        return found
