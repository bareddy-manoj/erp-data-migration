"""Run the full migration: extract -> transform -> load -> reconcile.

Run from the project folder (set TARGET_DB_URL in .env first):
    python -m src.migrate

Exits with code 1 if the migration fails or any reconciliation check fails.
"""
import logging
import os
import sys
import time

from dotenv import load_dotenv

from src import config
from src.extract import extract
from src.load import load, make_engine
from src.reconcile import reconcile, write_report
from src.transform import transform

log = logging.getLogger("migration")


def setup_logging() -> None:
    config.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(config.LOG_FILE, encoding="utf-8")],
    )


def run(target_url: str) -> bool:
    started = time.perf_counter()
    engine = make_engine(target_url)
    target = engine.url.render_as_string(hide_password=True)
    log.info("Migration started: %s -> %s", config.SOURCE_DB.name, target)

    source = extract(config.SOURCE_DB)
    log.info("Extract: %s", {t: len(df) for t, df in source.items()})

    tables, rejects = transform(source)
    log.info("Transform: %d records rejected", len(rejects))
    config.REJECTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    rejects.to_csv(config.REJECTS_FILE, index=False)

    counts = load(engine, tables, rejects)
    log.info("Load: %s", counts)

    checks, summary = reconcile(source, engine)
    for c in checks:
        log.log(logging.INFO if c.passed else logging.ERROR, "%s %s: expected %s, actual %s",
                "PASS" if c.passed else "FAIL", c.name, c.expected, c.actual)
    passed = write_report(config.REPORT_FILE, checks, summary, target)
    engine.dispose()

    log.info("Reconciliation %s. Report: %s", "PASSED" if passed else "FAILED", config.REPORT_FILE.name)
    log.info("Migration finished in %.2f seconds", time.perf_counter() - started)
    return passed


def main() -> None:
    setup_logging()
    load_dotenv()
    target_url = os.getenv("TARGET_DB_URL")
    if not target_url:
        sys.exit("TARGET_DB_URL is not set. Copy .env.example to .env and set your PostgreSQL details.")
    try:
        passed = run(target_url)
    except Exception:
        log.exception("Migration failed; any partial load was rolled back")
        sys.exit(1)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
