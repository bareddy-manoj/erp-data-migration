# ERP Data Migration: Legacy SQLite to PostgreSQL

A data migration project that moves sales, customer, product and branch data from a legacy ERP-style database into a normalized PostgreSQL schema. It is driven by a documented source-to-target mapping, rejects bad records with reasons instead of guessing, and proves the result with automated reconciliation checks.

```
Legacy ERP (SQLite)  ──►  Extract  ──►  Transform (mapping rules)  ──►  Load (one transaction)  ──►  PostgreSQL
  6 tables, text data                       │                                                         │
                                            └──► migration_reject table + rejected_records.csv        │
                                                                                                      ▼
                                                            Reconciliation checks ──► reconciliation_report.md
```

## Tech stack

- **Python, Pandas**: extract and transform
- **SQLAlchemy**: target schema definition and loading (PostgreSQL; SQLite for tests)
- **PostgreSQL**: target database
- **pytest**: unit and end-to-end tests

## Documentation

| Document | What it covers |
|---|---|
| [Migration plan](docs/migration_plan.md) | Objective, scope, approach, validation, rejects, rollback |
| [Source-to-target mapping](docs/source_to_target_mapping.md) | Every target column, its source column and transformation rule |
| [Target schema DDL](docs/target_schema_postgresql.sql) | PostgreSQL `CREATE TABLE` statements with keys, constraints and indexes |

## The source data

`python -m src.legacy_source` creates a **synthetic** legacy database (fixed random seed) that imitates an old retail ERP. It has 6 tables (`ITEM_GRP`, `ITEM_MST`, `BRANCH_MST`, `CUST_MST`, `SALES_HDR`, `SALES_DTL`) with typical legacy problems:

- numbers and dates stored as text, in two date formats (`05-03-2025` and `20250305`)
- placeholder dates such as `00-00-0000`
- invoices that reference customers or items missing from master data
- zero or negative quantities
- padded, uppercase names (`BASMATI RICE 5KG   `)

## Target data model

```
product_category ─< product ─────────────┐
                                         │
branch ─< customer ─< sales_order ─< sales_order_line
   └──────────────────────┘
```

Surrogate keys, business codes kept as unique columns for traceability, foreign keys, CHECK constraints (positive quantity and price, discount 0–100, valid customer type) and indexes.

## Reconciliation checks

| Check | What it proves |
|---|---|
| Row counts per table | Source rows = migrated + rejected, for all 6 tables |
| Invoice keys | No invoice is lost or invented |
| Total sales amount and quantity | Totals recalculated from the raw source text match the target |
| Referential integrity | No orphan order lines or orders |
| Sample field comparison | 25 random migrated lines match the source field by field |

The run exits with an error code if any check fails, and the tests confirm the checks catch deleted rows and changed amounts.

## Results on the sample data

Tested with SQLite as the target (the same code targets PostgreSQL):

| Source table | Source rows | Migrated | Rejected |
|---|---:|---:|---:|
| SALES_HDR → sales_order | 2,000 | 1,961 | 39 |
| SALES_DTL → sales_order_line | 4,953 | 4,750 | 203 |
| CUST_MST, ITEM_MST, BRANCH_MST, ITEM_GRP | 625 | 625 | 0 |

All 14 reconciliation checks passed. The migrated sales total is Rs. 5,819,544.25, matching the total recalculated from the source.

## How to run

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env          # then set your PostgreSQL password in .env

python -m src.legacy_source     # create the legacy source database
python -m src.migrate           # migrate, reconcile and write the report
python -m pytest                # run the tests (no PostgreSQL needed)
```

Outputs:
- `reports/reconciliation_report.md`: summary and every check with expected and actual values
- `reports/rejected_records.csv`: every record not migrated, with reasons
- `logs/migration.log`: the run log

## Project structure

```
erp-data-migration/
├── docs/
│   ├── migration_plan.md
│   ├── source_to_target_mapping.md
│   └── target_schema_postgresql.sql
├── src/
│   ├── legacy_source.py    # creates the synthetic legacy database
│   ├── extract.py
│   ├── transform.py        # mapping rules and rejects
│   ├── target_schema.py    # target tables, keys, constraints, indexes
│   ├── load.py             # transactional load
│   ├── reconcile.py        # reconciliation checks and report
│   └── migrate.py          # runs the whole migration
├── tests/
└── requirements.txt
```
