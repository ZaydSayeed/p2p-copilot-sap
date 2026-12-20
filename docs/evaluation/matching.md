# Evaluation: Matching Engine

Generated with `make eval` (2,000 synthetic invoices, seed 42, about 36% with one planted exception each). Regenerate it any time; the numbers below are pasted from the command's output.

## How to read this

- **Ground truth** comes from the synthetic generator, which plants exactly one labeled defect in a share of invoices. Clean invoices also carry small rounding differences *inside* SAP tolerance, so a correct engine must leave them alone.
- **The copilot's perfect score is a consistency check, not the headline.** The engine and the generator encode the same business rules, so 100% shows the rules are implemented correctly end to end. Accuracy will be tested harder in Phase 3, when invoices are read from PDFs by the AI extraction pipeline and real reading errors enter.
- **The headline is the gap to standard SAP.** The baseline reproduces out-of-the-box MIRO: tolerance keys PP, DQ, DW and BD, and SAP's exact duplicate check (same reference text, amount and date).

## Copilot

| Exception | SAP key | TP | FP | FN | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| PRICE_VARIANCE | PP | 68 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| QUANTITY_VARIANCE | DQ | 70 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| NO_GOODS_RECEIPT | DW | 66 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| HEADER_TOTAL_MISMATCH | BD | 70 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| UNIT_OF_MEASURE_MISMATCH | — | 59 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| UNMATCHED_PO_LINE | — | 62 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| OFF_CONTRACT_PRICE | — | 62 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| DUPLICATE_INVOICE | — | 64 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| INVOICE_BEFORE_PO | — | 69 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| BANK_DETAILS_CHANGED | — | 65 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| MISSING_TAX_ID | — | 64 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| **All (micro)** | | 719 | 0 | 0 | 1.000 | 1.000 | 1.000 |

- Invoices: 2000 (1281 clean)
- Invoice-level exact match: 100.0%
- Defective invoices blocked (any reason): 719/719 (100.0%)
- Defective invoices blocked for the right reason: 719/719 (100.0%)
- Clean invoices wrongly blocked: 0 (0.0%)
- Amount flagged at risk: 535,505.11

## Standard SAP MIRO (baseline)

| Exception | SAP key | TP | FP | FN | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| PRICE_VARIANCE | PP | 68 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| QUANTITY_VARIANCE | DQ | 70 | 64 | 0 | 0.522 | 1.000 | 0.686 |
| NO_GOODS_RECEIPT | DW | 66 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| HEADER_TOTAL_MISMATCH | BD | 70 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| UNIT_OF_MEASURE_MISMATCH | — | 59 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| UNMATCHED_PO_LINE | — | 62 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| OFF_CONTRACT_PRICE | — | 0 | 0 | 62 | 1.000 | 0.000 | 0.000 |
| DUPLICATE_INVOICE | — | 0 | 0 | 64 | 1.000 | 0.000 | 0.000 |
| INVOICE_BEFORE_PO | — | 0 | 0 | 69 | 1.000 | 0.000 | 0.000 |
| BANK_DETAILS_CHANGED | — | 0 | 0 | 65 | 1.000 | 0.000 | 0.000 |
| MISSING_TAX_ID | — | 0 | 0 | 64 | 1.000 | 0.000 | 0.000 |
| **All (micro)** | | 395 | 64 | 324 | 0.861 | 0.549 | 0.671 |

- Invoices: 2000 (1281 clean)
- Invoice-level exact match: 83.8%
- Defective invoices blocked (any reason): 459/719 (63.8%)
- Defective invoices blocked for the right reason: 395/719 (54.9%)
- Clean invoices wrongly blocked: 0 (0.0%)
- Amount flagged at risk: 368,078.98

## Recall: baseline vs copilot

| Exception | Standard SAP recall | Copilot recall |
|---|---:|---:|
| PRICE_VARIANCE | 100% | 100% |
| QUANTITY_VARIANCE | 100% | 100% |
| NO_GOODS_RECEIPT | 100% | 100% |
| HEADER_TOTAL_MISMATCH | 100% | 100% |
| UNIT_OF_MEASURE_MISMATCH | 100% | 100% |
| UNMATCHED_PO_LINE | 100% | 100% |
| OFF_CONTRACT_PRICE | 0% | 100% |
| DUPLICATE_INVOICE | 0% | 100% |
| INVOICE_BEFORE_PO | 0% | 100% |
| BANK_DETAILS_CHANGED | 0% | 100% |
| MISSING_TAX_ID | 0% | 100% |
| **All exceptions** | **55%** | **100%** |

| Defective invoices | Standard SAP | Copilot |
|---|---:|---:|
| Blocked for any reason | 64% | 100% |
| Blocked for the right reason | 55% | 100% |
| Clean invoices wrongly blocked | 0% | 0% |

## What the baseline misses, and why it matters

| Exception | Why standard MIRO misses it | Business risk |
|---|---|---|
| Off-contract price | Tolerances compare the invoice to the **PO**. If the PO itself is above the contract price, the invoice matches and posts. | Systematic overpayment vs negotiated prices |
| Reformatted duplicate | SAP's duplicate check needs the reference text to match exactly; `INV-5123` vs `inv5123` passes. | Duplicate payment (often caught only by a recovery audit) |
| Bank details changed | MIRO does not compare the invoice's bank account with the supplier master. | Payment-redirection fraud |
| Missing tax ID | Not a matching check. | Invalid tax invoice, input-tax risk |
| Invoice before PO | Not a matching check. | Maverick buying: ordering outside procurement |

Note the baseline's quantity-variance false positives: a missed duplicate usually bills goods that were already invoiced, so SAP still blocks it, but as a *quantity variance*. A clerk reading that reason may release it once more goods arrive. That is why "blocked for the right reason" is reported separately from "blocked for any reason".

## Real SAP data

The engine also runs on documents from the SAP S/4HANA Cloud sandbox (PO 4500000012, goods receipt 5000000054, invoices 5100000001-3). It flags invoice **5100000002 as a duplicate** of 5100000001, and **5100000003 line 30 as a $20.00 price variance** ($460 billed against 20 × $22). See `backend/tests/test_matching_engine.py::test_real_sap_invoices_duplicate_and_price_variance`.
