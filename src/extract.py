"""Extract step: read every legacy table into a DataFrame, exactly as stored."""
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from src.config import SOURCE_TABLES


def extract(source_db: Path) -> dict[str, pd.DataFrame]:
    if not source_db.exists():
        raise FileNotFoundError(
            f"{source_db} not found. Run 'python -m src.legacy_source' to create it."
        )
    with closing(sqlite3.connect(source_db)) as conn:
        return {table: pd.read_sql_query(f"SELECT * FROM {table}", conn) for table in SOURCE_TABLES}
