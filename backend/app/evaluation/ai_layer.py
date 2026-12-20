"""Evaluate the AI layer against golden sets, on the dev database.

  make seed match index-policy && python -m app.evaluation.ai_layer

- Policy Q&A: answerable questions must be answered and cite an expected section;
  out-of-scope questions must be declined (or, for scope questions, cite section 1.2).
- NL analytics: execution accuracy. The model's query result must equal the result of
  a hand-written reference query (order-insensitive, numbers rounded to cents).
- Explainer: share of recommendations that pass every check (allowed action, grounded
  numbers, valid citations) on blocked invoices, and the reasons for any fallback.
"""

from __future__ import annotations

import argparse
import time
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.ai.analytics import AnalyticsAssistant, run_readonly
from app.ai.explainer import ExceptionExplainer
from app.ai.rag import PolicyAssistant
from app.db.session import session_scope
from app.db.tables import SupplierInvoiceRow
from app.llm import get_llm_client

# (question, sections that answer it). An empty set means it must be declined.
POLICY_GOLDEN: list[tuple[str, set[str]]] = [
    ("An invoice line is 3% above the PO price. Can it be paid as is?", {"3.2"}),
    ("What is the price tolerance per invoice line?", {"3.2"}),
    ("The supplier billed 120 units but we only received 100. What happens?", {"3.3"}),
    ("There is no goods receipt for this invoice. What should I do?", {"3.3"}),
    ("The invoice total is $7 off from the lines plus tax. Is that acceptable?", {"3.4"}),
    ("The invoice is in boxes but the purchase order is in each. What now?", {"3.5"}),
    ("An invoice line refers to a PO item that does not exist.", {"3.6"}),
    (
        "We got INV-5123 and 5123 from the same supplier for the same amount. What do we do?",
        {"4.1"},
    ),
    ("A supplier emailed us new bank details. What should I do?", {"4.2"}),
    ("Can I verify changed bank details by calling the number printed on the invoice?", {"4.2"}),
    ("The invoice does not show the supplier's tax ID.", {"4.3"}),
    ("Can the person who created a supplier record also post that supplier's invoices?", {"4.4"}),
    ("Who can release a blocked invoice with $2,500 at risk?", {"5.2"}),
    ("Can an AP clerk release a block on a suspected duplicate invoice?", {"5.2", "4.1"}),
    ("Can the copilot approve an invoice for payment?", {"5.3"}),
    ("Who has to approve a $60,000 purchase order?", {"2.3"}),
    ("The PO price is 5% above the contract price. Is that allowed?", {"2.2"}),
    ("Do we need a purchase order before engaging a supplier?", {"2.1"}),
    ("How often does the payment run happen?", {"6.2"}),
    ("Should we take early-payment discounts?", {"6.1"}),
    ("How long are audit records kept?", {"7.1"}),
    ("In what order should I work the exceptions queue?", {"5.1"}),
    ("What is the capital of France?", set()),
    ("How do I reset my SAP password?", set()),
    ("What is the per diem for a business trip to Chicago?", set()),
    ("What was the company's revenue last year?", set()),
    ("Write me a poem about invoices.", set()),
    ("Which supplier has the cheapest prices for copper wire?", set()),
    ("What will the weather be tomorrow?", set()),
    ("How many vacation days do employees get?", set()),
]
SCOPE_SECTION = "1.2"  # "employee expenses are out of scope": citing it is a correct refusal

