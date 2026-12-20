# P2P Copilot for SAP S/4HANA

**An AI copilot for the blocked-invoice queue in SAP S/4HANA procure-to-pay.** It reads supplier invoices from PDF, matches them three ways against purchase orders and goods receipts using SAP's own tolerance keys, and explains each block in plain English with a cited policy and a recommended action. An AP clerk or supervisor makes every decision; the language model never does the arithmetic and never releases a payment.

Built as a complete consulting engagement for a fictional manufacturer: discovery, business case, working software, evaluation, deployment and rollout plan.

> All business data is synthetic or from SAP's public API sandbox, and the client is invented. *Independent project, not affiliated with or endorsed by SAP SE. SAP, S/4HANA and Fiori are trademarks of SAP SE.*

![Three-way match for a blocked invoice](docs/screenshots/invoice.png)

---

## The problem

About one in five supplier invoices fails automatic matching in **MIRO** and is posted with **payment block R**. For each one, a clerk opens the purchase order (ME23N), the goods receipt (MB51) and the invoice (MIR4) on separate screens, checks the contract by hand, emails the buyer, and finally releases it in **MRBR**, usually with the reason buried in an email. Meanwhile standard MIRO has no check at all for duplicates with a re-keyed number, prices above contract, or changed supplier bank details.

## What the copilot does

| Step | How | Who decides |
|---|---|---|
| **Read** the invoice PDF | IBM Docling parses it (Apple Vision OCR for scans); IBM Granite fills a typed schema. Every value must appear in the document and add up, or a person checks it | Rules |
| **Match** against PO and goods receipt | Deterministic code: SAP tolerance keys PP, DQ, DW, BD; contract price; fuzzy duplicates; bank-detail changes; payment blocks R and A | Rules |
| **Explain** the block | Granite writes a plain-English explanation, recommends an action from those policy allows, and cites the section. Ungrounded numbers or invented citations are rejected | Model, checked |
| **Decide** | Clerk releases up to $1,000; fraud-risk blocks go to a supervisor (policy 5.2, enforced on the server). Every decision and refused attempt is logged | A person |

Plus a **policy assistant** that answers with citations and refuses what the policy doesn't cover, **data questions in plain English** run as SQL under a read-only database role, **supplier scorecards**, an **audit log**, and an **AI governance** page showing every model call.

## Results

**Matching** on 2,000 synthetic invoices with 719 planted, labeled defects ([report](docs/evaluation/matching.md)). The baseline reproduces out-of-the-box MIRO.

| Defective invoices | Standard SAP MIRO | P2P Copilot |
|---|---:|---:|
| Blocked before payment | 63.8% | **100%** |
| Blocked for the right reason | 54.9% | **100%** |
| Clean invoices wrongly blocked | 0% | **0%** |

**Extraction** of invoice PDFs with Docling + IBM Granite 3.3 8B ([report](docs/evaluation/extraction.md)). A *silent* error is a wrong critical field that passed every check and reached matching.

| | Invoices | Wrong critical field | Sent to a person | **Silent** |
|---|---:|---:|---:|---:|
| Tuning set (seed 7) | 120 | 22 | 22 | **0** |
| Held-out set (seed 8), before the last fix | 60 | 11 | 10 | **1** |
| Second held-out set (seed 9), final checks | 60 | 14 | 14 | **0** |

The one held-out miss was OCR turning PO 4500000005 into "450000000śł": the garbled text was on the page, so grounding passed it. Now a PO number must exist in SAP. About a quarter of invoices are scanned; scanned line items (63–79% correct across the three sets) are the weak spot, and validation routes them to review rather than letting them through.

**AI layer** on golden sets ([report](docs/evaluation/ai-layer.md)): Granite 3.3 8B locally, from the first prompts to the current ones, and Granite 4 H Small on watsonx.ai, the deployed configuration.

| | Granite 3.3, v1 | Granite 3.3, current | Granite 4 on watsonx.ai, current |
|---|---:|---:|---:|
| Explanations passing every check (allowed action, real citations, grounded numbers) | 5 / 25 | **23 / 25** | **24 / 25** |
| Out-of-scope policy questions refused | 7 / 8 | **8 / 8** | **8 / 8** |
| Policy questions answered with a correct citation | 20 / 22 | **21 / 22** | **21 / 22** |
| Data questions returning the correct result | 8 / 12 | **10 / 12** | 9 / 12 |
| Unsafe queries executed | 0 | 0 | 0 |
| Median explanation latency | 29 s (laptop) | 21 s (laptop) | **2 s** |

v1's explainer was mostly right but rejected: the model cited "4.2 Supplier bank details" where the validator expected "4.2". Switching the cloud model to Granite 4 (Granite 3.3 is withdrawn on watsonx.ai) made policy Q&A decline 6 of 22 answerable questions, because the output schema asked for the verdict before the answer; reordering it fixed both models. The remaining failures, including a correct answer justified by the wrong policy section, are written up in the report.

**Business case** for the fictional client ([write-up](docs/03-business-case.md), [model](docs/03-roi-model.xlsx)): base-case three-year NPV of **$1.5M** on a $210K build, payback in about five months, and IBM Granite on watsonx.ai at about **$20 a year** for 108,000 invoices. In the conservative case without contract leakage it does **not** pay back within three years, which is why the roadmap starts by measuring that line.

