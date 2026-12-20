# Process Maps: Current State vs Future State

Procure-to-pay in SAP S/4HANA, from purchase order to payment, with the SAP transaction for each step.

## Current state

```mermaid
flowchart LR
    A[Purchase requisition<br/>ME51N] --> B[Purchase order<br/>ME21N]
    B --> C[Goods receipt<br/>MIGO · mvt 101]
    C --> D[Supplier invoice arrives<br/>email / PDF]
    D --> E[Manual entry and matching<br/>MIRO]
    E --> F{Within tolerance?<br/>OMR6 keys}
    F -- yes --> G[Invoice posted<br/>ready for payment]
    F -- no --> H[Posted with payment block R]
    H --> I[Clerk investigates by hand<br/>ME23N · MB51 · MIR4 · contract · email]
    I --> J[Release / adjust / reject<br/>MRBR]
    J --> G
    G --> K[Payment run<br/>F110]
    K --> L[GR/IR clearing<br/>MR11]
```

**Pain points**
1. **Manual entry:** invoice PDFs are keyed in by hand in MIRO.
2. **Several screens:** the clerk opens 3–4 transactions plus email to understand one block.
3. **No contract check:** tolerances compare against the PO price, so a PO that was already off-contract goes through unnoticed.
4. **Duplicates:** SAP's duplicate check only catches exact matches, so re-keyed or reformatted invoice numbers slip through.
5. **No record of why:** the reason for a release lives in emails, not in the system.

## Future state (with P2P Copilot)

```mermaid
flowchart LR
    A[Purchase order<br/>ME21N] --> C[Goods receipt<br/>MIGO]
    C --> D[Invoice PDF arrives]
    D --> X[AI extraction<br/>Docling + IBM Granite]
    X --> M[Deterministic matching engine<br/>PO · GR · invoice · contract<br/>SAP tolerance keys]
    M --> F{Exceptions?}
    F -- none --> G[Touchless: post in S/4HANA<br/>via Supplier Invoice API]
    F -- yes --> W[Exception workbench<br/>variance + policy citation<br/>+ recommended action]
    W --> H{Clerk decision}
    H -- approve / release --> G
    H -- hold / credit memo --> S[Buyer or supplier follow-up]
    G --> K[Payment run<br/>F110]
    W -. every recommendation and decision .-> AU[(Audit log)]
```

**What changes**
| Step | Current | Future |
|---|---|---|
| Invoice capture | Manual keying | AI extraction, with low-confidence fields sent to review |
| Matching | MIRO tolerances against the PO price | PO + goods receipt + **contract price** + fuzzy duplicate check |
| Exception research | 3–4 SAP screens + email | One screen: variance worked out, policy cited, action suggested |
| Decision record | Email threads | Append-only audit log (AI output + human decision) |
| SAP footprint | — | No core change: standard S/4HANA APIs only |

## SAP reference

| Concept | SAP term |
|---|---|
| Logistics invoice verification | MIRO |
| Release blocked invoices | MRBR |
| Tolerance configuration | OMR6 (keys such as PP price variance, DQ quantity variance, DW quantity variance with no goods receipt, BD small differences) |
| Payment block reason | R = blocked by invoice verification; A = blocked for payment |
| Goods receipt | Movement type 101 |
| GR/IR clearing account | Reconciled with MR11 |
