"""Load a synthetic SAP P2P dataset into the database.

    python -m app.db.seed --invoices 500 --seed 42 [--reset]

Run ``alembic upgrade head`` first. ``--reset`` clears business data before loading.
The audit log is append-only by design, so it is never cleared.
"""

import argparse

from sqlalchemy import text

from app.db.repository import save_dataset
from app.db.session import session_scope
from app.synthetic import SyntheticP2PGenerator

BUSINESS_TABLES = [
    "eval_labels",
    "invoice_exceptions",
    "supplier_invoice_items",
    "supplier_invoices",
    "material_document_items",
    "material_documents",
    "purchase_order_items",
    "purchase_orders",
    "purchase_contract_items",
    "purchase_contracts",
    "materials",
    "suppliers",
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the database with synthetic P2P data.")
    parser.add_argument("--invoices", type=int, default=500)
    parser.add_argument("--suppliers", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--reset", action="store_true", help="clear business data first")
    args = parser.parse_args()

    dataset = SyntheticP2PGenerator(seed=args.seed).generate(
        n_invoices=args.invoices, n_suppliers=args.suppliers
    )
    with session_scope() as session:
        if args.reset:
            session.execute(text(f"TRUNCATE {', '.join(BUSINESS_TABLES)} RESTART IDENTITY"))
        save_dataset(session, dataset)
    print(
        f"Loaded {len(dataset.suppliers)} suppliers, {len(dataset.purchase_orders)} POs, "
        f"{len(dataset.goods_receipts)} goods receipts, {len(dataset.invoices)} invoices."
    )


if __name__ == "__main__":
    main()
