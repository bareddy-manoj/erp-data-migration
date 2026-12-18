# Source-to-Target Mapping

Legacy ERP database (SQLite) → normalized target database (PostgreSQL).

Surrogate keys (`*_id`) are generated during migration, ordered by the legacy business code. Business codes are kept as unique columns so every target row can be traced back to its source record.

A record that breaks a rule marked **Reject** is not migrated. It is written to the `migration_reject` table and `reports/rejected_records.csv` with the reason.

## product_category ← ITEM_GRP

| Target column | Source column | Transformation rule |
|---|---|---|
| category_id | (generated) | Sequence 1..n ordered by `GRP_CD` |
| category_code | GRP_CD | Trim spaces |
| category_name | GRP_DESC | Trim; title case (`HOME & KITCHEN` → `Home & Kitchen`) |

## product ← ITEM_MST

| Target column | Source column | Transformation rule |
|---|---|---|
| product_id | (generated) | Sequence 1..n ordered by `ITEM_CD` |
| product_code | ITEM_CD | Trim spaces |
| product_name | ITEM_DESC | Trim trailing spaces; title case, keeping words with digits and acronyms such as USB unchanged (`USB-C CHARGER 25W` → `USB-C Charger 25W`) |
| category_id | GRP_CD | Look up `product_category`. **Reject** if not found (`unknown_category`) |
| unit_price | UNIT_RATE | Text → number. **Reject** if not a number or ≤ 0 (`invalid_price`) |
| is_active | ACTIVE_FLG | `Y` → true, anything else → false |

## branch ← BRANCH_MST

| Target column | Source column | Transformation rule |
|---|---|---|
| branch_id | (generated) | Sequence 1..n ordered by `BR_CD` |
| branch_code | BR_CD | Trim spaces |
| branch_name | BR_NAME | Trim; title case |
| opened_on | OPEN_DT | Text `DD-MM-YYYY` → date; empty if invalid |

## customer ← CUST_MST

| Target column | Source column | Transformation rule |
|---|---|---|
| customer_id | (generated) | Sequence 1..n ordered by `CUST_CD` |
| customer_code | CUST_CD | Trim spaces |
| customer_type | CUST_TYPE | `R` → `Retail`, `W` → `Wholesale`. **Reject** other codes (`unknown_customer_type`) |
| home_branch_id | BR_CD | Look up `branch`. **Reject** if not found (`unknown_branch`) |
| created_on | CREATED_DT | Text `DD-MM-YYYY` → date; empty if invalid |

## sales_order ← SALES_HDR

| Target column | Source column | Transformation rule |
|---|---|---|
| order_id | (generated) | Sequence 1..n ordered by `INV_NO` |
| invoice_number | INV_NO | Trim spaces |
| order_date | INV_DT | Accept `DD-MM-YYYY` and `YYYYMMDD`. **Reject** anything else, e.g. `00-00-0000` (`invalid_date`) |
| customer_id | CUST_CD | Look up `customer`. **Reject** if not found (`unknown_customer`) |
| branch_id | BR_CD | Look up `branch`. **Reject** if not found (`unknown_branch`) |
| payment_method | PAY_MODE | `U` → `UPI`, `C` → `Card`, `K` → `Cash`, `N` → `Net Banking`. **Reject** other codes (`unknown_payment_mode`) |

## sales_order_line ← SALES_DTL

| Target column | Source column | Transformation rule |
|---|---|---|
| order_id | INV_NO | Look up `sales_order`. **Reject** if the invoice was rejected (`parent_order_rejected`) or does not exist (`unknown_order`) |
| line_number | LINE_NO | Copied |
| product_id | ITEM_CD | Look up `product`. **Reject** if not found (`unknown_product`) |
| quantity | QTY | Text → whole number. **Reject** if not a whole number > 0 (`invalid_quantity`) |
| unit_price | RATE | Text → number. **Reject** if not a number > 0 (`invalid_price`) |
| discount_pct | DISC_PCT | Text → number. **Reject** if outside 0–100 (`invalid_discount`) |
| line_amount | (derived) | `quantity × unit_price × (1 − discount_pct / 100)`, rounded to 2 decimals |
