"""Turn an invoice PDF into text with IBM Docling.

Docling reads the text layer of digital PDFs and runs OCR on image-only (scanned) pages,
and it keeps table structure, which matters for line items. On macOS the OCR engine is
Apple Vision (ocrmac); elsewhere Docling's default engine is used.

Docling is an optional dependency (``uv sync --extra extraction``).
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class ParsedDocument:
    text: str
    ocr_used: bool


PARSER_VERSION = "docling-records-v2"  # part of the evaluation cache key

SUMMARY_LABEL = re.compile(
    r"^(sub\s*total|subtotal|sales tax|tax|vat|total( due)?|amount due)$", re.I
)


@lru_cache(maxsize=1)
def _converter():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(do_ocr=True, do_table_structure=True)
    if sys.platform == "darwin":
        try:
            from docling.datamodel.pipeline_options import OcrMacOptions

            # English only: with several languages enabled, Vision reads noisy zeros in
            # scanned amounts as letters such as "ł" ("5,979.5ął" for 5,979.52).
            options.ocr_options = OcrMacOptions(lang=["en-US"])
        except ImportError:  # older Docling
            pass
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def tables_to_records(markdown: str) -> str:
    """Rewrite markdown pipe tables as one labeled record per row.

    Small models lose column alignment in wide pipe tables (a description lands in the
    PO-item field). Writing each row as ``header: value`` pairs keeps every value next to
    its column name:

        | Pos. | Qty | Rate |        Row 1: Pos.: 10 | Qty: 703 | Rate: USD 1.6181
        |------|-----|------|   ->
        | 10   | 703 | USD 1.6181 |
    """
    out: list[str] = []
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        is_table = (
            lines[i].lstrip().startswith("|")
            and i + 1 < len(lines)
            and set(lines[i + 1].replace("|", "").strip()) <= set("-: ")
            and "-" in lines[i + 1]
        )
        if not is_table:
            out.append(lines[i])
            i += 1
            continue
        header = _cells(lines[i])
        i += 2
        body = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            body.append(_cells(lines[i]))
            i += 1
        if len(header) == 2:
            # A two-column table is a list of label/value pairs (the totals block); its
            # "header" row is data, not column names.
            for label, value in [header, *body]:
                out.append(f"{label}: {value}")
            continue
        n = 0
        for values in body:
            filled = [v for v in values if v]
            summary = next((v for v in filled if SUMMARY_LABEL.match(v)), None)
            if summary and len(filled) <= 3:
                # A subtotal/tax/total row that the layout model folded into the item
                # table: emit it as a label/value pair, not as a line item.
                out.append(f"{summary}: {filled[-1]}")
                continue
            n += 1
            if len(values) == len(header):
                pairs = [f"{h}: {v}" if h else v for h, v in zip(header, values, strict=True)]
                out.append(f"Row {n}: " + " | ".join(pairs))
            else:  # OCR merged or split a header cell: labels would be wrong, so omit them
                out.append(f"Columns: {' | '.join(header)}")
                out.append(f"Row {n} (unlabeled, in column order): " + " | ".join(values))
    return "\n".join(out)


def has_text_layer(path: Path) -> bool:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(path))
    return any(page.get_textpage().get_text_range().strip() for page in doc)


def parse_pdf(path: Path) -> ParsedDocument:
    result = _converter().convert(str(path))
    return ParsedDocument(
        text=tables_to_records(result.document.export_to_markdown()),
        ocr_used=not has_text_layer(path),
    )
