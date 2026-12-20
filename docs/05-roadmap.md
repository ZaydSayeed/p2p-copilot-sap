# Implementation Roadmap

A 19-week path from discovery to the second wave of plants, with stage gates where the client can stop. The order follows the business case: prove the uncertain value first, then build, then roll out.

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    axisFormat  Wk %W
    section Discover
    Value sizing on a year of history     :d1, 2027-01-04, 3w
    Gate 1 go / no-go                     :milestone, after d1, 0d
    section Build
    SAP connectivity and data             :b1, after d1, 3w
    Copilot configured to Ridgeline rules :b2, after d1, 6w
    Security, roles, audit sign-off       :b3, after b1, 3w
    section Pilot
    Pilot at one plant (shadow, then live):p1, after b2, 4w
    Gate 2 rollout decision               :milestone, after p1, 0d
    section Roll out
    Remaining three plants                :r1, after p1, 4w
    Hypercare and handover                :r2, after r1, 2w
```

## Phase 1. Discover and size the value (weeks 1–3)

The business case rests on two lines nobody at Ridgeline has measured: how many invoices are billed above contract, and how many erroneous payments get through. Measure both before building anything.

- Extract a year of posted invoices, POs, goods receipts, outline agreements and info records through the SAP APIs. A read-only communication user is enough.
- Run the matching engine over the history, **in analysis only**. Count off-contract lines, fuzzy duplicates that were paid, and bank-detail changes near payment.
- Run a one-week time study with three clerks on blocked invoices.
- Collect the tolerance keys (OMR6), payment terms and the release policy as configured, not as remembered.

**Gate 1:** update [`03-roi-model.xlsx`](03-roi-model.xlsx) with measured values. Proceed only if the conservative case pays back within three years. If contract leakage proves real but handling time is low, re-scope to a contract-and-duplicate checker with a lighter interface.

## Phase 2. Build and configure (weeks 4–9)

| Workstream | Work | SAP-specific concerns |
|---|---|---|
| Connectivity | Communication arrangements for the four APIs; OAuth client; network path from the cloud to S/4HANA | Communication scenarios SAP_COM_0053 (purchase orders), SAP_COM_0057 (supplier invoices) and related ones, set up by Basis. Verify the exact scenario IDs for the client's release. No transports are needed because nothing changes in the SAP core |
| Rules | Load Ridgeline's tolerance keys, release limits, payment terms; map contract prices from outline agreements (ME31K) and info records | Contract price lives in different places for different suppliers; agree the source of truth with procurement |
| Master data | Fix what the copilot would flag on day one: missing tax IDs, duplicate suppliers, stale bank details | Clean-up runs in SAP through the normal maintenance apps (Manage Business Partner), not in the copilot |
| Documents | Connect the invoice inbox or supplier portal; tune extraction on 200 real Ridgeline invoices across the top suppliers | Ridgeline's own layouts replace the synthetic ones; re-run the [extraction evaluation](evaluation/extraction.md) on them |
| Policy | Load Ridgeline's actual AP and procurement policy into the copilot; rebuild the golden Q&A set from it | Policy owner signs off the answers to the golden set |
| Security | Cognito (or the client's identity provider) groups mapped to AP roles; penetration test; audit review of the log | SAP authorizations for the technical user: display only in phases 1–3, plus release in phase 4 |

## Phase 3. Pilot at one plant (weeks 10–13)

- **Weeks 10–11, shadow mode.** The copilot works every blocked invoice in parallel with the clerks, who keep working in MRBR as today. Compare the copilot's recommendation with the clerk's decision on every invoice, and review every disagreement with the AP supervisor.
- **Weeks 12–13, live.** Clerks work the queue in the copilot. Releases are still keyed in SAP by the clerk, so nothing is written back automatically yet.

**Gate 2 criteria:**

| Measure | Threshold |
|---|---|
| Recommendation agrees with the clerk's final decision | ≥ 90% of blocked invoices, every disagreement reviewed |
| Silent extraction errors (a wrong value that passed validation) | 0 on the pilot sample |
| Handling time per exception | At or below the business-case assumption |
| Clerk satisfaction | Majority would not go back |
| Audit | Internal audit accepts the decision log as evidence |

## Phase 4. Roll out and hand over (weeks 14–19)

- Remaining three plants, one week apart.
- Turn on write-back of release decisions to SAP for supervisors only, behind a feature flag. Every release carries the SAP document number into the audit log.
- Hypercare for two weeks, then handover to the client's application support team with runbooks: model and prompt version changes, re-indexing the policy, rotating keys, and reading the AI governance page.

## Who does what (RACI)

| Activity | AP supervisor | AP clerks | Procurement lead | Controller | Internal audit | SAP Basis / IT | Delivery team |
|---|---|---|---|---|---|---|---|
| Value sizing (phase 1) | C | C | C | **A** | I | C | R |
| Tolerance and release rules | **A** | C | C | C | C | I | R |
| Contract price source | I | I | **A** | I | I | C | R |
| SAP connectivity and authorizations | I | I | I | I | C | **A** | R |
| Policy content and golden Q&A | C | C | C | **A** | C | I | R |
| Pilot decisions and disagreement review | **A** | R | C | I | I | I | R |
| Audit acceptance of the decision log | I | I | I | C | **A** | I | R |
| Go-live and write-back approval | C | I | I | **A** | C | C | R |

R responsible · A accountable · C consulted · I informed

## Change management

- **Name what changes for clerks:** they stop opening four SAP screens per block, and they keep the decision. Lead with that. The copilot does not approve invoices, and the demo shows a clerk being refused when they try to release a fraud-risk block.
- **Supervisors get new evidence, not new work.** Refused release attempts and every AI recommendation are in the audit log; the AI governance page shows whether the model is behaving.
- **Train on disagreements.** The pilot's shadow-mode disagreements become the training material: real Ridgeline invoices where the copilot and a clerk differed, and who was right.
- **Procurement gets a new report:** off-contract billing by supplier, from the supplier scorecards. That makes them allies of the rollout.

## KPIs after go-live

| KPI | Baseline (measure in phase 1) | Target at 6 months |
|---|---|---|
| Minutes per blocked invoice | ~15 (brief) | ≤ 6 |
| Days an invoice stays blocked | measure | halve |
| Duplicate or erroneous payments | measure (APQC median 1.5%) | ≤ 0.8% (APQC top performers) |
| Early-payment discounts captured | measure | +50% of those missed today |
| Off-contract billing recovered | measured in phase 1 | 60% of identified |
| AI explanations passing validation | — | ≥ 95% (CloudWatch alarm at 80%) |
| Decisions with a logged reason | partial (emails) | 100% |
