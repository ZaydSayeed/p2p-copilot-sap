# Model Card: P2P Copilot

How the copilot uses language models: which models, for what, under which checks, and how well they did. The system-level risks are in the [risk and responsible-AI assessment](06-risk-and-responsible-ai.md).

## Models

| | Chat | Embeddings |
|---|---|---|
| Model | IBM Granite 3.3 8B Instruct (local), Granite 4 H Small (watsonx.ai) | IBM Granite Embedding 278M (multilingual) |
| Local (development) | `granite3.3:8b` on Ollama | `granite-embedding:278m` on Ollama |
| Cloud (deployed) | `ibm/granite-4-h-small` on IBM watsonx.ai (Granite 3.3 8B is withdrawn there) | `ibm/granite-embedding-278m-multilingual` on watsonx.ai |
| Settings | Temperature 0, 8,192-token context, JSON-schema output | 768 dimensions, cosine similarity |
| License | Apache 2.0 | Apache 2.0 |

**Why Granite.** It is open, so it runs on a laptop for development and in the client's own IBM account in production. The license is permissive, IBM publishes the training-data disclosures enterprise buyers ask about, and it is cheap: about $20 a year for this workload on watsonx.ai ([business case](03-business-case.md)). The safety of the system comes from the checks around the model, not from its size. A larger model can be swapped in by configuration (`LLM_MODEL`, `WATSONX_MODEL`).

## What the models are used for

| Use | Prompt version | Input | Output | Checks before anyone sees it | If a check fails |
|---|---|---|---|---|---|
| **Invoice extraction** | `invoice-extract-v3` (parser `docling-records-v2`) | Text and tables Docling parsed from the PDF; OCR (Apple Vision, English) for scans | Header fields and line items as strings | Each value must appear in the document text; numbers parsed strictly; line arithmetic; lines = subtotal, subtotal + tax = total; PO line must exist; supplier identified by tax ID, then by name | Invoice goes to manual entry with the failing fields named |
| **Exception explainer** | `exception-explainer-v2` | The exception facts from the matching engine, and the policy sections the rules map to | Summary, recommended action, rationale, next steps, citations | Action must be in the allowed list for the exception code; citations must be among the sections provided; every number must appear in the facts or the cited policy | A rule-based explanation, labeled as such |
| **Policy Q&A** | `policy-qa-v3` | The question and the top 4 policy sections by similarity | Answer, citations, answerable flag | Declines without calling the model if no section scores ≥ 0.60; declines if the model marks it unanswerable or cites nothing it was given | A refusal naming who to ask |
| **Data questions** | `nl-sql-v2` | The question and the schema of five analytics views | One SELECT statement | Parsed with sqlglot: one SELECT, allowed views only, no dangerous functions, row limit. Executed as a SELECT-only role, read-only, 5-second timeout | One repair attempt with the error, then an error message |

**Never used for:** arithmetic, tolerance checks, deciding whether an invoice is blocked, or releasing or rejecting an invoice.

**Bank details.** Extraction reads the account printed on the invoice, because comparing it with the supplier master record (in code) is how a changed bank account is caught. The master-record account is never sent to a model, and the explainer, policy and data assistants never see bank details at all; the analytics views do not contain them.

## How well it works

Measured on synthetic invoices and a fictional policy; every number is reproducible with the commands shown.

| Use | Report | Command |
|---|---|---|
| Extraction, field accuracy, caught vs silent errors, end-to-end effect on matching | [evaluation/extraction.md](evaluation/extraction.md) | `make eval-extraction` |
| Policy Q&A, data questions, explainer, on both models | [evaluation/ai-layer.md](evaluation/ai-layer.md) | `make eval-ai` (add `LLM_PROVIDER=watsonx` for Granite 4) |
| Matching engine (no model) | [evaluation/matching.md](evaluation/matching.md) | `make eval` |

The metric that matters most is **silent errors**: a wrong value that passes every check. A caught error costs a clerk a minute. A silent one could put a wrong amount into matching. The extraction checks exist to turn the second kind into the first, and the evaluation reports both.

## Known limitations

- **Synthetic data.** Invoices come from five generated layouts and the policy is fictional. Real supplier invoices are more varied. The pilot re-runs the extraction evaluation on the client's own invoices before anyone relies on it ([roadmap](05-roadmap.md), Gate 2).
- **English only.** OCR and prompts assume English invoices.
- **Speed on a laptop.** About 30–45 seconds per call on a 16 GB Apple M5 running Granite 8B locally; about 2 seconds with Granite 4 H Small on watsonx.ai. Extraction is a background job, and the explainer runs only when a clerk asks.
- **Model swaps move results.** Moving the cloud configuration to Granite 4 made policy Q&A decline 6 of 22 answerable questions until the output schema was reordered (v3). Any model change re-runs the golden sets before it ships.
- **Format drift.** The model sometimes answers in a slightly different shape than asked, such as citing "4.2 Supplier bank details" instead of "4.2". The checks normalize harmless variants and reject the rest; the evaluation found and fixed exactly this case (explainer v1 → v2).
- **Citations are checked for existence, not support.** A cited section must be one the model was given, but nothing yet verifies that it supports the answer. The evaluation found one such case: a correct "No" justified from an unrelated section ([ai-layer.md](evaluation/ai-layer.md)). An entailment check is the next step if real usage shows it.
- **Over-eager answers.** A request that merely mentions policy words can get past retrieval. The prompt and the citation check are the second line of defence; the golden set includes such requests.

## Versioning and monitoring

- Every prompt has a version string. Every call stores model, prompt version, tokens, latency, and whether the output passed its checks (`llm_calls`). Auditors and supervisors see it on the AI governance page.
- In AWS, each call also emits CloudWatch metrics. An alarm fires if fewer than 80% of explanations pass validation in an hour.
- **Changing a model or prompt:** bump the version, run `make eval-extraction` and `make eval-ai`, and compare against the reports here before deploying. The extraction evaluation caches responses by model, prompt and parser version, so an unchanged configuration re-scores for free.
