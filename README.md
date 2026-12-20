# P2P Copilot for SAP S/4HANA

**An AI copilot for the procure-to-pay (P2P) process in SAP S/4HANA.** It runs three-way matching across purchase orders, goods receipts, and supplier invoices. It flags exceptions using SAP invoice-verification logic (tolerance keys and payment blocks), explains each one in plain English with a recommended action, and answers procurement policy questions with cited sources. An AP clerk approves every action. The AI never posts a payment.

> Built as an end-to-end consulting-style engagement for a fictional mid-size manufacturer: discovery, business case, solution, evaluation, and rollout plan. All business data is synthetic or comes from SAP's public API sandbox.
>
> *Independent project. Not affiliated with or endorsed by SAP SE. SAP, S/4HANA, and Fiori are trademarks of SAP SE.*

---

## The business problem

In a typical SAP landscape, a large share of supplier invoices fail automatic matching in **MIRO** (logistics invoice verification) and land with a **payment block**. AP clerks then work through each block by hand. They compare the PO, the goods receipt and the invoice across several transactions, look up contract prices, and chase buyers and suppliers. That manual work slows payment, misses early-payment discounts, and lets overbilling and duplicate invoices slip through.

**This copilot puts each blocked invoice into one screen** with the variance already calculated, the relevant policy cited, and a recommended action ready for a human to approve.

## How it works

```
SAP S/4HANA (OData APIs) ─┐
Synthetic P2P generator ──┼─> Ingestion ─> PostgreSQL (SAP-shaped schema + pgvector)
Invoice PDFs ─> Docling + IBM Granite extraction ─┘           │
                                         Matching engine (deterministic, SAP tolerance keys)
                                                              │
                   AI layer: exception explainer · policy RAG with citations · guarded NL analytics
                                                              │
                 FastAPI (roles, append-only audit log) ─> React + UI5 Web Components (Fiori design)
```

**Design principle:** *the language model never does the math and never makes the payment decision.* Matching, tolerances and variance amounts come from deterministic, unit-tested code. The model reads documents, explains results, and retrieves policy, and every output is logged and reviewed by a person.

## SAP alignment

| P2P step | SAP transaction | Where it lives in this project |
|---|---|---|
| Purchase order | ME21N | `PurchaseOrder` / `PurchaseOrderItem` (S/4HANA API field names) |
| Goods receipt | MIGO (movement type 101) | `MaterialDocument` |
| Invoice verification | MIRO | `SupplierInvoice` + matching engine |
| Tolerance checks | OMR6 (tolerance keys PP, DQ, DW, BD) | `matching/tolerances` |
| Release blocked invoices | MRBR | Exceptions queue: approve / hold / release |
| GR/IR clearing | MR11 | Reconciliation view (planned) |

## Tech stack

| Layer | Technology |
|---|---|
| Enterprise system | SAP S/4HANA Cloud APIs (SAP Business Accelerator Hub sandbox), SAP-faithful data model |
| AI | IBM Granite models (watsonx.ai in the cloud, Ollama locally), IBM Docling, RAG on pgvector |
| Backend | Python 3.12, FastAPI, SQLAlchemy, PostgreSQL 16 |
| Frontend | React, TypeScript, Vite, UI5 Web Components for React (SAP Fiori design) |
| Cloud | AWS ECS Fargate, RDS, S3, CloudFront, Cognito, Secrets Manager, CloudWatch |
| DevOps | Docker, Terraform, GitHub Actions |

## Results so far

Measured on 2,000 synthetic invoices with planted, labeled exceptions ([full report](docs/evaluation/matching.md)). The baseline reproduces out-of-the-box SAP MIRO.

| Defective invoices | Standard SAP MIRO | P2P Copilot |
|---|---:|---:|
| Blocked before payment (any reason) | 64% | **100%** |
| Blocked for the right reason | 55% | **100%** |
| Clean invoices wrongly blocked | 0% | **0%** |

What standard MIRO lets through: purchase orders raised above the contract price, duplicates with a reformatted reference number, changed supplier bank details, invoices without a tax ID, and invoices dated before their PO.

On **real SAP S/4HANA sandbox data**, the engine flags invoice 5100000002 as a duplicate of 5100000001 and a $20.00 price variance on invoice 5100000003.

> The copilot's 100% here checks that the rules are implemented consistently; the generator and engine share the same business rules. Phase 3 tests accuracy harder, with invoices read from PDFs by the AI extraction pipeline.

## Consulting deliverables

Everything a client engagement would produce lives in [`docs/`](docs/):

1. [Client brief](docs/01-client-brief.md)
2. [Current-state vs future-state process maps](docs/02-process-maps.md)
3. Business case + ROI model *(in progress)*
4. Solution architecture *(in progress)*
5. Implementation roadmap *(in progress)*
6. Risk + responsible-AI assessment *(in progress)*

## Run it locally

```bash
make install   # backend dependencies (uv)
make test      # run the test suite
make up        # Postgres + pgvector, Ollama (Granite), and the API via Docker Compose
make migrate   # create the SAP-shaped schema
make seed      # load 500 synthetic invoices with planted exceptions
make match     # run the matching engine: post or block each invoice
make eval      # score the engine vs ground truth and vs standard SAP
```

## Project status

| Phase | Status |
|---|---|
| 0. Kickoff + discovery | done |
| 1. Data foundation (SAP schema, synthetic data, SAP API adapter) | done |
| 2. Matching engine (SAP tolerance keys) | done |
| 3. Invoice extraction (Docling + Granite) | planned |
| 4. AI layer (explainer, policy RAG, NL analytics) | planned |
| 5. Frontend (Fiori design) | planned |
| 6. Governance (roles, audit, masking) | planned |
| 7. AWS deployment (Terraform, CI/CD) | planned |
| 8. SAP HANA Cloud backend (stretch) | planned |
| 9. Evaluation report + deliverables | planned |

## License

MIT. See [LICENSE](LICENSE).
