# Client Brief: Procure-to-Pay Exception Management

> **Fictional engagement.** The client, figures, and interviews below are invented for this portfolio project. Assumptions marked *(A)* are placeholders to be replaced with cited industry benchmarks in the business case.

## Client profile

| | |
|---|---|
| **Client** | Ridgeline Components Co. *(fictional)*, a mid-size industrial parts manufacturer |
| **Footprint** | 4 plants, 1 shared-services AP team, about 1,800 active suppliers |
| **ERP** | SAP S/4HANA (MM for purchasing, FI for accounts payable) |
| **Invoice volume** | About 9,000 supplier invoices per month *(A)* |
| **AP team** | 12 full-time AP clerks, 2 AP supervisors *(A)* |

## Problem statement

About one in five supplier invoices fails automatic matching in **MIRO** and is posted with a **payment block** *(A)*. Each blocked invoice goes into a manual queue (MRBR), where a clerk has to:

1. Open the PO (ME23N), the goods receipt (MIGO / MB51), and the invoice (MIR4) on separate screens.
2. Work out the variance by hand: price, quantity, missing receipt, or a duplicate.
3. Look up the supplier contract and procurement policy to decide what to do.
4. Email the buyer or supplier and wait for an answer.
5. Release, adjust, or reject the invoice and document why.

### Symptoms reported in discovery interviews *(fictional)*
- **AP supervisor:** "Half my team's day goes to blocked invoices, and most of them are small price differences we end up releasing anyway."
- **Controller:** "We're missing early-payment discounts because blocked invoices sit for days."
- **Procurement lead:** "Suppliers bill above contract price and we don't always catch it. Nobody checks the contract during invoice verification."
- **Internal audit:** "We found two duplicate payments last year. We need to know why each release decision was made."

## Engagement objectives

| # | Objective | Success metric |
|---|---|---|
| 1 | Cut manual effort on blocked invoices | Average handling time per exception, from about 15 min to under 5 min *(A)* |
| 2 | Catch overbilling and duplicates before payment | Recall at least 95% on known exception types (measured on labeled data) |
| 3 | Pay on time and capture discounts | Days an invoice sits blocked; discount capture rate |
| 4 | Make every decision auditable | 100% of AI recommendations and human decisions logged |
| 5 | Fit the existing SAP landscape | No change to the SAP core: integrates via standard S/4HANA APIs |

## Scope

**In scope:** PO-based supplier invoices, two-way and three-way matching, tolerance-based exceptions, duplicate detection, contract price compliance, invoice PDF extraction, a policy Q&A assistant, and an exception workbench for AP clerks.

**Out of scope (phase 1):** non-PO invoices, travel and expense, supplier onboarding, automated payment posting. The AI recommends and a person decides.

## Stakeholders

| Role | Interest |
|---|---|
| AP clerks | Faster, clearer exception handling |
| AP supervisor | Throughput, backlog, team workload |
| Procurement / buyers | Contract compliance, fewer supplier disputes |
| Controller / CFO | Working capital, discount capture, overpayment risk |
| Internal audit | Traceable decisions, separation of duties |
| SAP basis / IT | Security, no core modifications, supportability |

## Constraints and principles

- **Clean core:** no modifications to SAP. Integrate through released S/4HANA APIs.
- **Human in the loop:** the AI never posts or releases a payment by itself.
- **Explainable:** every flag shows the calculation and cites the policy it relies on.
- **Data protection:** supplier bank details are masked by role, and all access is logged.
