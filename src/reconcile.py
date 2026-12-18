"""Reconciliation: prove the target matches the source after migration.

Every check compares a value calculated from the legacy source with the same
value queried from the target database. The migration only counts as
successful if every check passes.
"""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import ENTITY_SOURCES

AMOUNT_TOLERANCE = 0.01
SAMPLE_SIZE = 25


@dataclass
class Check:
    name: str
    expected: object
    actual: object
    passed: bool


def query(engine: Engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql_query(text(sql), conn)


def scalar(engine: Engine, sql: str):
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar()


def reconcile(src: dict[str, pd.DataFrame], engine: Engine) -> tuple[list[Check], pd.DataFrame]:
    checks: list[Check] = []
    rejects = query(engine, "SELECT entity, source_key, reason FROM migration_reject")

    # 1. Row counts: every source record is either migrated or rejected.
    summary = []
    for entity, source_table in ENTITY_SOURCES.items():
        source_rows = len(src[source_table])
        migrated = scalar(engine, f"SELECT COUNT(*) FROM {entity}")
        rejected = int((rejects["entity"] == entity).sum())
        summary.append({"entity": entity, "source_table": source_table, "source_rows": source_rows,
                        "migrated": migrated, "rejected": rejected})
        checks.append(Check(f"Row count {source_table} = {entity} + rejects",
                            source_rows, migrated + rejected, source_rows == migrated + rejected))

    # 2. Business keys: no invoice is lost or invented.
    source_invoices = set(src["SALES_HDR"]["INV_NO"].str.strip())
    target_invoices = set(query(engine, "SELECT invoice_number FROM sales_order")["invoice_number"])
    rejected_invoices = set(rejects.loc[rejects["entity"] == "sales_order", "source_key"])
    missing = len(source_invoices - target_invoices - rejected_invoices)
    extra = len(target_invoices - source_invoices)
    checks.append(Check("Invoices missing from target and rejects", 0, missing, missing == 0))
    checks.append(Check("Invoices in target but not in source", 0, extra, extra == 0))

    # 3. Financial totals, recalculated independently from the raw source text.
    dtl = src["SALES_DTL"].copy()
    dtl["key"] = dtl["INV_NO"].str.strip() + "/" + dtl["LINE_NO"].astype(str)
    rejected_lines = set(rejects.loc[rejects["entity"] == "sales_order_line", "source_key"])
    valid = dtl[~dtl["key"].isin(rejected_lines)]
    qty = pd.to_numeric(valid["QTY"])
    amount = (qty * pd.to_numeric(valid["RATE"]) * (1 - pd.to_numeric(valid["DISC_PCT"]) / 100)).round(2)
    expected_amount = round(float(amount.sum()), 2)
    actual_amount = round(float(scalar(engine, "SELECT SUM(line_amount) FROM sales_order_line") or 0), 2)
    checks.append(Check("Total sales amount (Rs.)", expected_amount, actual_amount,
                        abs(expected_amount - actual_amount) <= AMOUNT_TOLERANCE))
    expected_qty = int(qty.sum())
    actual_qty = int(scalar(engine, "SELECT SUM(quantity) FROM sales_order_line") or 0)
    checks.append(Check("Total quantity sold", expected_qty, actual_qty, expected_qty == actual_qty))

    # 4. Referential integrity: no orphan rows in the target.
    for name, sql in {
        "Order lines without an order": "SELECT COUNT(*) FROM sales_order_line l "
                                        "LEFT JOIN sales_order o ON o.order_id = l.order_id WHERE o.order_id IS NULL",
        "Order lines without a product": "SELECT COUNT(*) FROM sales_order_line l "
                                         "LEFT JOIN product p ON p.product_id = l.product_id WHERE p.product_id IS NULL",
        "Orders without a customer": "SELECT COUNT(*) FROM sales_order o "
                                     "LEFT JOIN customer c ON c.customer_id = o.customer_id WHERE c.customer_id IS NULL",
    }.items():
        orphans = scalar(engine, sql)
        checks.append(Check(name, 0, orphans, orphans == 0))

    # 5. Sample check: compare random migrated lines field by field with the source.
    target_lines = query(engine, """
        SELECT o.invoice_number, l.line_number, p.product_code, l.quantity, l.unit_price, l.discount_pct
        FROM sales_order_line l
        JOIN sales_order o ON o.order_id = l.order_id
        JOIN product p ON p.product_id = l.product_id
    """)
    sample = target_lines.sample(n=min(SAMPLE_SIZE, len(target_lines)), random_state=1)
    source_by_key = dtl.set_index("key")
    mismatches = 0
    for row in sample.itertuples():
        s = source_by_key.loc[f"{row.invoice_number}/{row.line_number}"]
        same = (
            s["ITEM_CD"].strip() == row.product_code
            and float(s["QTY"]) == row.quantity
            and abs(float(s["RATE"]) - row.unit_price) <= AMOUNT_TOLERANCE
            and abs(float(s["DISC_PCT"]) - row.discount_pct) <= AMOUNT_TOLERANCE
        )
        mismatches += 0 if same else 1
    checks.append(Check(f"Field mismatches in {len(sample)} sampled lines", 0, mismatches, mismatches == 0))

    return checks, pd.DataFrame(summary)


def write_report(path: Path, checks: list[Check], summary: pd.DataFrame, target: str) -> bool:
    passed = all(c.passed for c in checks)
    lines = [
        "# Migration Reconciliation Report",
        "",
        f"- **Run at:** {datetime.now():%Y-%m-%d %H:%M:%S}",
        f"- **Target:** `{target}`",
        f"- **Result:** {'PASSED' if passed else 'FAILED'} "
        f"({sum(c.passed for c in checks)} of {len(checks)} checks passed)",
        "",
        "## Records by entity",
        "",
        "| Source table | Target table | Source rows | Migrated | Rejected |",
        "|---|---|---:|---:|---:|",
    ]
    for r in summary.itertuples():
        lines.append(f"| {r.source_table} | {r.entity} | {r.source_rows} | {r.migrated} | {r.rejected} |")
    lines += ["", "## Checks", "", "| Check | Expected | Actual | Status |", "|---|---:|---:|---|"]
    for c in checks:
        lines.append(f"| {c.name} | {c.expected} | {c.actual} | {'PASS' if c.passed else 'FAIL'} |")
    lines += ["", "Rejected records and reasons: `reports/rejected_records.csv`", ""]

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return passed
