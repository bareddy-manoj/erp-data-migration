"""Unit tests for the transformation rules. Run from the project folder: python -m pytest"""
import pandas as pd

from src.transform import clean_name, parse_legacy_date, split_valid


def test_clean_name_title_cases_but_keeps_codes():
    assert clean_name("BASMATI RICE 5KG   ") == "Basmati Rice 5KG"
    assert clean_name("USB-C CHARGER 25W") == "USB-C Charger 25W"
    assert clean_name("NON-STICK TAWA") == "Non-Stick Tawa"
    assert clean_name("HOME & KITCHEN") == "Home & Kitchen"
    assert clean_name(None) is None


def test_parse_legacy_date_accepts_both_formats():
    result = parse_legacy_date(pd.Series(["05-03-2025", "20250305", "00-00-0000", None]))
    assert result.iloc[0] == pd.Timestamp("2025-03-05")
    assert result.iloc[1] == pd.Timestamp("2025-03-05")
    assert result.iloc[2:].isna().all()


def test_split_valid_collects_every_reason():
    df = pd.DataFrame({"qty": [1, 0, -1], "price": [10, 10, None]})
    kept, rejects = split_valid(df, {
        "invalid_quantity": df["qty"] <= 0,
        "invalid_price": df["price"].isna(),
    }, "line", pd.Series(["A", "B", "C"]))
    assert len(kept) == 1
    assert dict(zip(rejects["source_key"], rejects["reason"])) == {
        "B": "invalid_quantity",
        "C": "invalid_quantity;invalid_price",
    }
    assert set(rejects["entity"]) == {"line"}
