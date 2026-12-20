"""Matching results: exceptions found on an invoice and the resulting posting decision."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.domain.exceptions import FRAUD_RISK, SAP_TOLERANCE_KEY, ExceptionCode, PaymentBlock


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True)
class MatchException:
    code: ExceptionCode
    message: str
    amount_at_risk: Decimal = Decimal("0.00")
    supplier_invoice_item: str | None = None
    details: dict = field(default_factory=dict)

    @property
    def tolerance_key(self) -> str | None:
        return SAP_TOLERANCE_KEY.get(self.code)

    @property
    def severity(self) -> Severity:
        if self.code in FRAUD_RISK:
            return Severity.CRITICAL
        if self.amount_at_risk >= Decimal("1000"):
            return Severity.HIGH
        if self.amount_at_risk >= Decimal("100"):
            return Severity.MEDIUM
        if self.amount_at_risk > 0:
            return Severity.LOW
        return Severity.MEDIUM  # non-monetary findings (dates, tax ID, units) need review


@dataclass(frozen=True)
class MatchResult:
    supplier_invoice: str
    fiscal_year: str
    exceptions: tuple[MatchException, ...]

    @property
    def codes(self) -> frozenset[ExceptionCode]:
        return frozenset(e.code for e in self.exceptions)

    @property
    def is_blocked(self) -> bool:
        return bool(self.exceptions)

    @property
    def payment_block(self) -> PaymentBlock | None:
        if not self.exceptions:
            return None
        if self.codes & FRAUD_RISK:
            return PaymentBlock.BLOCKED_FOR_PAYMENT
        return PaymentBlock.INVOICE_VERIFICATION

    @property
    def amount_at_risk(self) -> Decimal:
        return sum((e.amount_at_risk for e in self.exceptions), Decimal("0.00"))
