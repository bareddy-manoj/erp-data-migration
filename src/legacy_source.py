"""Create the legacy source database: a synthetic, ERP-style SQLite database.

It imitates an old retail billing/ERP system: uppercase codes and names, numbers
and dates stored as text, two date formats (the system switched format at some
point), and a few broken records (unknown customers and items, invalid dates and
quantities). All data is randomly generated with a fixed seed.

Run from the project folder:
    python -m src.legacy_source
"""
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from src import config

SCHEMA = """
CREATE TABLE ITEM_GRP (
    GRP_CD   TEXT PRIMARY KEY,
    GRP_DESC TEXT
);
CREATE TABLE ITEM_MST (
    ITEM_CD    TEXT PRIMARY KEY,
    ITEM_DESC  TEXT,
    GRP_CD     TEXT,
    UNIT_RATE  TEXT,
    ACTIVE_FLG TEXT
);
CREATE TABLE BRANCH_MST (
    BR_CD   TEXT PRIMARY KEY,
    BR_NAME TEXT,
    OPEN_DT TEXT
);
CREATE TABLE CUST_MST (
    CUST_CD    TEXT PRIMARY KEY,
    CUST_TYPE  TEXT,
    BR_CD      TEXT,
    CREATED_DT TEXT
);
CREATE TABLE SALES_HDR (
    INV_NO   TEXT PRIMARY KEY,
    INV_DT   TEXT,
    CUST_CD  TEXT,
    BR_CD    TEXT,
    PAY_MODE TEXT
);
CREATE TABLE SALES_DTL (
    INV_NO   TEXT,
    LINE_NO  INTEGER,
    ITEM_CD  TEXT,
    QTY      TEXT,
    RATE     TEXT,
    DISC_PCT TEXT,
    PRIMARY KEY (INV_NO, LINE_NO)
);
"""

GROUPS = [
    ("BEV", "BEVERAGES"),
    ("CLO", "CLOTHING"),
    ("ELE", "ELECTRONICS"),
    ("GRC", "GROCERIES"),
    ("HMK", "HOME & KITCHEN"),
]
# (code, description, group, rate, active flag)
ITEMS = [
    ("IT001", "BASMATI RICE 5KG", "GRC", 649, "Y"),
    ("IT002", "SUNFLOWER OIL 1L", "GRC", 165, "Y"),
    ("IT003", "TOOR DAL 1KG", "GRC", 172, "Y"),
    ("IT004", "GREEN TEA 100 BAGS", "BEV", 299, "Y"),
    ("IT005", "INSTANT COFFEE 200G", "BEV", 545, "Y"),
    ("IT006", "BLUETOOTH EARPHONES", "ELE", 1299, "Y"),
    ("IT007", "USB-C CHARGER 25W", "ELE", 799, "Y"),
    ("IT008", "POWER BANK 10000MAH", "ELE", 1099, "N"),
    ("IT009", "COTTON T-SHIRT", "CLO", 399, "Y"),
    ("IT010", "DENIM JEANS", "CLO", 1199, "Y"),
    ("IT011", "STEEL WATER BOTTLE 1L", "HMK", 449, "Y"),
    ("IT012", "NON-STICK TAWA", "HMK", 899, "Y"),
]
BRANCHES = [
    ("VJA", "VIJAYAWADA"), ("GNT", "GUNTUR"), ("VSP", "VISAKHAPATNAM"), ("TPT", "TIRUPATI"),
    ("KDP", "KADAPA"), ("NLR", "NELLORE"), ("KNL", "KURNOOL"), ("RJY", "RAJAHMUNDRY"),
]
PAY_MODES = ["U", "C", "K", "N"]  # UPI, Card, Cash, Net banking
DISCOUNTS = ["0", "0", "0", "5", "10"]


def random_day(rng: random.Random, start: date, days: int) -> date:
    return start + timedelta(days=rng.randrange(days))


def legacy_invoice_date(rng: random.Random, d: date) -> str:
    roll = rng.random()
    if roll < 0.01:
        return "00-00-0000"          # invalid placeholder used by the old system
    if roll < 0.15:
        return d.strftime("%Y%m%d")  # newer format after a system upgrade
    return d.strftime("%d-%m-%Y")


def build(path: Path, num_customers: int = 600, num_invoices: int = 2000, seed: int = 7) -> dict:
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    customers = [f"CUST{n:05d}" for n in range(1, num_customers + 1)]
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA)
        conn.executemany("INSERT INTO ITEM_GRP VALUES (?, ?)", GROUPS)
        conn.executemany(
            "INSERT INTO ITEM_MST VALUES (?, ?, ?, ?, ?)",
            [(c, d + " " * rng.randint(0, 4), g, f"{r:.2f}", a) for c, d, g, r, a in ITEMS],
        )
        conn.executemany(
            "INSERT INTO BRANCH_MST VALUES (?, ?, ?)",
            [(c, n, random_day(rng, date(2015, 1, 1), 2900).strftime("%d-%m-%Y")) for c, n in BRANCHES],
        )
        conn.executemany(
            "INSERT INTO CUST_MST VALUES (?, ?, ?, ?)",
            [
                (
                    code,
                    rng.choices(["R", "W"], weights=[85, 15])[0],
                    rng.choice(BRANCHES)[0],
                    random_day(rng, date(2019, 1, 1), 2000).strftime("%d-%m-%Y"),
                )
                for code in customers
            ],
        )

        headers, lines = [], []
        for n in range(1, num_invoices + 1):
            invoice = f"INV{n:06d}"
            customer = rng.choice(customers)
            if rng.random() < 0.01:
                customer = f"CUST{rng.randint(90000, 99999)}"  # customer missing from master data
            headers.append((
                invoice,
                legacy_invoice_date(rng, random_day(rng, date(2025, 1, 1), 365)),
                customer,
                rng.choice(BRANCHES)[0],
                rng.choice(PAY_MODES),
            ))
            for line_no in range(1, rng.randint(1, 4) + 1):
                code, _, _, rate, _ = rng.choice(ITEMS)
                if rng.random() < 0.01:
                    code = "IT999"  # item missing from master data
                qty = str(rng.choices([1, 2, 3, 4, 5], weights=[50, 25, 12, 8, 5])[0])
                if rng.random() < 0.015:
                    qty = rng.choice(["0", "-1"])
                lines.append((invoice, line_no, code, qty, f"{rate:.2f}", rng.choice(DISCOUNTS)))

        conn.executemany("INSERT INTO SALES_HDR VALUES (?, ?, ?, ?, ?)", headers)
        conn.executemany("INSERT INTO SALES_DTL VALUES (?, ?, ?, ?, ?, ?)", lines)
    conn.close()

    return {"customers": len(customers), "invoices": len(headers), "invoice_lines": len(lines)}


if __name__ == "__main__":
    counts = build(config.SOURCE_DB)
    print(f"Created {config.SOURCE_DB.name}: {counts}")
