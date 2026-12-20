"""Evaluate AI invoice extraction end to end, from PDF to payment decision.

    python -m app.evaluation.extraction --invoices 120 --seed 7

1. Generate a synthetic P2P dataset and render every invoice as a PDF (some scanned).
2. Parse each PDF with Docling and extract it with Granite. Model responses are cached
   under data/generated/, keyed by model and prompt version, so re-scoring is free.
3. Field accuracy: compare each extracted field with the invoice that produced the PDF.
4. Review routing: of invoices with any wrong critical field, how many did validation
   send to a person (caught) vs let through (silent errors, the number that matters)?
5. End to end: invoices sent to review are corrected by a person; the rest go into the
   matching engine as extracted. Compare outcomes with matching on perfect data.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.domain.models import SupplierInvoice
from app.extraction import InvoiceExtractor
from app.extraction.parsing import PARSER_VERSION
from app.extraction.prompts import EXTRACTION_PROMPT_VERSION
from app.llm import LLMResponse, OllamaClient
from app.matching import MatchingContext, MatchingEngine
from app.synthetic import SyntheticP2PGenerator
from app.synthetic.pdf import write_invoice_pdfs

ROOT = Path(__file__).resolve().parents[3] / "data" / "generated"
FIELDS = [
    "invoice_number",
    "invoice_date",
    "supplier",
    "po_number",
    "line_items",
    "gross_amount",
    "tax_amount",
    "supplier_tax_id",
    "bank_account",
]
CRITICAL = {
    "invoice_number",
    "invoice_date",
    "supplier",
    "po_number",
    "line_items",
    "gross_amount",
    "tax_amount",
    "supplier_tax_id",
    "bank_account",
}


def field_values(inv: SupplierInvoice | None) -> dict[str, object]:
    if inv is None:
        return dict.fromkeys(FIELDS)
    return {
        "invoice_number": inv.supplier_invoice_id_by_invcg_party.strip(),
        "invoice_date": inv.document_date,
        "supplier": inv.invoicing_party,
        "po_number": tuple(sorted({i.purchase_order for i in inv.items})),
        "line_items": tuple(
            (
                i.purchase_order_item,
                i.quantity_in_purchase_order_unit.normalize(),
                i.purchase_order_quantity_unit,
                i.supplier_invoice_item_amount,
            )
            for i in inv.items
        ),
        "gross_amount": inv.invoice_gross_amount,
        "tax_amount": inv.tax_amount,
        "supplier_tax_id": inv.supplier_tax_number,
        "bank_account": inv.supplier_bank_account,
    }


@dataclass
class InvoiceOutcome:
    supplier_invoice: str
    scanned: bool
    layout: str
    needs_review: bool
    wrong_fields: list[str]
    latency_ms: int
    tokens: int
    flags: dict = field(default_factory=dict)

    @property
    def critical_error(self) -> bool:
        return bool(CRITICAL & set(self.wrong_fields))


def extract_all(seed: int, n_invoices: int, scanned_share: float, model: str):
    dataset = SyntheticP2PGenerator(seed=seed).generate(n_invoices=n_invoices)
    work = ROOT / f"extraction-seed{seed}-n{n_invoices}"
    pdf_dir, cache_dir = (
        work / "pdfs",
        work / "cache" / f"{model.replace(':', '_')}-{EXTRACTION_PROMPT_VERSION}-{PARSER_VERSION}",
    )
    cache_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = work / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
    else:
        manifest = write_invoice_pdfs(dataset, pdf_dir, scanned_share=scanned_share, seed=seed)
        manifest_path.write_text(json.dumps(manifest, indent=2))

    llm = OllamaClient(model=model)
    extractor = InvoiceExtractor(llm, dataset.suppliers, dataset.purchase_orders)
    results = {}
    for k, invoice in enumerate(dataset.invoices, 1):
        key = invoice.supplier_invoice
        cached = cache_dir / f"{key}.json"
        if cached.exists():
            c = json.loads(cached.read_text())
        else:
            from app.extraction.parsing import parse_pdf

            started = time.perf_counter()
            doc = parse_pdf(pdf_dir / f"{key}.pdf")
            parse_ms = int((time.perf_counter() - started) * 1000)
            r = extractor.extract(doc.text, key).llm
            c = {
                "text": doc.text,
                "ocr_used": doc.ocr_used,
                "parse_ms": parse_ms,
                "llm": {
                    "content": r.content,
                    "model": r.model,
                    "latency_ms": r.latency_ms,
                    "prompt_tokens": r.prompt_tokens,
                    "completion_tokens": r.completion_tokens,
                },
            }
            cached.write_text(json.dumps(c))
            print(
                f"  [{k}/{len(dataset.invoices)}] {key} {c['parse_ms'] + r.latency_ms} ms",
                flush=True,
            )
        response = LLMResponse(**c["llm"])
        results[key] = (extractor.from_response(response, c["text"], key), c)
    return dataset, manifest, results


@dataclass
class ExtractionReport:
    model: str
    outcomes: list[InvoiceOutcome]
    e2e: dict[str, dict[str, float]]

    def field_accuracy(self, subset=None) -> dict[str, float]:
        rows = [o for o in self.outcomes if subset is None or subset(o)]
        return {f: sum(f not in o.wrong_fields for o in rows) / max(len(rows), 1) for f in FIELDS}

    def to_markdown(self) -> str:
        n = len(self.outcomes)
        digital = self.field_accuracy(lambda o: not o.scanned)
        scanned = self.field_accuracy(lambda o: o.scanned)
        overall = self.field_accuracy()
        n_scan = sum(o.scanned for o in self.outcomes)
        out = [
            f"### Field accuracy ({self.model}, {n} invoices: "
            f"{n - n_scan} digital, {n_scan} scanned)",
            "",
            "| Field | Digital PDF | Scanned (OCR) | All |",
            "|---|---:|---:|---:|",
        ]
        for f in FIELDS:
            out.append(f"| {f} | {digital[f]:.1%} | {scanned[f]:.1%} | {overall[f]:.1%} |")
        perfect = sum(not o.wrong_fields for o in self.outcomes)
        errors = [o for o in self.outcomes if o.critical_error]
        caught = sum(o.needs_review for o in errors)
        silent = len(errors) - caught
        false_review = sum(o.needs_review and not o.critical_error for o in self.outcomes)
        lat = sorted(o.latency_ms for o in self.outcomes)
        out += [
            "",
            "### Review routing",
            "",
            "| | |",
            "|---|---:|",
            f"| Invoices with every field correct | {perfect}/{n} ({perfect / n:.1%}) |",
            f"| Invoices with a wrong critical field | {len(errors)} |",
            f"| ...sent to a person by validation (caught) | {caught} |",
            f"| ...**not caught (silent errors)** | **{silent}** |",
            f"| Correct invoices sent to review anyway | {false_review} |",
            f"| Median / p95 time per invoice (parse + LLM) | "
            f"{lat[len(lat) // 2] / 1000:.1f}s / {lat[int(len(lat) * 0.95)] / 1000:.1f}s |",
            "",
            "### End to end: extraction + matching",
            "",
            "| | Perfect data | Extracted by AI |",
            "|---|---:|---:|",
        ]
        labels = {
            "defective_stopped": "Defective invoices stopped before payment",
            "defective_right_reason": "Defective invoices flagged for the right reason",
            "clean_touchless": "Clean invoices posted with no human touch",
            "clean_wrongly_blocked": "Clean invoices wrongly blocked",
        }
        for k, label in labels.items():
            out.append(
                f"| {label} | {self.e2e['perfect'][k]:.1%} | {self.e2e['extracted'][k]:.1%} |"
            )
        return "\n".join(out)


def end_to_end(dataset, routed_to_review: set[str], extracted: dict[str, SupplierInvoice]):
    """Run matching twice: on ground truth, and on extracted invoices (a person corrects the
    ones validation routed to review, so they enter matching as the truth)."""
    truth = {i.supplier_invoice: i for i in dataset.invoices}
    labels = dataset.labels

    def run(invoices, review):
        ctx = MatchingContext.build(
            dataset.purchase_orders, dataset.goods_receipts, dataset.contracts, dataset.suppliers
        )
        results = {r.supplier_invoice: r for r in MatchingEngine(ctx).match_all(invoices)}
        defective = [k for k in truth if labels.get(k)]
        clean = [k for k in truth if not labels.get(k)]
        stopped = sum(k in review or results[k].is_blocked for k in defective)
        right = sum(k in review or set(labels[k]) <= set(results[k].codes) for k in defective)
        touchless = sum(k not in review and not results[k].is_blocked for k in clean)
        wrong_block = sum(k not in review and results[k].is_blocked for k in clean)
        return {
            "defective_stopped": stopped / max(len(defective), 1),
            "defective_right_reason": right / max(len(defective), 1),
            "clean_touchless": touchless / max(len(clean), 1),
            "clean_wrongly_blocked": wrong_block / max(len(clean), 1),
        }

    mixed = [truth[k] if k in routed_to_review else extracted[k] for k in truth]
    return {"perfect": run(list(truth.values()), set()), "extracted": run(mixed, routed_to_review)}


def evaluate(
    seed: int = 7, n_invoices: int = 120, scanned_share: float = 0.25, model: str = "granite3.3:8b"
) -> ExtractionReport:
    dataset, manifest, results = extract_all(seed, n_invoices, scanned_share, model)
    truth = {i.supplier_invoice: i for i in dataset.invoices}
    outcomes, review, extracted = [], set(), {}
    for key, (result, cache) in results.items():
        got, want = field_values(result.invoice), field_values(truth[key])
        wrong = [f for f in FIELDS if got[f] != want[f]]
        if result.needs_review:
            review.add(key)
        else:
            extracted[key] = result.invoice
        outcomes.append(
            InvoiceOutcome(
                key,
                manifest[key]["scanned"],
                manifest[key]["layout"],
                result.needs_review,
                wrong,
                cache["parse_ms"] + cache["llm"]["latency_ms"],
                cache["llm"]["prompt_tokens"] + cache["llm"]["completion_tokens"],
                {
                    **result.report.flags,
                    **{f"line{i}": v for i, v in result.report.line_flags.items()},
                },
            )
        )
    return ExtractionReport(model, outcomes, end_to_end(dataset, review, extracted))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--invoices", type=int, default=120)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--scanned-share", type=float, default=0.25)
    parser.add_argument("--model", default="granite3.3:8b")
    parser.add_argument("--errors", action="store_true", help="list every wrong field")
    args = parser.parse_args()
    report = evaluate(args.seed, args.invoices, args.scanned_share, args.model)
    print(report.to_markdown())
    if args.errors:
        for o in report.outcomes:
            if o.wrong_fields or o.needs_review:
                print(
                    f"{o.supplier_invoice} scanned={o.scanned} {o.layout} review={o.needs_review} "
                    f"wrong={o.wrong_fields} flags={o.flags}"
                )


if __name__ == "__main__":
    main()