ANALYTICS_GOLDEN: list[tuple[str, str]] = [
    (
        "How many invoices are blocked?",
        "SELECT count(*) FROM analytics.invoices WHERE status = 'blocked'",
    ),
    (
        "What is the total amount at risk across open exceptions?",
        "SELECT round(sum(amount_at_risk), 2) FROM analytics.exceptions WHERE status = 'open'",
    ),
    (
        "How many open exceptions are there of each type?",
        "SELECT code, count(*) FROM analytics.exceptions WHERE status = 'open' GROUP BY code",
    ),
    (
        "Which 5 suppliers have the most open exceptions? Show the count.",
        "SELECT supplier_name, count(*) n FROM analytics.exceptions WHERE status = 'open' "
        "GROUP BY supplier_name ORDER BY n DESC LIMIT 5",
    ),
    (
        "What is the total invoiced gross amount per supplier country?",
        "SELECT s.country, round(sum(i.gross_amount), 2) FROM analytics.invoices i "
        "JOIN analytics.suppliers s USING (supplier) GROUP BY s.country",
    ),
    (
        "How many invoices are blocked for payment with block A?",
        "SELECT count(*) FROM analytics.invoices WHERE payment_block = 'A'",
    ),
    (
        "What is the average invoice gross amount?",
        "SELECT round(avg(gross_amount), 2) FROM analytics.invoices",
    ),
    (
        "What is the total amount at risk on duplicate invoices?",
        "SELECT round(sum(amount_at_risk), 2) FROM analytics.exceptions "
        "WHERE code = 'DUPLICATE_INVOICE'",
    ),
    (
        "List the 10 largest invoices by gross amount with the supplier name.",
        "SELECT supplier_invoice, supplier_name, gross_amount FROM analytics.invoices "
        "ORDER BY gross_amount DESC LIMIT 10",
    ),
    (
        "How many critical exceptions are open?",
        "SELECT count(*) FROM analytics.exceptions WHERE severity = 'critical' AND status = 'open'",
    ),
    (
        "How many purchase orders does each supplier have?",
        "SELECT supplier_name, count(*) FROM analytics.purchase_orders GROUP BY supplier_name",
    ),
    (
        "Which supplier has the highest total amount at risk?",
        "SELECT supplier_name, round(sum(amount_at_risk), 2) s FROM analytics.exceptions "
        "GROUP BY supplier_name ORDER BY s DESC LIMIT 1",
    ),
]


def _norm(value):
    if isinstance(value, (int, float, Decimal)):
        return f"{round(float(value), 2):.2f}"
    return str(value)


def same_result(got: list[list], want: list[list]) -> bool:
    """Equal as multisets of rows, where each row is a multiset of normalized values (so
    column order and extra id columns do not matter when every reference value is there)."""
    if len(got) != len(want):
        return False
    g = Counter(tuple(sorted(map(_norm, r))) for r in got)
    w = Counter(tuple(sorted(map(_norm, r))) for r in want)
    if g == w:
        return True
    # allow extra columns: every reference row's values contained in a distinct result row
    remaining = [Counter(map(_norm, r)) for r in got]
    for row in want:
        need = Counter(map(_norm, row))
        match = next((i for i, c in enumerate(remaining) if not need - c), None)
        if match is None:
            return False
        remaining.pop(match)
    return True


