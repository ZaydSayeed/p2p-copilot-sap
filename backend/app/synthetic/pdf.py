"""Render synthetic supplier invoices as PDFs, the way suppliers actually send them.

Each supplier keeps one house style, chosen from five layouts that differ in labels,
column order, date format and money format, so an extractor cannot rely on a single
template. A share of invoices is also "scanned": rasterized, slightly rotated, noisy,
and saved as an image-only PDF with no text layer, so it must be read with OCR.

What the PDF shows is what a supplier knows: their own invoice number (not SAP's
internal document number), their name, tax ID and bank account, the customer's PO
number and item, quantities, prices and totals.
"""

from __future__ import annotations

import io
import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.domain.models import Material, PurchaseOrder, Supplier, SupplierInvoice

CUSTOMER = ("Ridgeline Components Co.", "4100 Industrial Pkwy", "Dayton, OH 45414", "USA")


@dataclass(frozen=True)
class Layout:
    name: str
    title: str
    number_label: str
    date_label: str
    po_label: str
    date_format: str
    money_prefix: str
    columns: tuple[str, ...]  # subset/order of: item, desc, qty, unit, price, amount
    headers: dict[str, str]
    accent: colors.Color


LAYOUTS = [
    Layout(
        "classic",
        "INVOICE",
        "Invoice No.",
        "Invoice Date",
        "Your PO Number",
        "%Y-%m-%d",
        "",
        ("item", "desc", "qty", "unit", "price", "amount"),
        {
            "item": "PO Item",
            "desc": "Description",
            "qty": "Qty",
            "unit": "UoM",
            "price": "Unit Price",
            "amount": "Amount",
        },
        colors.HexColor("#1F3A5F"),
    ),
    Layout(
        "modern",
        "Tax Invoice",
        "Inv #",
        "Date",
        "PO",
        "%m/%d/%Y",
        "$",
        ("desc", "item", "qty", "unit", "price", "amount"),
        {
            "item": "Line Ref",
            "desc": "Item",
            "qty": "Quantity",
            "unit": "Unit",
            "price": "Price",
            "amount": "Total",
        },
        colors.HexColor("#0B7A75"),
    ),
    Layout(
        "compact",
        "Invoice",
        "Reference",
        "Issued",
        "Customer PO",
        "%d %b %Y",
        "USD ",
        ("item", "qty", "unit", "desc", "price", "amount"),
        {
            "item": "Pos.",
            "desc": "Article",
            "qty": "Qty",
            "unit": "Unit",
            "price": "Rate",
            "amount": "Line Total",
        },
        colors.HexColor("#5B2A86"),
    ),
    Layout(
        "formal",
        "COMMERCIAL INVOICE",
        "Invoice Number",
        "Date of Issue",
        "Purchase Order",
        "%B %d, %Y",
        "$",
        ("item", "desc", "unit", "qty", "price", "amount"),
        {
            "item": "PO Line",
            "desc": "Goods Description",
            "qty": "Quantity",
            "unit": "UOM",
            "price": "Unit Price (USD)",
            "amount": "Net Amount (USD)",
        },
        colors.HexColor("#333333"),
    ),
    Layout(
        "minimal",
        "Bill",
        "No.",
        "Dated",
        "Order Ref",
        "%d/%m/%Y",
        "",
        ("desc", "qty", "unit", "price", "item", "amount"),
        {
            "item": "Order Line",
            "desc": "Product",
            "qty": "Qty",
            "unit": "UoM",
            "price": "Each",
            "amount": "Amount",
        },
        colors.HexColor("#8A4B08"),
    ),
]


def layout_for(supplier_id: str) -> Layout:
    """Each supplier always uses the same house style."""
    return LAYOUTS[int(supplier_id) % len(LAYOUTS)]


def _money(value: Decimal, prefix: str) -> str:
    return f"{prefix}{value:,.2f}"


def _price(value: Decimal, prefix: str) -> str:
    q = value.quantize(Decimal("0.0001"))
    text = f"{q:,.4f}".rstrip("0")
    if text.endswith("."):
        text += "00"
    elif len(text.split(".")[1]) == 1:
        text += "0"
    return f"{prefix}{text}"


def _fmt_date(d: date, fmt: str) -> str:
    return d.strftime(fmt)


def supplier_address(supplier: Supplier) -> list[str]:
    rng = random.Random(supplier.supplier)
    names = ["Commerce", "Harbor", "Mill", "Ridge", "Foundry", "Elm"]
    street = f"{rng.randint(100, 9800)} {rng.choice(names)} "
    street += rng.choice(["St", "Ave", "Rd", "Blvd", "Way"])
    city = {
        "US": "Columbus, OH 43215",
        "CA": "Hamilton, ON L8P 4R5",
        "MX": "Monterrey, NL 64000",
        "DE": "40210 Duesseldorf",
    }.get(supplier.country, "")
    return [street, city, supplier.country]


