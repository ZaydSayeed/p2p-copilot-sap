"""Tolerance configuration, modeled on SAP invoice-verification tolerance keys (OMR6).

In SAP each key can carry a percentage limit and an absolute limit, and a variance is
blocked as soon as it exceeds any active limit. These defaults are typical starting
values. A client sets its own per company code.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Tolerances:
    # PP: price variance per invoice line (overbilling only; underbilling favors the buyer).
    price_upper_pct: Decimal = Decimal("2.0")
    price_upper_abs: Decimal = Decimal("50.00")

    # DQ / DW: invoiced quantity above the open received quantity. 0 = any excess blocks.
    quantity_excess_abs: Decimal = Decimal("0.00")

    # BD: small differences between the header gross and net + tax are accepted.
    small_difference_abs: Decimal = Decimal("10.00")

    # Contract compliance (beyond standard MIRO): PO price above the contract price.
    contract_upper_pct: Decimal = Decimal("2.0")

    # Duplicate detection: same supplier, same core reference number, same gross amount.
    duplicate_amount_abs: Decimal = Decimal("1.00")
    duplicate_window_days: int = 120


DEFAULT_TOLERANCES = Tolerances()
