"""End-to-end tests: build a small legacy database, migrate it, and reconcile.

These use SQLite as the target so they run without a PostgreSQL server.
"""
import pytest
from sqlalchemy import text

from src.extract import extract
from src.legacy_source import build
from src.load import load, make_engine
from src.reconcile import reconcile
from src.transform import transform


@pytest.fixture
def migrated(tmp_path):
    source_db = tmp_path / "legacy.db"
    build(source_db, num_customers=50, num_invoices=300, seed=3)
    source = extract(source_db)
    tables, rejects = transform(source)
    engine = make_engine(f"sqlite:///{(tmp_path / 'target.db').as_posix()}")
    load(engine, tables, rejects)
    yield source, tables, rejects, engine
    engine.dispose()


def test_every_reconciliation_check_passes(migrated):
    source, _, _, engine = migrated
    checks, summary = reconcile(source, engine)
    failed = [c.name for c in checks if not c.passed]
    assert failed == []
    assert (summary["source_rows"] == summary["migrated"] + summary["rejected"]).all()


def test_broken_source_records_are_rejected_not_loaded(migrated):
    _, tables, rejects, _ = migrated
    assert len(rejects) > 0
    lines = tables["sales_order_line"]
    assert lines["product_id"].isin(tables["product"]["product_id"]).all()
    assert lines["order_id"].isin(tables["sales_order"]["order_id"]).all()
    assert (lines["quantity"] > 0).all()
    assert tables["sales_order"]["order_date"].notna().all()


def test_reconciliation_detects_lost_rows(migrated):
    source, _, _, engine = migrated
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM sales_order_line WHERE line_number = 1 AND order_id <= 5"))
    checks, _ = reconcile(source, engine)
    failed = {c.name for c in checks if not c.passed}
    assert "Row count SALES_DTL = sales_order_line + rejects" in failed
    assert "Total sales amount (Rs.)" in failed


def test_reconciliation_detects_changed_values(migrated):
    source, _, _, engine = migrated
    with engine.begin() as conn:
        conn.execute(text("UPDATE sales_order_line SET line_amount = line_amount + 1 WHERE order_id = 1"))
    checks, _ = reconcile(source, engine)
    assert "Total sales amount (Rs.)" in {c.name for c in checks if not c.passed}
