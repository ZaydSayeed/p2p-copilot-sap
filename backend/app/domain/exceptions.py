"""Invoice exception types, mapped to SAP invoice-verification concepts.

Where SAP has a standard tolerance key (configured in OMR6), the exception records it.
Checks that go beyond standard MIRO, such as contract price compliance, fuzzy duplicate
detection and bank-detail changes, have no tolerance key.
"""

from enum import StrEnum


class ExceptionCode(StrEnum):
    PRICE_VARIANCE = "PRICE_VARIANCE"
    QUANTITY_VARIANCE = "QUANTITY_VARIANCE"
    NO_GOODS_RECEIPT = "NO_GOODS_RECEIPT"
    HEADER_TOTAL_MISMATCH = "HEADER_TOTAL_MISMATCH"
    UNIT_OF_MEASURE_MISMATCH = "UNIT_OF_MEASURE_MISMATCH"
    UNMATCHED_PO_LINE = "UNMATCHED_PO_LINE"
    OFF_CONTRACT_PRICE = "OFF_CONTRACT_PRICE"
    DUPLICATE_INVOICE = "DUPLICATE_INVOICE"
    INVOICE_BEFORE_PO = "INVOICE_BEFORE_PO"
    BANK_DETAILS_CHANGED = "BANK_DETAILS_CHANGED"
    MISSING_TAX_ID = "MISSING_TAX_ID"


class PaymentBlock(StrEnum):
    """SAP payment block reasons used on blocked invoices."""

    INVOICE_VERIFICATION = "R"  # set automatically by MIRO when a tolerance is exceeded
    BLOCKED_FOR_PAYMENT = "A"  # manual block, used here for fraud-risk exceptions


# SAP standard tolerance key for each exception, where one exists.
SAP_TOLERANCE_KEY: dict[ExceptionCode, str] = {
    ExceptionCode.PRICE_VARIANCE: "PP",  # price variance
    ExceptionCode.QUANTITY_VARIANCE: "DQ",  # quantity variance (invoice qty > GR qty)
    ExceptionCode.NO_GOODS_RECEIPT: "DW",  # quantity variance when GR quantity is zero
    ExceptionCode.HEADER_TOTAL_MISMATCH: "BD",  # beyond the small-difference tolerance
}

# Exceptions that indicate possible fraud are blocked for payment (A), not just for
# invoice verification (R).
FRAUD_RISK: frozenset[ExceptionCode] = frozenset(
    {ExceptionCode.BANK_DETAILS_CHANGED, ExceptionCode.DUPLICATE_INVOICE}
)
