"""Load step: create the target schema and load every table in one transaction.

If anything fails, the transaction is rolled back and the target is left unchanged.
"""
import pandas as pd
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url

from src.target_schema import LOAD_ORDER, metadata, migration_reject


def make_engine(url: str) -> Engine:
    """Create a database engine. For PostgreSQL, create the target database if it doesn't exist."""
    parsed = make_url(url)
    if parsed.get_backend_name() == "postgresql":
        admin = create_engine(parsed.set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": parsed.database}
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
        admin.dispose()

    engine = create_engine(parsed)
    if parsed.get_backend_name() == "sqlite":
        # SQLite only enforces foreign keys when asked to.
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys = ON")
    return engine


def to_records(df: pd.DataFrame) -> list[dict]:
    """Convert a DataFrame to plain Python values the database driver understands."""
    def plain(value):
        if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
            return None
        if isinstance(value, pd.Timestamp):
            return value.date()
        if hasattr(value, "item"):  # numpy number or bool
            return value.item()
        return value

    return [{k: plain(v) for k, v in row.items()} for row in df.to_dict("records")]


def load(engine: Engine, tables: dict[str, pd.DataFrame], rejects: pd.DataFrame) -> dict[str, int]:
    with engine.begin() as conn:
        metadata.drop_all(conn)
        metadata.create_all(conn)
        for name in LOAD_ORDER:
            records = to_records(tables[name])
            if records:
                conn.execute(metadata.tables[name].insert(), records)
        if len(rejects):
            conn.execute(migration_reject.insert(), to_records(rejects))
    return {name: len(tables[name]) for name in LOAD_ORDER}
