"""Score the matching engine against ground-truth labels.

For each exception type: true positives, false positives, false negatives, precision,
recall, F1. Also invoice-level accuracy (predicted set of codes equals the labeled set)
and false-block rate (clean invoices that were blocked).

    python -m app.evaluation.matching --seed 42 --invoices 2000
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal

from app.domain.exceptions import ExceptionCode
from app.matching import MatchingContext, MatchingEngine, MatchResult
from app.synthetic import P2PDataset, SyntheticP2PGenerator


@dataclass(frozen=True)
class CodeScore:
    code: ExceptionCode
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass(frozen=True)
class MatchingReport:
    scores: list[CodeScore]
    invoices: int
    exact: int
    clean: int
    false_blocks: int
    amount_flagged: Decimal
    defective: int = 0
    defective_blocked: int = 0
    defective_blocked_right_reason: int = 0

    @property
    def invoice_accuracy(self) -> float:
        return self.exact / self.invoices if self.invoices else 1.0

    @property
    def block_rate(self) -> float:
        """Share of defective invoices blocked for any reason."""
        return self.defective_blocked / self.defective if self.defective else 1.0

    @property
    def right_reason_rate(self) -> float:
        """Share of defective invoices blocked with the correct exception among the reasons."""
        return self.defective_blocked_right_reason / self.defective if self.defective else 1.0

    @property
    def false_block_rate(self) -> float:
        return self.false_blocks / self.clean if self.clean else 0.0

    @property
    def micro(self) -> CodeScore:
        return CodeScore(
            code=ExceptionCode.PRICE_VARIANCE,  # placeholder; only the counts are used
            tp=sum(s.tp for s in self.scores),
            fp=sum(s.fp for s in self.scores),
            fn=sum(s.fn for s in self.scores),
        )

    def to_markdown(self) -> str:
        lines = [
            "| Exception | SAP key | TP | FP | FN | Precision | Recall | F1 |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        from app.domain.exceptions import SAP_TOLERANCE_KEY

        for s in self.scores:
            lines.append(
                f"| {s.code.value} | {SAP_TOLERANCE_KEY.get(s.code, '—')} | {s.tp} | {s.fp} | "
                f"{s.fn} | {s.precision:.3f} | {s.recall:.3f} | {s.f1:.3f} |"
            )
        m = self.micro
        lines.append(
            f"| **All (micro)** | | {m.tp} | {m.fp} | {m.fn} | {m.precision:.3f} | "
            f"{m.recall:.3f} | {m.f1:.3f} |"
        )
        lines += [
            "",
            f"- Invoices: {self.invoices} ({self.clean} clean)",
            f"- Invoice-level exact match: {self.invoice_accuracy:.1%}",
            f"- Defective invoices blocked (any reason): {self.defective_blocked}/{self.defective} "
            f"({self.block_rate:.1%})",
            f"- Defective invoices blocked for the right reason: "
            f"{self.defective_blocked_right_reason}/{self.defective} "
            f"({self.right_reason_rate:.1%})",
            f"- Clean invoices wrongly blocked: {self.false_blocks} ({self.false_block_rate:.1%})",
            f"- Amount flagged at risk: {self.amount_flagged:,.2f}",
        ]
        return "\n".join(lines)


def run_engine(dataset: P2PDataset, standard_sap_only: bool = False) -> list[MatchResult]:
    context = MatchingContext.build(
        dataset.purchase_orders, dataset.goods_receipts, dataset.contracts, dataset.suppliers
    )
    engine = MatchingEngine(context, standard_sap_only=standard_sap_only)
    return engine.match_all(dataset.invoices)


def score(
    results: list[MatchResult], labels: dict[str, frozenset[ExceptionCode]]
) -> MatchingReport:
    counts = {code: [0, 0, 0] for code in ExceptionCode}
    exact = false_blocks = clean = defective = blocked = right_reason = 0
    for result in results:
        truth = labels.get(result.supplier_invoice, frozenset())
        predicted = result.codes
        for code in ExceptionCode:
            if code in predicted and code in truth:
                counts[code][0] += 1
            elif code in predicted:
                counts[code][1] += 1
            elif code in truth:
                counts[code][2] += 1
        exact += predicted == truth
        if not truth:
            clean += 1
            false_blocks += bool(predicted)
        else:
            defective += 1
            blocked += bool(predicted)
            right_reason += truth <= predicted
    return MatchingReport(
        scores=[CodeScore(code, *counts[code]) for code in ExceptionCode],
        invoices=len(results),
        exact=exact,
        clean=clean,
        false_blocks=false_blocks,
        amount_flagged=sum((r.amount_at_risk for r in results), Decimal("0")),
        defective=defective,
        defective_blocked=blocked,
        defective_blocked_right_reason=right_reason,
    )


def evaluate(
    seed: int = 42, n_invoices: int = 2000, standard_sap_only: bool = False
) -> MatchingReport:
    dataset = SyntheticP2PGenerator(seed=seed).generate(n_invoices=n_invoices)
    return score(run_engine(dataset, standard_sap_only), dataset.labels)


def comparison_markdown(baseline: MatchingReport, copilot: MatchingReport) -> str:
    """Recall per exception type: standard SAP MIRO vs the copilot."""
    lines = [
        "| Exception | Standard SAP recall | Copilot recall |",
        "|---|---:|---:|",
    ]
    for b, c in zip(baseline.scores, copilot.scores, strict=True):
        lines.append(f"| {b.code.value} | {b.recall:.0%} | {c.recall:.0%} |")
    lines.append(
        f"| **All exceptions** | **{baseline.micro.recall:.0%}** | **{copilot.micro.recall:.0%}** |"
    )
    lines += [
        "",
        "| Defective invoices | Standard SAP | Copilot |",
        "|---|---:|---:|",
        f"| Blocked for any reason | {baseline.block_rate:.0%} | {copilot.block_rate:.0%} |",
        f"| Blocked for the right reason | {baseline.right_reason_rate:.0%} | "
        f"{copilot.right_reason_rate:.0%} |",
        f"| Clean invoices wrongly blocked | {baseline.false_block_rate:.0%} | "
        f"{copilot.false_block_rate:.0%} |",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the matching engine.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--invoices", type=int, default=2000)
    parser.add_argument("--baseline", action="store_true", help="also score standard SAP MIRO")
    args = parser.parse_args()
    copilot = evaluate(args.seed, args.invoices)
    print("## Copilot\n")
    print(copilot.to_markdown())
    if args.baseline:
        baseline = evaluate(args.seed, args.invoices, standard_sap_only=True)
        print("\n## Standard SAP MIRO (baseline)\n")
        print(baseline.to_markdown())
        print("\n## Recall: baseline vs copilot\n")
        print(comparison_markdown(baseline, copilot))


if __name__ == "__main__":
    main()
