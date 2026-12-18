"""Transform step: apply the source-to-target mapping (docs/source_to_target_mapping.md).

Returns the target tables as DataFrames plus one DataFrame of rejected source
records (entity, source_key, reason).
"""
import pandas as pd

PAYMENT_METHODS = {"U": "UPI", "C": "Card", "K": "Cash", "N": "Net Banking"}
CUSTOMER_TYPES = {"R": "Retail", "W": "Wholesale"}
KEEP_UPPERCASE = {"USB", "UPI"}


def clean_name(value) -> str | None:
    """Trim and title-case a legacy UPPERCASE name, keeping codes like 5KG, 25W and USB."""
    if value is None or pd.isna(value):
        return None

    def fix(part: str) -> str:
        if part in KEEP_UPPERCASE or not part.isalpha():
            return part
        return part.capitalize()

    words = str(value).split()
    return " ".join("-".join(fix(p) for p in word.split("-")) for word in words) or None


def parse_legacy_date(values: pd.Series) -> pd.Series:
    """Accept DD-MM-YYYY and YYYYMMDD. Anything else becomes missing (NaT)."""
    text = values.astype("string").str.strip()
    day_first = pd.to_datetime(text, format="%d-%m-%Y", errors="coerce")
    compact = pd.to_datetime(text, format="%Y%m%d", errors="coerce")
    return day_first.fillna(compact)


def to_number(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values.astype("string").str.strip(), errors="coerce")


def split_valid(df: pd.DataFrame, checks: dict, entity: str, keys: pd.Series):
    """Keep rows that pass every check; return the rest as reject records with reasons."""
    reasons = pd.Series("", index=df.index, dtype=object)
    for reason, failed in checks.items():
        failed = failed.fillna(False).astype(bool)
        reasons[failed] = reasons[failed] + reason + ";"
    reasons = reasons.str.rstrip(";")
    bad = reasons != ""
    rejects = pd.DataFrame({
        "entity": entity,
        "source_key": keys[bad].astype(str).to_numpy(),
        "reason": reasons[bad].to_numpy(),
    })
    return df.loc[~bad].copy(), rejects


def add_ids(df: pd.DataFrame, id_column: str, sort_by: str) -> pd.DataFrame:
    df = df.sort_values(sort_by).reset_index(drop=True)
    df.insert(0, id_column, range(1, len(df) + 1))
    return df


def lookup(codes: pd.Series, table: pd.DataFrame, code_column: str, id_column: str) -> pd.Series:
    return codes.map(dict(zip(table[code_column], table[id_column])))


