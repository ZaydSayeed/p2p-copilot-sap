# Demo Video Script (about 4 minutes)

For a screen recording of the running app, with voice-over. The audience is a consulting manager or a client's finance lead, not an engineer, so it shows the business flow first and the engineering last. Times are targets.

## Before recording

```bash
make up            # Postgres, API (:8000), web app (:8080); Ollama runs natively with Granite pulled
make migrate seed match index-policy
```

- Browser at 1440 × 900, zoom 100%, one tab, bookmarks bar hidden, notifications off.
- Pick the invoices in advance from the queue. You need a **duplicate** (fraud-risk block A) and a **small price variance under $1,000**. Ask the explainer once on each before recording: the first Granite call after start-up loads the model and takes longer.
- Role switcher (top right) starts as **AP clerk**.

## Script

| Time | Screen | Say |
|---|---|---|
| 0:00 | Overview | "Ridgeline Components runs SAP S/4HANA. One in five supplier invoices fails matching in MIRO and gets a payment block. Each one costs a clerk about fifteen minutes across four SAP screens. This copilot cuts that to a few minutes, without ever letting a model decide a payment." |
| 0:20 | Overview: KPI cards | "This is the AP team's morning: invoices blocked, dollars at risk, and what share went straight through. Everything here comes from deterministic matching using SAP's own tolerance keys: PP for price, DQ for quantity, and so on." |
| 0:40 | Exceptions queue | "The queue of blocked invoices, filtered to what needs action. Notice the exception kinds standard SAP doesn't have a key for: a duplicate with a re-keyed number, a price above contract, changed bank details." |
| 0:55 | Open the price-variance invoice | "One screen instead of four. Purchase order, goods receipt and invoice side by side, line by line. The variance is already calculated: here's the price difference and whether it's inside tolerance. No model did this arithmetic." |
| 1:25 | Click **Explain and recommend** | "Now IBM Granite explains it in plain English, recommends one of the actions policy allows for this exception, and cites the policy section. Before I see this, the system checked that every number in it appears in the invoice data, and that every citation is a real section it was given. If any check fails, I get a rule-based explanation instead, and it says so." |
| 2:00 | Release with a note | "I'm a clerk, and it's under a thousand dollars, so policy 5.2 lets me release it. The note is required." |
| 2:15 | Open the duplicate; try **Release** | "Now the duplicate. Watch what happens when I try to release it as a clerk." *(refused)* "Fraud-risk blocks go to a supervisor. That's enforced on the server, not hidden in the browser." |
| 2:35 | Audit log, filter *release_denied* | "And the attempt is on the record. Audit sees who tried what, when, and why it was refused, alongside every AI recommendation and every decision." |
| 2:50 | Copilot, policy mode: *"Who can release a blocked invoice with $2,500 at risk?"* | "Clerks can ask the policy directly. The answer cites section 5.2." Then ask *"What will the weather be tomorrow?"* "And when the policy doesn't cover something, it says so and tells you who to ask, instead of guessing." |
| 3:15 | Copilot, data mode: *"Which supplier has the highest total amount at risk?"* | "Data questions in plain English. Under the hood that's SQL, run as a database role that can only read five views. It can't change anything, even if someone tries." |
| 3:30 | Switch role to **Auditor**, open AI governance | "For oversight: every model call, which model and prompt version produced it, whether it passed its checks, and how long it took. In AWS, the same figures feed a CloudWatch dashboard with an alarm if quality drops." |
| 3:45 | Supplier scorecards | "Procurement gets something too: a scorecard per supplier, with pricing issues and fraud flags, so they can take it up in the next supplier review." |
| 3:55 | Overview | "Rules decide, the model reads and explains, and a person approves. It runs on AWS with Terraform, or with the vector store on SAP HANA Cloud, and the business case, roadmap and risk assessment are in the repo." |

## After recording

- Trim to under 4:30, add captions (most people watch muted), and export at 1080p.
- Upload unlisted and link it at the top of the README.
- Cut a 45-second version for LinkedIn: 0:55 → 2:35 (three-way view, explanation, refused release).
