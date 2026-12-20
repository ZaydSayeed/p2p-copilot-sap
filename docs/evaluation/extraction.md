# Evaluation: Invoice Extraction (Docling + IBM Granite)

Generated with `make eval-extraction`: 120 synthetic supplier invoices (seed 7), rendered as PDFs in five supplier layouts. A quarter of them are "scanned": rasterized at 150 dpi with rotation, blur, noise and JPEG artifacts, leaving no text layer. Docling parses each PDF (Apple Vision OCR for scans), and Granite 3.3 8B fills the extraction schema on a 16 GB Apple M5. The extracted invoices then go through the same matching engine as perfect data. Ground truth is the generator's own invoice.

Model responses are cached by model, prompt version and parser version, so a change to validation or matching re-scores all 120 invoices in seconds without calling the model again.

## The number that matters: silent errors

A **caught** error costs a clerk a minute: the invoice goes to manual entry with the failing fields named. A **silent** error is a wrong value that passed every check. It reaches matching on bad data. The validation layer exists to turn the second kind into the first.

Critical fields are invoice number, date, supplier, PO number, line items, gross and tax amounts, and the two identifiers the fraud and tax checks rely on: supplier tax ID and bank account.

| Stage | Invoices | Wrong critical field | Caught | **Silent** |
|---|---:|---:|---:|---:|
| Pilot, before the parsing fixes below (identifiers not counted) | 40 | 12 | 5 | **7** |
| Full run, validation v1 | 120 | 22 | 13 | **9** |
| v2: PO line must exist on the PO; unit required | 120 | 22 | 15 | **7** |
| v3: identifiers missing or not on the page go to review | 120 | 22 | 22 | **0** |
| Held-out run on fresh invoices (seed 8), validation v3 | 60 | 11 | 10 | **1** |
| v4: PO number must exist in SAP (seed 8, now seen) | 60 | 11 | 11 | **0** |
| v4 on a second fresh set (seed 9) | 60 | 14 | 14 | **0** |

**Read the 0 with care.** The v2 and v3 checks were written after looking at the silent errors of this full run, so 0 on the same invoices only shows that they work on the cases that prompted them. The held-out rows, on invoices the fixes never saw, are the honest test.

**The held-out miss.** On 60 fresh invoices, v3 caught 10 of the 11 wrong critical fields. One got through: on scanned invoice 5105600005, OCR turned PO 4500000005 into "450000000śł". The garbled text really is on the page, so the check that every value appears in the document passed it. **Check added (v4):** the PO number must exist in SAP. A garbled PO now goes to a person with "no purchase order 450000000 in SAP", where before it reached matching and was blocked as a missing PO. That moves clean invoices wrongly blocked on this set from 2.7% to 0%; touchless stays at 78.4%. The full 120-invoice run is unchanged at 22 of 22 caught. Because v4 was written after seeing this miss, seed 8 is no longer held out for it, so v4 was scored once more on a second fresh set (seed 9). There, every one of the 14 wrong critical fields went to a person; no clean invoice was wrongly blocked, 76.1% posted with no human touch, and only 2 correctly read invoices were sent to review. The PO-number check never fired on seed 9 (no garbled PO occurred), so that set confirms the checks as a whole hold on unseen invoices, not that this particular check generalizes.

## Results (full run, validation v3)

### Field accuracy

| Field | Digital PDF (87) | Scanned (33) | All |
|---|---:|---:|---:|
| Invoice number | 100.0% | 97.0% | 99.2% |
| Invoice date | 100.0% | 97.0% | 99.2% |
| Supplier | 100.0% | 97.0% | 99.2% |
| PO number | 100.0% | 93.9% | 98.3% |
| Line items (PO line, quantity, unit, amount all right) | 95.4% | 69.7% | 88.3% |
| Gross amount | 100.0% | 97.0% | 99.2% |
| Tax amount | 100.0% | 97.0% | 99.2% |
| Supplier tax ID | 96.6% | 93.9% | 95.8% |
| Bank account | 94.3% | 97.0% | 95.0% |

### Review routing

| | |
|---|---:|
| Invoices with every field correct | 98 / 120 (81.7%) |
| Invoices with a wrong critical field | 22 |
| ...sent to a person by validation | 22 |
| ...silent errors | **0** |
| Correctly read invoices sent to review anyway | 14 |
| Median / 95th percentile time per invoice (parse + model) | 28.5 s / 39.3 s |

