"""File locations and source table names used by the migration."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

SOURCE_DB = PROJECT_ROOT / "data" / "source" / "legacy_erp.db"
REPORT_FILE = PROJECT_ROOT / "reports" / "reconciliation_report.md"
REJECTS_FILE = PROJECT_ROOT / "reports" / "rejected_records.csv"
LOG_FILE = PROJECT_ROOT / "logs" / "migration.log"

SOURCE_TABLES = ["ITEM_GRP", "ITEM_MST", "BRANCH_MST", "CUST_MST", "SALES_HDR", "SALES_DTL"]

# Target table -> the legacy table it is migrated from.
ENTITY_SOURCES = {
    "product_category": "ITEM_GRP",
    "product": "ITEM_MST",
    "branch": "BRANCH_MST",
    "customer": "CUST_MST",
    "sales_order": "SALES_HDR",
    "sales_order_line": "SALES_DTL",
}
