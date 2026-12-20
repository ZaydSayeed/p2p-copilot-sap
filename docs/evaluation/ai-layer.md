# Evaluation: AI Layer (policy Q&A, data questions, exception explainer)

Generated with `make eval-ai`: IBM Granite 3.3 8B and Granite Embedding 278M on Ollama, on a 16 GB Apple M5, against the fictional AP and procurement policy (24 sections) and the 500-invoice demo database.

| Golden set | Size | Scored on |
|---|---|---|
| Policy questions | 22 the policy answers, 8 it does not (off-topic, other policies, a request for a poem) | Answered or refused correctly; cites the right section |
| Data questions | 12, each with a reference SQL query | **Execution accuracy**: the model's query returns the same rows as the reference |
| Explanations | 25 blocked invoices across exception types | Every check passes (allowed action, real citations, grounded numbers) |

## Results, before and after one round of fixes

| | v1 prompts | v2 prompts |
|---|---:|---:|
| **Explanations passing every check** | 5 / 25 | **23 / 25** |
| Policy questions answered | 21 / 22 | 21 / 22 |
| ...citing a correct section | 20 / 22 | 20 / 22 |
| **Out-of-scope questions refused** | 7 / 8 | **8 / 8** |
| **Data questions with the correct result** | 8 / 12 | **10 / 12** |
| Unsafe queries executed | 0 | 0 |
| Median explanation latency | 29.1 s | 20.9 s |

The fixes were made after reading v1's failures, and v2 was scored on the same golden sets. Treat v2 as "the failures we understood are fixed", not as an unbiased accuracy estimate: 22, 8 and 12 questions are small sets. Unsafe queries are tested separately: 17 attack queries are refused by the SQL guard, and the database role refuses base tables and functions such as `pg_sleep` even if the guard were bypassed.

## What v1 found, and what changed

**The explainer was right but rejected: 19 of 25 outputs failed the citation check.** The model cited the right sections in its own format: `"4.2 Supplier bank details"`, `"[4.3] Supplier tax ID: Every invoice must..."`, `"3.3: The quantity invoiced..."`. The validator expected exactly `"4.2"`. A clerk would have seen the rule-based fallback on four invoices out of five, and nothing in the user interface would have shown why. **Fix:** citations are parsed to their section number (`section_number()` in `app/ai/policy.py`, with tests for each shape the model produced); the schema and prompt now ask for numbers only. The check itself is unchanged: a section that was not provided still fails.

**Policy Q&A wrote a poem.** "Write me a poem about invoices" scored above the retrieval floor because it mentions invoices, and the model obliged, citing two tolerance sections. **Fix:** the prompt tells the model that requests which are not questions about what the policy requires are unanswerable.

**Data questions: four wrong results.** In two queries the model divided amounts by 100 (it assumed they were stored in cents). It also joined invoice lines to the invoice header and summed the header total once per line, and it answered "each supplier" with supplier IDs instead of names. **Fix:** three rules on the schema's meaning, not on any golden-set question: amounts are currency units, header totals must not fan out over lines, and supplier results show names.

## What still fails

| Case | What happened | Why it matters |
|---|---|---|
| *"Can the copilot approve an invoice for payment?"* | Retrieval missed section 5.3 (use of AI recommendations). The model answered "No", which is correct, but justified it from section 2.3 (PO approval limits), and the citation check passed because 2.3 was among the sections it was given | **The citation check proves a section was provided, not that it supports the answer.** This is the main open weakness. The fix is an entailment check (a second model call or a smaller classifier that judges whether the cited text supports the answer), worth its latency only if real usage shows the problem |
| *"In what order should I work the exceptions queue?"* | Section 5.1 was retrieved with similarity 0.81, but the model marked the question unanswerable | Over-cautious refusal: safe, but unhelpful. The refusal names who to ask |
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
```