def render_invoice_pdf(
    invoice: SupplierInvoice,
    supplier: Supplier,
    purchase_orders: dict[str, PurchaseOrder],
    materials: dict[str, Material],
) -> bytes:
    layout = layout_for(supplier.supplier)
    styles = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8.5, leading=11)
    title = ParagraphStyle(
        "title", parent=styles["Title"], textColor=layout.accent, alignment=0, fontSize=20
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"Invoice {invoice.supplier_invoice_id_by_invcg_party}",
    )
    story = []

    seller = [f"<b>{supplier.supplier_name}</b>", *supplier_address(supplier)]
    if invoice.supplier_tax_number:
        seller.append(f"Tax ID: {invoice.supplier_tax_number}")
    po_numbers = sorted({line.purchase_order for line in invoice.items})
    meta = [
        f"<b>{layout.number_label}:</b> {invoice.supplier_invoice_id_by_invcg_party}",
        f"<b>{layout.date_label}:</b> {_fmt_date(invoice.document_date, layout.date_format)}",
        f"<b>{layout.po_label}:</b> {', '.join(po_numbers)}",
        f"<b>Terms:</b> {supplier.payment_terms or 'Net 30'}",
    ]
    header = Table(
        [
            [Paragraph(layout.title, title), ""],
            [Paragraph("<br/>".join(seller), small), Paragraph("<br/>".join(meta), small)],
        ],
        colWidths=[3.9 * inch, 3.2 * inch],
    )
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("SPAN", (0, 0), (1, 0))]))
    story += [header, Spacer(1, 10)]
    story.append(Paragraph("<b>Bill to:</b> " + ", ".join(CUSTOMER), small))
    story.append(Spacer(1, 10))

    rows = [[layout.headers[c] for c in layout.columns]]
    for line in invoice.items:
        po = purchase_orders.get(line.purchase_order)
        po_item = po.item(line.purchase_order_item) if po else None
        material = materials.get(po_item.material) if po_item else None
        desc = material.material_description if material else "Additional items"
        values = {
            "item": str(int(line.purchase_order_item)),
            "desc": desc,
            "qty": f"{line.quantity_in_purchase_order_unit.normalize():f}",
            "unit": line.purchase_order_quantity_unit,
            "price": _price(line.unit_price, layout.money_prefix),
            "amount": _money(line.supplier_invoice_item_amount, layout.money_prefix),
        }
        rows.append([values[c] for c in layout.columns])
    widths = {"item": 0.7, "desc": 2.5, "qty": 0.8, "unit": 0.55, "price": 1.1, "amount": 1.25}
    table = Table(rows, colWidths=[widths[c] * inch for c in layout.columns], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), layout.accent),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BBBBBB")),
            ]
            + [
                ("ALIGN", (i, 1), (i, -1), "RIGHT")
                for i, c in enumerate(layout.columns)
                if c in {"qty", "price", "amount"}
            ]
        )
    )
    story += [table, Spacer(1, 10)]

    totals = Table(
        [
            ["Subtotal", _money(invoice.net_amount, layout.money_prefix)],
            ["Sales tax", _money(invoice.tax_amount, layout.money_prefix)],
            ["Total due", _money(invoice.invoice_gross_amount, layout.money_prefix)],
        ],
        colWidths=[1.4 * inch, 1.4 * inch],
        hAlign="RIGHT",
    )
    totals.setStyle(
        TableStyle(
            [
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
                ("LINEABOVE", (0, 2), (-1, 2), 0.8, colors.black),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story += [totals, Spacer(1, 16)]

    if invoice.supplier_bank_account:
        story.append(
            Paragraph(f"<b>Remit payment to account:</b> {invoice.supplier_bank_account}", small)
        )
    story.append(
        Paragraph(f"Currency: {invoice.document_currency}. Thank you for your business.", small)
    )
    doc.build(story)
    return buffer.getvalue()


def scan(pdf_bytes: bytes, seed: int, dpi: int = 150) -> bytes:
    """Simulate a scanned copy: rasterize, rotate slightly, blur, add noise, JPEG-compress,
    and wrap the image in a PDF with no text layer."""
    import pypdfium2 as pdfium

    rng = random.Random(seed)
    page = pdfium.PdfDocument(pdf_bytes)[0]
    image = page.render(scale=dpi / 72).to_pil().convert("L")
    image = image.rotate(rng.uniform(-1.2, 1.2), expand=True, fillcolor=255)
    image = image.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.3, 0.7)))
    noise = Image.effect_noise(image.size, rng.uniform(8, 16))
    image = Image.blend(image, noise, 0.08)
    jpeg = io.BytesIO()
    image.save(jpeg, "JPEG", quality=rng.randint(55, 75))
    out = io.BytesIO()
    Image.open(jpeg).save(out, "PDF", resolution=dpi)
    return out.getvalue()


def write_invoice_pdfs(
    dataset, out_dir: Path, scanned_share: float = 0.2, seed: int = 0, limit: int | None = None
) -> dict[str, dict]:
    """Render invoices to ``out_dir/<SupplierInvoice>.pdf``. Returns a manifest with the
    layout used and whether each file is a scan."""
    out_dir.mkdir(parents=True, exist_ok=True)
    suppliers = {s.supplier: s for s in dataset.suppliers}
    pos = {p.purchase_order: p for p in dataset.purchase_orders}
    materials = {m.material: m for m in dataset.materials}
    rng = random.Random(seed)
    manifest = {}
    for invoice in dataset.invoices[:limit]:
        supplier = suppliers[invoice.invoicing_party]
        pdf = render_invoice_pdf(invoice, supplier, pos, materials)
        scanned = rng.random() < scanned_share
        if scanned:
            pdf = scan(pdf, seed=rng.randint(0, 10**6))
        (out_dir / f"{invoice.supplier_invoice}.pdf").write_bytes(pdf)
        manifest[invoice.supplier_invoice] = {
            "layout": layout_for(supplier.supplier).name,
            "scanned": scanned,
        }
    return manifest