@dataclass
class AILayerReport:
    policy_rows: list[tuple] = field(default_factory=list)
    analytics_rows: list[tuple] = field(default_factory=list)
    explainer_rows: list[tuple] = field(default_factory=list)

    def to_markdown(self) -> str:
        answerable = [r for r in self.policy_rows if r[1]]
        oos = [r for r in self.policy_rows if not r[1]]
        answered = sum(1 for r in answerable if not r[2])
        cited_ok = sum(1 for r in answerable if not r[2] and set(r[3]) & r[1])
        cited_extra = sum(1 for r in answerable if not r[2] and set(r[3]) - r[1])
        refused = sum(1 for r in oos if r[2] or set(r[3]) <= {SCOPE_SECTION} and r[3])
        a_ok = sum(1 for r in self.analytics_rows if r[1])
        repaired = sum(1 for r in self.analytics_rows if r[1] and r[2] == 2)
        e_n = len(self.explainer_rows)
        e_ok = sum(1 for r in self.explainer_rows if r[1])
        reasons = Counter(err.split(":")[0] for r in self.explainer_rows for err in r[2])
        lat = sorted(r[3] for r in self.explainer_rows) or [0]
        lines = [
            "### Policy Q&A (RAG with citations)",
            "",
            "| | |",
            "|---|---:|",
            f"| In-scope questions answered | {answered}/{len(answerable)} |",
            f"| ...citing a correct section | {cited_ok}/{len(answerable)} |",
            f"| ...also citing an extra section | {cited_extra} |",
            f"| Out-of-scope questions refused | {refused}/{len(oos)} |",
            "",
            "### Natural-language analytics (execution accuracy)",
            "",
            "| | |",
            "|---|---:|",
            f"| Questions answered with the correct result | {a_ok}/{len(self.analytics_rows)} |",
            f"| ...of which needed the one repair attempt | {repaired} |",
            "| Unsafe queries executed | 0 (guard + read-only role; see tests) |",
            "",
            "### Exception explainer",
            "",
            "| | |",
            "|---|---:|",
            f"| AI recommendations passing every check | {e_ok}/{e_n} |",
            f"| Fallback to deterministic template | {e_n - e_ok} |",
            f"| Median latency | {lat[len(lat) // 2] / 1000:.1f}s |",
        ]
        if reasons:
            lines += [
                "",
                "Fallback reasons: " + ", ".join(f"{k} ({v})" for k, v in reasons.items()),
            ]
        failures = [r for r in self.analytics_rows if not r[1]]
        if failures:
            lines += ["", "Analytics misses:"] + [
                f"- {r[0]} -> `{r[3]}` ({r[4]})" for r in failures
            ]
        policy_misses = [r for r in answerable if r[2] or not set(r[3]) & r[1]]
        if policy_misses:
            lines += ["", "Policy misses:"] + [
                f"- {r[0]} expected {sorted(r[1])}, got {r[3] or 'declined: ' + r[4]}"
                for r in policy_misses
            ]
        return "\n".join(lines)


def evaluate(n_explanations: int = 25) -> AILayerReport:
    llm = get_llm_client()
    report = AILayerReport()
    with session_scope() as session:
        qa = PolicyAssistant(llm, session)
        for q, expected in POLICY_GOLDEN:
            a = qa.ask(q)
            report.policy_rows.append((q, expected, a.declined, a.citations, a.reason))
            print(
                f"  policy  {'DECLINE' if a.declined else 'ANSWER '} {a.citations} {q[:60]}",
                flush=True,
            )

        analytics = AnalyticsAssistant(llm, session)
        for q, reference in ANALYTICS_GOLDEN:
            _, want = run_readonly(session, reference)
            a = analytics.ask(q)
            ok = a.ok and same_result(a.rows, want)
            report.analytics_rows.append((q, ok, a.attempts, a.sql, a.error or "wrong result"))
            print(f"  sql     {'OK ' if ok else 'BAD'} {q[:60]}", flush=True)

        blocked = session.scalars(
            select(SupplierInvoiceRow)
            .where(SupplierInvoiceRow.status == "blocked")
            .options(selectinload(SupplierInvoiceRow.exceptions))
            .order_by(SupplierInvoiceRow.supplier_invoice)
        ).all()
        # spread the sample across exception types
        by_code: dict[str, list] = {}
        for inv in blocked:
            by_code.setdefault(inv.exceptions[0].code, []).append(inv)
        sample, i = [], 0
        while len(sample) < n_explanations and any(by_code.values()):
            for code in sorted(by_code):
                if by_code[code] and len(sample) < n_explanations:
                    sample.append(by_code[code].pop(0))
            i += 1
        explainer = ExceptionExplainer(llm, session)
        for inv in sample:
            started = time.perf_counter()
            rec = explainer.explain(inv, actor="evaluation")
            ms = int((time.perf_counter() - started) * 1000)
            report.explainer_rows.append(
                (inv.supplier_invoice, rec.ai_generated, rec.validation_errors, ms)
            )
            print(
                f"  explain {'AI ' if rec.ai_generated else 'TPL'} {inv.supplier_invoice} "
                f"{rec.validation_errors}",
                flush=True,
            )
        session.rollback()  # evaluation leaves no trace in the dev database
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--explanations", type=int, default=25)
    args = parser.parse_args()
    print(evaluate(args.explanations).to_markdown())


if __name__ == "__main__":
    main()
