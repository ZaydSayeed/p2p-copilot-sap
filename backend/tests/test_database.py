"""Database tests against a real PostgreSQL (the Docker Compose `db` service locally, a
service container in CI). Each run builds a fresh `p2p_test` database through the
Alembic migrations, so the migrations themselves are tested too.

Skipped automatically when PostgreSQL is not reachable.
"""

import os
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError

from app.db.repository import load_dataset, save_dataset, save_invoice
from app.db.session import make_session_factory
from app.db.tables import AuditEventRow, MaterialDocumentItemRow, SupplierInvoiceRow
from app.synthetic import SyntheticP2PGenerator

SERVER_URL = os.environ.get("TEST_DATABASE_SERVER", "postgresql+psycopg://p2p:p2p@localhost:5432")
TEST_DB = "p2p_test"
BACKEND = Path(__file__).resolve().parents[1]


def _alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="module")
def engine():
    admin = create_engine(f"{SERVER_URL}/postgres", isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
            conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    except OperationalError:
        pytest.skip("PostgreSQL is not reachable")
    url = f"{SERVER_URL}/{TEST_DB}"
    command.upgrade(_alembic_config(url), "head")
    eng = create_engine(url)
    yield eng
    eng.dispose()
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture(scope="module")
def dataset():
    return SyntheticP2PGenerator(seed=5).generate(n_invoices=150, n_suppliers=15)


@pytest.fixture(scope="module")
def loaded(engine, dataset):
    session = make_session_factory(engine)()
    save_dataset(session, dataset)
    session.commit()
    session.close()
    return dataset


def test_dataset_round_trips_exactly(engine, loaded):
    with make_session_factory(engine)() as session:
        back = load_dataset(session)

    # Compare models, not JSON strings: Postgres returns NUMERIC(13,3) quantities as
    # 16.000 where the generator wrote 16. The values are equal, only the scale differs.
    def by(docs, key):
        return sorted(docs, key=lambda d: d.to_sap()[key])

    assert by(back.suppliers, "Supplier") == by(loaded.suppliers, "Supplier")
    assert by(back.contracts, "PurchaseContract") == by(loaded.contracts, "PurchaseContract")
    assert by(back.purchase_orders, "PurchaseOrder") == by(loaded.purchase_orders, "PurchaseOrder")
    assert by(back.goods_receipts, "MaterialDocument") == by(
        loaded.goods_receipts, "MaterialDocument"
    )
    assert by(back.invoices, "SupplierInvoice") == by(loaded.invoices, "SupplierInvoice")
    assert back.labels == loaded.labels


def test_amounts_keep_exact_decimal_precision(engine, loaded):
    with make_session_factory(engine)() as session:
        total = session.scalar(select(func.sum(SupplierInvoiceRow.invoice_gross_amount)))
    assert isinstance(total, Decimal)
    assert total == sum(i.invoice_gross_amount for i in loaded.invoices)


def test_invoice_line_may_reference_missing_po_item(engine, loaded):
    """Billing a PO line that does not exist is an exception to catch, so the database
    must accept it."""
    inv = loaded.invoices[0]
    ghost_line = inv.items[0].model_copy(update={"purchase_order_item": "00990"})
    ghost = inv.model_copy(update={"supplier_invoice": "5199999999", "items": [ghost_line]})
    with make_session_factory(engine)() as session:
        save_invoice(session, ghost)
        session.commit()


def test_goods_receipt_must_reference_real_po_item(engine, loaded):
    gr = loaded.goods_receipts[0]
    with make_session_factory(engine)() as session:
        session.add(
            MaterialDocumentItemRow(
                material_document=gr.material_document,
                material_document_year=gr.material_document_year,
                material_document_item="0999",
                purchase_order="4599999999",
                purchase_order_item="00010",
                material=gr.items[0].material,
                quantity_in_entry_unit=Decimal("1"),
                entry_unit="EA",
                goods_movement_type="101",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()


def test_audit_log_is_append_only(engine):
    with make_session_factory(engine)() as session:
        session.add(
            AuditEventRow(
                actor="ap.clerk",
                action="invoice.release",
                entity_type="supplier_invoice",
                entity_id="5105600001",
                payload={"payment_block": "R"},
            )
        )
        session.commit()

    for statement in ("UPDATE audit_events SET actor = 'someone.else'", "DELETE FROM audit_events"):
        with engine.connect() as conn, pytest.raises(DBAPIError, match="append-only"):
            conn.execute(text(statement))

    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM audit_events")) == 1


def test_pgvector_extension_installed(engine):
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")) == 1


def test_matching_run_persists_blocks_and_respects_human_decisions(engine, loaded):
    from app.db.tables import InvoiceExceptionRow, InvoiceStatus
    from app.matching.service import run_matching

    factory = make_session_factory(engine)
    with factory() as session:
        summary = run_matching(session)
        session.commit()
    defective = sum(1 for codes in loaded.labels.values() if codes)
    assert summary.blocked >= defective  # plus the ghost-line invoice added above
    assert summary.posted + summary.blocked == summary.invoices

    with factory() as session:
        blocked = session.scalars(
            select(SupplierInvoiceRow).where(SupplierInvoiceRow.status == "blocked")
        ).all()
        assert all(r.payment_block in {"R", "A"} for r in blocked)
        # A person releases one blocked invoice; a re-run must not overturn that.
        decided = blocked[0]
        decided.status = InvoiceStatus.RELEASED.value
        n_exc = len(decided.exceptions)
        session.commit()
        key = (decided.supplier_invoice, decided.fiscal_year)

    with factory() as session:
        again = run_matching(session)
        session.commit()
        row = session.get(SupplierInvoiceRow, key)
        assert row.status == "released"
        assert len(row.exceptions) == n_exc
        assert again.skipped_decided == 1
        total = session.scalar(select(func.count()).select_from(InvoiceExceptionRow))
        events = session.scalar(
            select(func.count())
            .select_from(AuditEventRow)
            .where(AuditEventRow.action == "matching.run")
        )
    assert total == sum(again.by_code.values()) + n_exc  # re-run replaced, not duplicated
    assert events == 2


def test_migrations_downgrade_and_upgrade_cleanly(engine):
    url = engine.url.render_as_string(hide_password=False)
    engine.dispose()
    cfg = _alembic_config(url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