def transform(src: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    rejects = []

    # product_category <- ITEM_GRP
    grp = src["ITEM_GRP"]
    categories = add_ids(pd.DataFrame({
        "category_code": grp["GRP_CD"].str.strip(),
        "category_name": grp["GRP_DESC"].map(clean_name),
    }), "category_id", "category_code")

    # product <- ITEM_MST
    items = src["ITEM_MST"]
    products = pd.DataFrame({
        "product_code": items["ITEM_CD"].str.strip(),
        "product_name": items["ITEM_DESC"].map(clean_name),
        "category_id": lookup(items["GRP_CD"].str.strip(), categories, "category_code", "category_id"),
        "unit_price": to_number(items["UNIT_RATE"]),
        "is_active": items["ACTIVE_FLG"].str.strip().str.upper().eq("Y"),
    })
    products, rej = split_valid(products, {
        "unknown_category": products["category_id"].isna(),
        "invalid_price": products["unit_price"].isna() | (products["unit_price"] <= 0),
    }, "product", products["product_code"])
    rejects.append(rej)
    products = add_ids(products, "product_id", "product_code")
    products["category_id"] = products["category_id"].astype(int)

    # branch <- BRANCH_MST
    br = src["BRANCH_MST"]
    branches = add_ids(pd.DataFrame({
        "branch_code": br["BR_CD"].str.strip(),
        "branch_name": br["BR_NAME"].map(clean_name),
        "opened_on": parse_legacy_date(br["OPEN_DT"]),
    }), "branch_id", "branch_code")

    # customer <- CUST_MST
    cust = src["CUST_MST"]
    customers = pd.DataFrame({
        "customer_code": cust["CUST_CD"].str.strip(),
        "customer_type": cust["CUST_TYPE"].str.strip().map(CUSTOMER_TYPES),
        "home_branch_id": lookup(cust["BR_CD"].str.strip(), branches, "branch_code", "branch_id"),
        "created_on": parse_legacy_date(cust["CREATED_DT"]),
    })
    customers, rej = split_valid(customers, {
        "unknown_customer_type": customers["customer_type"].isna(),
        "unknown_branch": customers["home_branch_id"].isna(),
    }, "customer", customers["customer_code"])
    rejects.append(rej)
    customers = add_ids(customers, "customer_id", "customer_code")
    customers["home_branch_id"] = customers["home_branch_id"].astype(int)

    # sales_order <- SALES_HDR
    hdr = src["SALES_HDR"]
    orders = pd.DataFrame({
        "invoice_number": hdr["INV_NO"].str.strip(),
        "order_date": parse_legacy_date(hdr["INV_DT"]),
        "customer_id": lookup(hdr["CUST_CD"].str.strip(), customers, "customer_code", "customer_id"),
        "branch_id": lookup(hdr["BR_CD"].str.strip(), branches, "branch_code", "branch_id"),
        "payment_method": hdr["PAY_MODE"].str.strip().map(PAYMENT_METHODS),
    })
    orders, order_rejects = split_valid(orders, {
        "invalid_date": orders["order_date"].isna(),
        "unknown_customer": orders["customer_id"].isna(),
        "unknown_branch": orders["branch_id"].isna(),
        "unknown_payment_mode": orders["payment_method"].isna(),
    }, "sales_order", orders["invoice_number"])
    rejects.append(order_rejects)
    orders = add_ids(orders, "order_id", "invoice_number")
    orders[["customer_id", "branch_id"]] = orders[["customer_id", "branch_id"]].astype(int)

    # sales_order_line <- SALES_DTL
    dtl = src["SALES_DTL"]
    invoice = dtl["INV_NO"].str.strip()
    rejected_invoices = set(order_rejects["source_key"])
    lines = pd.DataFrame({
        "order_id": lookup(invoice, orders, "invoice_number", "order_id"),
        "line_number": dtl["LINE_NO"].astype(int),
        "product_id": lookup(dtl["ITEM_CD"].str.strip(), products, "product_code", "product_id"),
        "quantity": to_number(dtl["QTY"]),
        "unit_price": to_number(dtl["RATE"]),
        "discount_pct": to_number(dtl["DISC_PCT"]),
    })
    in_rejected_order = invoice.isin(rejected_invoices)
    lines, rej = split_valid(lines, {
        "parent_order_rejected": in_rejected_order,
        "unknown_order": lines["order_id"].isna() & ~in_rejected_order,
        "unknown_product": lines["product_id"].isna(),
        "invalid_quantity": lines["quantity"].isna() | (lines["quantity"] <= 0) | (lines["quantity"] % 1 != 0),
        "invalid_price": lines["unit_price"].isna() | (lines["unit_price"] <= 0),
        "invalid_discount": lines["discount_pct"].isna()
                            | (lines["discount_pct"] < 0) | (lines["discount_pct"] > 100),
    }, "sales_order_line", invoice + "/" + dtl["LINE_NO"].astype(str))
    rejects.append(rej)
    lines[["order_id", "product_id", "quantity"]] = lines[["order_id", "product_id", "quantity"]].astype(int)
    lines["line_amount"] = (
        lines["quantity"] * lines["unit_price"] * (1 - lines["discount_pct"] / 100)
    ).round(2)
    lines = lines.sort_values(["order_id", "line_number"]).reset_index(drop=True)

    tables = {
        "product_category": categories,
        "product": products,
        "branch": branches,
        "customer": customers,
        "sales_order": orders,
        "sales_order_line": lines,
    }
    return tables, pd.concat(rejects, ignore_index=True)
