# Migration Plan

## Objective

Move sales, customer, product and branch data from a legacy ERP-style database (SQLite, uppercase codes, values stored as text) into a normalized PostgreSQL database, without losing or changing any valid record, and with a full audit trail for records that cannot be migrated.

## Scope

| Legacy table | Target table | Notes |
|---|---|---|
| ITEM_GRP | product_category | Reference data |
| ITEM_MST | product | Reference data |
| BRANCH_MST | branch | Reference data |
| CUST_MST | customer | Master data |
| SALES_HDR | sales_order | Transactions |
| SALES_DTL | sales_order_line | Transactions |

Column-level rules are in [source_to_target_mapping.md](source_to_target_mapping.md). The target DDL is in [target_schema_postgresql.sql](target_schema_postgresql.sql).

## Approach

1. **Profile the source.** Known issues: two date formats (`DD-MM-YYYY` and `YYYYMMDD`), placeholder dates (`00-00-0000`), invoices pointing to customers or items missing from master data, zero or negative quantities, and padded uppercase text.
2. **Design the target.** Third normal form, surrogate keys, business codes kept as unique columns for traceability, and foreign keys, CHECK constraints and indexes.
3. **Extract** every legacy table as-is.
4. **Transform** using the mapping document. Records that break a rule are rejected with a reason instead of being "fixed" by guesswork.
5. **Load** in dependency order (reference data, then master data, then transactions) inside a single transaction. PostgreSQL supports transactional DDL, so a failure leaves the target unchanged.
6. **Reconcile** source against target (see below). The run exits with an error if any check fails.
7. **Review** `reports/reconciliation_report.md` and `reports/rejected_records.csv` with the data owners before sign-off.

## Validation (reconciliation checks)

- **Completeness:** for every table, source rows = migrated rows + rejected rows.
- **Key integrity:** no invoice is lost or invented between source and target.
- **Financial accuracy:** total sales amount and total quantity, recalculated independently from the raw source text, match the target.
- **Referential integrity:** no orphan order lines or orders.
- **Field accuracy:** a random sample of migrated lines matches the source field by field.

## Rejected records

Rejected records are written to the `migration_reject` table and `reports/rejected_records.csv` with the entity, the source key and every reason it failed. A record whose parent was rejected (for example, a line on an invoice with an invalid date) is rejected with `parent_order_rejected`, so totals stay consistent. The data owners decide whether to fix these in the source and re-run.

## Re-running and rollback

The migration is repeatable: each run drops and recreates the target tables, so running it twice never creates duplicates. If a run fails part-way, the load transaction is rolled back.