### End to end: extraction, then matching

| | Perfect data | Extracted by AI |
|---|---:|---:|
| Defective invoices stopped before payment | 100.0% | **100.0%** |
| Defective invoices flagged for the right reason | 100.0% | **100.0%** |
| Clean invoices posted with no human touch | 100.0% | 79.5% |
| Clean invoices wrongly blocked | 0.0% | 0.0% |

Invoices routed to review are corrected by a person, so they enter matching with the right data. That is what the review step is for.

## What went wrong, and what changed

**Pilot (40 invoices), seven silent errors.** Each had a cause that became a check or a parsing fix:

| Cause | Fix |
|---|---|
| Granite confused columns in wide tables | Tables rewritten as labeled rows (`Row 1: Item: ... \| Quantity: 36 \| ...`) before the model sees them |
| Totals tables folded into one row | Two-column tables become `label: value` lines; totals rows emitted by label |
| OCR misread characters on scans when guessing the language | OCR restricted to English |
| Loosely parsed numbers let malformed values through | Strict number parsing; anything ambiguous is "not a number" and goes to review |
| Wrong totals passed when each value appeared somewhere on the page | Cross-check: lines must sum to the subtotal, and subtotal + tax must equal the total |
| A description fragment read as the PO line | PO line must be a 1–5 digit number |
| Labels copied into identifiers ("Tax ID: 94-...") | Identifier cleanup keeps the longest token with at least 4 digits |

**Full run, nine silent errors.** Two line-item errors, fixed in validation v2:

1. *Invoice 5105600031 (digital).* The item "Tapered roller bearing 30206" put a 5-digit part number on the line, and the model read 30206 as the PO line. It passed because 30206 is a 1–5 digit number that appears in the document. **Check added:** the line must exist on the referenced purchase order.
2. *Invoice 5105600024 (scanned).* OCR dropped the unit "M" from the first line, and the model returned an empty unit. **Check added:** a line without a unit of measure goes to review.

The first check also sends five correctly read invoices to review. Each carries a planted "line not on the PO" defect (line 990), so it was going to be blocked anyway.

The other seven were identifier errors, fixed in validation v3, and they were the more serious finding. On three invoices the model returned **no bank account**, although one was printed. The matching engine only compares the invoice's account with the supplier master record when the invoice has one, so **a failed read silently switched off the bank-change fraud check.** No invoice in this run carried a changed account, which is why the end-to-end result stayed at 100%, but the check failed open. Four more had a tax ID or account that does not appear in the document (a digit doubled, or a different number), which was only noted, never sent to review. **Checks added:** an identifier printed on the invoice but not read, or one read that is not on the page, now sends the invoice to a person.

The trade-off is visible in the end-to-end table: three more clean invoices go to a person (touchless 83.3% → 79.5%), and clean invoices wrongly blocked fall from 1.3% to 0%.

## Where it is weak

- **Scanned line items: 69.7%.** Most of the remaining errors are here: OCR merges or drops table cells. Validation catches them, so the cost is review volume on scanned invoices, not wrong payments. Better OCR or a vision-language model for scans is the obvious next step.
- **Over-cautious review: 14 correctly read invoices go to a person.** Some trip the line arithmetic because the model put the line total in the unit-price field. Others fail the totals cross-check because the model misread the subtotal while getting every line right.
- **Review volume.** About one invoice in five goes to a person (22 with a real error plus 14 read correctly but flagged). Every check errs toward review; tightening them is a pilot task, measured against the client's real invoices.
- **Synthetic layouts.** Five layouts are not a real supplier base. The pilot phase of the [roadmap](../05-roadmap.md) re-runs this evaluation on 200 of the client's own invoices.

## Reproduce

```bash
make pull-models        # granite3.3:8b and granite-embedding:278m in Ollama
make eval-extraction    # 120 invoices, seed 7; about an hour on the first run, seconds after
cd backend && uv run --extra extraction python -m app.evaluation.extraction --seed 8 --invoices 60 --errors   # held-out
cd backend && uv run --extra extraction python -m app.evaluation.extraction --seed 9 --invoices 60 --errors   # second held-out
```