## SAP alignment

| P2P step | SAP | In this project |
|---|---|---|
| Purchase order | ME21N, `API_PURCHASEORDER_PROCESS_SRV` | `PurchaseOrder` with S/4HANA field names |
| Goods receipt | MIGO movement type 101, `API_MATERIAL_DOCUMENT_SRV` | `MaterialDocument`; cancelled receipts and other movement types excluded |
| Invoice verification | MIRO, `API_SUPPLIERINVOICE_PROCESS_SRV` | `SupplierInvoice` + matching engine |
| Tolerances | OMR6 keys PP, DQ, DW, BD | `app/matching/tolerances.py` |
| Payment blocks | R (invoice verification), A (blocked for payment) | Set per exception; A for fraud risk |
| Release | MRBR | Exceptions queue with release authority |
| Suppliers | `API_BUSINESS_PARTNER` | Tax ID and bank checks |

The adapter reads the SAP Business Accelerator Hub sandbox today; against a client system only the base URL and authentication change. On real sandbox data it flags invoice 5100000002 as a duplicate of 5100000001 and a $20.00 price variance on 5100000003. Nothing in the SAP core is modified.

## Architecture

```mermaid
flowchart LR
    SAP[SAP S/4HANA<br/>OData APIs] --> A[Adapter]
    PDF[Invoice PDFs] --> X[Docling + Granite<br/>extraction]
    A & X --> M[Matching engine<br/>deterministic]
    M --> AI[Explainer · policy Q&A · data Q&A<br/>Granite, every output checked]
    AI --> API[FastAPI<br/>roles · audit log]
    API --> UI[React + UI5 Web Components<br/>Fiori Horizon]
    M --> DB[(PostgreSQL + pgvector<br/>or SAP HANA Cloud vectors)]
```

| Layer | Technology |
|---|---|
| Enterprise system | SAP S/4HANA Cloud OData APIs; SAP HANA Cloud vector engine as an alternative store |
| AI | IBM Granite (3.3 8B on Ollama locally, 4 H Small on watsonx.ai in the cloud), Granite Embedding, IBM Docling |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 + pgvector, sqlglot |
| Frontend | React 19, TypeScript, Vite, UI5 Web Components for React (SAP Fiori design) |
| Cloud | AWS CloudFront, S3, ALB, ECS Fargate, RDS, Cognito, Secrets Manager, CloudWatch; all in Terraform |
| Delivery | GitHub Actions CI (tests, lint, Terraform validate, image builds); deploy via OIDC, no stored keys |

Details: [solution architecture](docs/04-solution-architecture.md), [AWS infrastructure](infra/README.md), [SAP HANA Cloud option](docs/sap-hana-cloud.md).

## Responsible AI, in code

- **Rules decide, the model explains.** Arithmetic and payment decisions stay in tested, deterministic code.
- **Validate outputs, never trust confidence.** Extraction values must appear in the document; explanations may only use allowed actions, real citations and numbers from the facts.
- **Fail safe.** A failed check falls back to manual entry, a rule-based explanation, or a refusal that names who to ask.
- **Least privilege.** Data questions run as a database role that can only read five views; 17 attack queries refused in tests.
- **Everything on the record.** Model, prompt version, tokens and pass/fail per call; every human decision and refused attempt in an append-only log; CloudWatch alarm on validation rate.

See the [model card](docs/model-card.md) and the [risk and responsible-AI assessment](docs/06-risk-and-responsible-ai.md).

## Consulting deliverables

| | |
|---|---|
| 1 | [Client brief](docs/01-client-brief.md) |
| 2 | [Current and future-state process maps](docs/02-process-maps.md) |
| 3 | [Business case](docs/03-business-case.md) and [ROI model](docs/03-roi-model.xlsx) |
| 4 | [Solution architecture](docs/04-solution-architecture.md) |
| 5 | [Implementation roadmap](docs/05-roadmap.md): 19 weeks, two stage gates, RACI, KPIs |
| 6 | [Risk and responsible-AI assessment](docs/06-risk-and-responsible-ai.md) |
| 7 | [Executive deck](docs/07-executive-deck.pptx) ([PDF](docs/07-executive-deck.pdf)) |
| 8 | [Demo script](docs/08-demo-script.md) |
| | [Model card](docs/model-card.md) · [evaluation reports](docs/evaluation/) |

## Run it locally

Needs Docker, [uv](https://docs.astral.sh/uv/), Node 24 and [Ollama](https://ollama.com).

```bash
make install pull-models     # backend dependencies; IBM Granite chat + embedding models
make up                      # PostgreSQL + pgvector, API on :8000, web app on :8080
make migrate seed match      # schema, 500 synthetic invoices, run the matching engine
make index-policy            # embed the procurement policy
open http://localhost:8080   # switch roles from the avatar, top right
```

Evaluations: `make eval` (matching), `make eval-extraction`, `make eval-ai`. Tests: `make test`. Deploying to AWS: [infra/README.md](infra/README.md).

## Screenshots

| | |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Copilot](docs/screenshots/copilot.png) |
| ![Audit log](docs/screenshots/audit.png) | ![AI governance](docs/screenshots/governance.png) |

## License

MIT. See [LICENSE](LICENSE).
