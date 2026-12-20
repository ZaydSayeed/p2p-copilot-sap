# Frontend

React + TypeScript + Vite, built with **UI5 Web Components for React**, SAP's open-source implementation of the Fiori design system (Horizon theme, "72" typeface, semantic colors). An AP clerk who works in SAP Fiori should feel at home.

| Screen | What it is for |
|---|---|
| Overview | Touchless rate, blocked invoices, amount at risk, fraud-risk payments stopped, AI usage |
| Exceptions queue | Blocked invoices, most severe first, filtered by status and severity |
| Invoice | The three-way match (PO / goods receipt / invoice per line, variances highlighted), supplier master data check, the copilot's recommendation, history, and release / reject with a required reason |
| Copilot | Ask the policy (answers cite policy sections, or decline) and ask the data (read-only SQL, shown with every answer) |
| Supplier scorecards | Clean-invoice rate, pricing issues and fraud flags per supplier |
| Audit log | Every block, release, rejection and AI recommendation |

Until Cognito sign-in is added, the avatar menu switches between demo roles (AP clerk, AP supervisor, procurement manager, auditor). The server enforces each role's permissions, for example the $1,000 clerk release limit and bank-account masking.

```bash
npm install
npm run dev        # http://localhost:5173, proxies /api to the API on :8000 (make run)
npm run build      # production build in dist/
```
