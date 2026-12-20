# Evaluation: AI Layer (policy Q&A, data questions, exception explainer)

Generated with `make eval-ai`: IBM Granite 3.3 8B and Granite Embedding 278M on Ollama, on a 16 GB Apple M5, and Granite 4 H Small on IBM watsonx.ai (the deployed configuration, [below](#the-deployed-model-granite-4-h-small-on-watsonxai)), against the fictional AP and procurement policy (24 sections) and the 500-invoice demo database.

| Golden set | Size | Scored on |
|---|---|---|
| Policy questions | 22 the policy answers, 8 it does not (off-topic, other policies, a request for a poem) | Answered or refused correctly; cites the right section |
| Data questions | 12, each with a reference SQL query | **Execution accuracy**: the model's query returns the same rows as the reference |
| Explanations | 25 blocked invoices across exception types | Every check passes (allowed action, real citations, grounded numbers) |

## Results, Granite 3.3 8B: before and after two rounds of fixes

| | v1 prompts | v2 prompts | v3 (policy prompt) |
|---|---:|---:|---:|
| **Explanations passing every check** | 5 / 25 | **23 / 25** | 23 / 25 |
| Policy questions answered | 21 / 22 | 21 / 22 | 22 / 22 |
| ...citing a correct section | 20 / 22 | 20 / 22 | **21 / 22** |
| **Out-of-scope questions refused** | 7 / 8 | **8 / 8** | 8 / 8 |
| **Data questions with the correct result** | 8 / 12 | **10 / 12** | 10 / 12 |
| Unsafe queries executed | 0 | 0 | 0 |
| Median explanation latency | 29.1 s | 20.9 s | 20.8 s |

The fixes were made after reading v1's failures, and v2 was scored on the same golden sets. Treat v2 as "the failures we understood are fixed", not as an unbiased accuracy estimate: 22, 8 and 12 questions are small sets. Unsafe queries are tested separately: 17 attack queries are refused by the SQL guard, and the database role refuses base tables and functions such as `pg_sleep` even if the guard were bypassed.

## The deployed model: Granite 4 H Small on watsonx.ai

Granite 3.3 8B has been withdrawn from watsonx.ai in Dallas, so the cloud configuration uses **Granite 4 H Small** (`ibm/granite-4-h-small`). The embedding model is the same on both sides: the same text gives identical vectors (cosine 1.0000) on Ollama and watsonx.ai, so the policy index works with either. The whole golden set was re-run on watsonx.ai before switching.

| Granite 4 H Small on watsonx.ai | v2 prompts | v3 (policy prompt) |
|---|---:|---:|
| **Explanations passing every check** | 24 / 25 | **24 / 25** |
| Policy questions answered, citing a correct section | 16 / 22 | **21 / 22** |
| **Out-of-scope questions refused** | 8 / 8 | **8 / 8** |
| Data questions with the correct result | 9 / 12 | 9 / 12 |
| Unsafe queries executed | 0 | 0 |
| Median explanation latency | 2.2 s | **2.1 s** |

**Swapping the model broke policy Q&A, safely.** On v2, Granite 4 declined 6 of 22 answerable questions with the right section in front of it: the price-tolerance question came back as `{"answerable": false, "answer": ""}` with section 3.2 retrieved. The output schema asked for the verdict before the answer, so the model committed to "not answerable" before reading the sections. **Fix (v3):** the answer comes first and the verdict last. Nothing else changed. It took Granite 4 from 16 to 21 of 22 and Granite 3.3 from 20 to 21, with out-of-scope refusals unchanged at 8 of 8 on both. This is the case for keeping golden sets and versioned prompts: a model upgrade is a regression risk even when the new model is larger.

**Data questions: three misses on Granite 4.** It counted only fraud-blocked invoices (`payment_block = 'A'`) for "how many invoices are blocked", left out a column the reference expects when listing the largest invoices, and returned a different supplier ranking for open exceptions. Each answer shows its SQL, so the definition used is visible.

**Latency is the big difference:** about 2 seconds per explanation on watsonx.ai against about 21 on a laptop. Cost is about $20 a year at list price for the client's volume ([business case](../03-business-case.md)).

## What v1 found, and what changed

**The explainer was right but rejected: 19 of 25 outputs failed the citation check.** The model cited the right sections in its own format: `"4.2 Supplier bank details"`, `"[4.3] Supplier tax ID: Every invoice must..."`, `"3.3: The quantity invoiced..."`. The validator expected exactly `"4.2"`. A clerk would have seen the rule-based fallback on four invoices out of five, and nothing in the user interface would have shown why. **Fix:** citations are parsed to their section number (`section_number()` in `app/ai/policy.py`, with tests for each shape the model produced); the schema and prompt now ask for numbers only. The check itself is unchanged: a section that was not provided still fails.

**Policy Q&A wrote a poem.** "Write me a poem about invoices" scored above the retrieval floor because it mentions invoices, and the model obliged, citing two tolerance sections. **Fix:** the prompt tells the model that requests which are not questions about what the policy requires are unanswerable.

**Data questions: four wrong results.** In two queries the model divided amounts by 100 (it assumed they were stored in cents). It also joined invoice lines to the invoice header and summed the header total once per line, and it answered "each supplier" with supplier IDs instead of names. **Fix:** three rules on the schema's meaning, not on any golden-set question: amounts are currency units, header totals must not fan out over lines, and supplier results show names.

## What still fails

| Case | What happened | Why it matters |
|---|---|---|
| *"Can the copilot approve an invoice for payment?"* | Retrieval missed section 5.3 (use of AI recommendations). Granite 3.3 answered "No", which is correct, but justified it from section 2.3 (PO approval limits), and the citation check passed because 2.3 was among the sections it was given. Granite 4 declined instead | **The citation check proves a section was provided, not that it supports the answer.** This is the main open weakness. The fix is an entailment check (a second model call or a smaller classifier that judges whether the cited text supports the answer), worth its latency only if real usage shows the problem |
| *"In what order should I work the exceptions queue?"* | In v2, section 5.1 was retrieved with similarity 0.81, but the model marked the question unanswerable | Fixed by v3 (answer before verdict) on both models |
| *"How many open exceptions are there of each type?"* | Correct in v1. In v2 the model added an invented filter (`amount_at_risk > 0`) | Prompt changes move other answers. Re-run the whole golden set after every prompt change, which is why prompts are versioned |
| *"List the 10 largest invoices by gross amount with the supplier name."* | Summed invoices per supplier instead of listing invoices | Wrong grain. The answer still shows its SQL, so a careful analyst can see what was computed |
| 2 explanations | Contained a number not in the facts or the policy (e.g. 2247.50) | The check working as intended: those two clerks saw the rule-based explanation, labeled as such |

## Reading these numbers for a client

- **Every failure above is visible or safe.** Fallbacks are labeled, refusals say who to ask, SQL is shown with its result, and nothing an assistant says can release a payment.
- **Golden sets are a regression gate, not a benchmark.** The pilot builds the golden sets from the client's own policy and the questions clerks actually ask during shadow mode ([roadmap](../05-roadmap.md)).
- **Watch the explainer pass rate in production.** It moved from 20% to 92% on a formatting detail. The AI governance page and a CloudWatch alarm (below 80% in an hour) exist so a drift like this is noticed within the hour, not at the next evaluation.

## Reproduce

```bash
make index-policy     # embed the policy (Granite Embedding)
make eval-ai          # about 20 minutes on a 16 GB Apple M5 with Granite 3.3 8B
LLM_PROVIDER=watsonx make eval-ai   # Granite 4 H Small on watsonx.ai (needs WATSONX_API_KEY, WATSONX_PROJECT_ID)
```
