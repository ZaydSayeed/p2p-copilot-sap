# Solution Architecture

The copilot sits beside SAP S/4HANA, not inside it. It reads purchase orders, goods receipts, supplier invoices and suppliers through SAP's released OData APIs. It reads invoice PDFs as they arrive, works the blocked-invoice queue with the AP team, and records every decision. The SAP core is not modified anywhere (the client's "clean core" constraint).

## In the client's landscape

```mermaid
flowchart LR
    subgraph SAP["SAP S/4HANA (unchanged)"]
        PO[Purchase orders<br/>ME21N]
        GR[Goods receipts<br/>MIGO 101]
        INV[Supplier invoices<br/>MIRO · payment block R]
        BP[Business partners]
    end
    SUP[Supplier invoice PDFs<br/>email / portal] --> X
    subgraph COP["P2P Copilot (AWS, or SAP BTP)"]
        A[SAP adapter<br/>OData V2]
        X[Extraction<br/>Docling + Granite]
        M[Matching engine<br/>deterministic rules]
        AI[AI layer<br/>explainer · policy Q&A · data Q&A]
        API[FastAPI<br/>roles · audit log]
        UI[Fiori-style web app<br/>UI5 Web Components]
    end
    PO & GR & INV & BP -->|API_PURCHASEORDER_PROCESS_SRV<br/>API_MATERIAL_DOCUMENT_SRV<br/>API_SUPPLIERINVOICE_PROCESS_SRV<br/>API_BUSINESS_PARTNER| A
    A --> M
    X --> M
    M --> AI --> API --> UI
    UI -->|clerk or supervisor decides| API
    API -.->|release decision<br/>production phase| INV
    WX[IBM watsonx.ai<br/>Granite] --- X & AI
```

**Read path (built).** `app/sap/` calls the S/4HANA Cloud OData APIs. Against the SAP Business Accelerator Hub sandbox, authentication is an API key. Against a client system it is OAuth through a communication arrangement, and only the base URL and authentication change. The mappers apply SAP rules while translating. Only movement type 101 receipts that were not cancelled count as goods received. Invoice tax comes from the tax lines. OData quirks are handled: `/Date(...)/` timestamps, unpadded item numbers, and empty strings in place of null.

**Write path (designed, not built).** The SAP sandbox is read-only, so a release decision is recorded in the copilot's database and audit log but not written back. In production, a supervisor's release would call the Supplier Invoice API's release operation under a technical user with a narrow authorization role. The copilot's audit entry would carry the SAP document number, giving audit one trail across both systems.

## The pieces

| Component | What it does | Why it is built this way |
|---|---|---|
| **SAP adapter** (`app/sap/`) | OData V2 client and payload mappers | Released APIs only: survives S/4HANA upgrades, no custom ABAP |
| **Extraction** (`app/extraction/`) | Docling parses the PDF (Apple Vision OCR for scans); Granite fills a typed schema | Every extracted value is checked against the document text and by arithmetic. The model's confidence is never trusted. Anything that fails goes to a person |
| **Matching engine** (`app/matching/`) | Three-way match at line level, SAP tolerance keys PP / DQ / DW / BD, contract price, fuzzy duplicates, bank-detail changes | Deterministic code with 36 unit tests. **The model never does arithmetic or decides whether an invoice is paid** |
| **AI layer** (`app/ai/`) | Explains each block and recommends an action, answers policy questions with citations, answers data questions in SQL | Each use has a guard: allowed actions per exception type and ungrounded-number checks for the explainer; a similarity floor and citation check for policy Q&A; a SQL allow-list plus a database role that can only SELECT from five views for data Q&A |
| **API** (`app/api/`) | FastAPI with role checks, bank-detail masking, release authority from policy 5.2, append-only audit log | Separation of duties enforced on the server, never in the browser |
| **Web app** (`frontend/`) | Queue, three-way comparison, copilot, supplier scorecards, audit log, AI governance | SAP's UI5 Web Components (Fiori Horizon), so it looks native to SAP users |

## Deployment (AWS)

The full stack is Terraform in [`infra/`](../infra/README.md): CloudFront, S3, an Application Load Balancer, ECS Fargate, RDS PostgreSQL with pgvector, Cognito, Secrets Manager and CloudWatch. It deploys from GitHub Actions through OIDC, with no stored AWS keys. In outline:

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| CF[CloudFront] --> S3[(S3 web app)]
    CF -->|/api + secret header| ALB[ALB] --> ECS[Fargate API]
    B -->|sign in, PKCE| COG[Cognito]
    ECS --> RDS[(RDS PostgreSQL + pgvector)]
    ECS --> WX[watsonx.ai Granite]
    ECS --> CW[CloudWatch: logs, LLM metrics, alarms]
```

### The SAP BTP alternative

Some clients prefer AI workloads on SAP's own platform. The same container runs on SAP BTP's Kyma runtime (Kubernetes) unchanged. Policy embeddings can move to the **SAP HANA Cloud vector engine** with one setting, already built and tested ([sap-hana-cloud.md](sap-hana-cloud.md)). Sign-in would move from Cognito to SAP Cloud Identity Services, which needs only a different token verifier behind the same `current_user` dependency. The AWS path is the reference build here because it is fully automated end to end.

## Security and controls

| Concern | Control |
|---|---|
| Who can release a block | Policy 5.2 enforced in the API: clerks release up to $1,000 and never a fraud-risk block; supervisors release the rest. Refused attempts are logged |
| Sign-in | Cognito Hosted UI with authorization code + PKCE; the API verifies ID-token signature, issuer, audience, use and expiry. Header-based demo sign-in is refused when `APP_ENV=production` |
| Bank details | Masked except for supervisors and auditors |
| Model access to data | Data questions run as a database role that can only SELECT from five views, read-only, 5-second timeout, 200-row limit. The model's SQL is also parsed and allow-listed first |
| Secrets | Secrets Manager, injected at container start. The watsonx.ai key never enters Terraform state |
| Network | Database in private subnets; API reachable only through CloudFront; TLS to the database forced |
| Traceability | Every model call logged with model, prompt version, tokens, latency and whether its output passed validation. Every human decision is in an append-only audit log |

## Decisions worth explaining in an interview

1. **Rules decide, the model explains.** A tolerance check is arithmetic. Arithmetic in a model is a liability, and an auditor cannot sign off on it. The model's job is reading documents and writing explanations, where it saves time and a person checks the output.
2. **Validate outputs, don't trust confidence.** Language models are confidently wrong. Each extracted value must appear in the document text, and each line must add up. In the pilot this turned silent extraction errors into caught ones (see the [extraction evaluation](evaluation/extraction.md)).
3. **Small open model.** Granite runs on a laptop for development (3.3 8B) and costs about $20 a year on watsonx.ai (4 H Small) for this workload on watsonx.ai. A bigger model would not change the architecture, because the guards are what make it safe.
4. **pgvector first, HANA as an option.** One database is simpler to run. The vector store sits behind an interface, so a client standardized on BTP can switch it to HANA without code changes.
