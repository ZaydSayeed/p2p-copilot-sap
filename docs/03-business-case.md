# Business Case and ROI

> **Fictional client.** Ridgeline Components and its volumes are invented. The benchmarks are real and cited. The model is [`03-roi-model.xlsx`](03-roi-model.xlsx), built by `scripts/build_roi_model.py`. Every result in it is a live formula over an Assumptions sheet, so a client can replace any input with their own figure.

## The answer first

**In the base case the copilot returns about $1.5M over three years on a $210K investment, and pays back in about five months.** The total depends on one uncertain line, contract overbilling. Without it, the base case still returns $434K and pays back in about 15 months. In the conservative case without that line, the project **does not pay back within three years.**

That last result is the most useful thing in the model. It says what discovery has to establish before anyone signs a statement of work: the handling-time saving alone does not justify the build for a 12-clerk team. The case stands or falls on stopping erroneous payments, and on whether invoices are being billed above contract price.

| | Conservative | Base | Upside |
|---|---:|---:|---:|
| Annual benefit, excluding contract leakage | $93K | $361K | $927K |
| Annual benefit, total | $309K | $879K | $1.83M |
| One-time cost | $260K | $210K | $175K |
| Running cost per year | $62K | $49K | $41K |
| of which IBM watsonx.ai model usage | $20 | $20 | $20 |
| 3-year NPV at 10%, total | $165K | $1.53M | $3.87M |
| 3-year NPV, excluding contract leakage | **($240K)** | $434K | $1.82M |
| Payback, total | 34 months | 5 months | 2 months |
| Payback, excluding contract leakage | beyond 3 years | 15 months | 3 months |

## Where the value comes from

Ridgeline posts about **108,000 PO invoices a year**, and about **21,600** of them (20%) are blocked in MIRO. That rate sits close to the 22% industry average, against 9% for best-in-class teams (Ardent Partners, 2025).

| Lever | Confidence | Base, per year | Logic |
|---|---|---:|---|
| Handling effort | High | $75K | 21,600 blocks × 9 minutes saved = 3,240 clerk hours (1.8 FTE), at BLS median wage × 1.3 loaded × 75% realized |
| Erroneous payments avoided | Medium | $243K | 1.5% of payments are duplicate or erroneous (APQC median). The copilot newly stops 30% of them before payment. Half the invoice value is at stake, and 75% would have been recovered anyway |
| Early-payment discounts | Medium | $43K | 10% of blocked invoices carry 2/10 net 30 terms, half miss the window today, and faster resolution saves half of those |
| Contract overbilling recovered | **Low** | $518K | 0.2% of $432M spend billed above contract, 60% caught. Standard MIRO never checks the contract |

**Handling effort is the line to lead with**, because the client can verify it in a week with a time study. **Erroneous payments** has a solid benchmark behind the rate. The share the copilot stops is anchored in this project's own evaluation: on 2,000 labeled invoices, standard MIRO blocked 63.8% of defective invoices and the copilot blocked 100% ([matching evaluation](evaluation/matching.md)). The model claims only 20–40% of that gap, because real errors are messier than planted ones.

**Contract leakage** is shown apart from the rest because it is both the largest line and the least certain. The way to size it is cheap: run the matching engine over a year of Ridgeline's posted invoices and count the off-contract lines. That is the first discovery task in the [roadmap](05-roadmap.md).

## What it costs

- **One-time: $210K** (base). A 12–16 week build with three to four people, plus $30K for training and change management.
- **Running: $49K a year** (base). AWS hosting at about $1,100 a month in production, and support at 20% of the build cost.
- **The AI itself costs almost nothing.** Reading every invoice (about 1,100 tokens, measured) and explaining every exception (about 1,800) comes to about 158 million tokens a year. At about $0.13 per million tokens for Granite 4 H Small on watsonx.ai ($0.06 input, $0.27 output, blended at the measured split), that is **about $20 a year.** Model cost is not a reason to hesitate; accuracy and controls are.

## What would change the answer

| If discovery finds... | Then... |
|---|---|
| Handling takes 25 minutes, not 15 | The labor line roughly doubles (+$83K a year in the base case); the conservative case still needs the leakage line to pay back |
| Fewer than 1% of payments are erroneous | Erroneous payments shrinks to about $160K; base still pays back within two years |
| No off-contract billing in a year of history | Drop the line: base case NPV is $434K, payback 15 months |
| Block rate already near 9% | Every effort-driven line falls by half or more; re-scope to duplicate and contract checks only |

## Sources

| Figure | Source |
|---|---|
| Exception rate 22% average, 9% best-in-class; invoice cost $2.78 best-in-class vs $10.89–12.88 others; cycle time 3.1 vs ~9–11 days | Ardent Partners, *AP Metrics That Matter in 2025* and *State of ePayables 2025*, as reported by [Corpay](https://www.corpay.com/resources/blog/ap-team-productivity-benchmarks), [Tipalti](https://tipalti.com/resources/learn/cost-per-invoice/), [WEX](https://www.wexinc.com/resources/blog/what-does-it-cost-to-process-an-invoice-ap-benchmarks-every-finance-team-should-know/) and [Ardent's Payables Place](https://payablesplace.ardentpartners.com/2026/01/state-of-epayables-part-nine-ap-benchmarks-and-best-in-class-performance/) |
| Duplicate or erroneous payments: 0.8% top performers, 1.5% median, 2.0% bottom (share of payments) | [APQC Open Standards Benchmarking](https://www.apqc.org/resource-library/resource-listing/percentage-duplicate-disbursements-processed); [CFO.com Metric of the Month](https://www.cfo.com/news/metric-of-the-month-detect-and-prevent-duplicate-or-erroneous-payments/) |
| AP clerk median pay $49,210 / $23.66 an hour (2024) | [US BLS Occupational Outlook Handbook](https://www.bls.gov/ooh/office-and-administrative-support/bookkeeping-accounting-and-auditing-clerks.htm) |
| Granite 4 H Small: $0.0636 input / $0.265 output per million tokens on watsonx.ai | [IBM watsonx.ai pricing](https://www.ibm.com/watsonx/pricing); confirm before budgeting |
| Tokens per invoice: 721 prompt + 381 completion | Measured in this project's extraction evaluation |

The benchmark figures above were taken from summaries of the original reports, which are partly paywalled. Before using them with a client, check each one against the source report.
