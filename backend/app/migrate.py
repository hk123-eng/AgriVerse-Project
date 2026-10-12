"""
Small additive migration for databases created before the access-model change
(account types, farmer verification, plot types). Existing data is kept.

    python -m app.migrate            (from backend/; backs up a SQLite file first)
    python -m app.migrate --check    (only report what is missing)

What it does:
  * creates new tables (verification_requests)
  * adds farmers.account_type        (existing rows -> 'farmer')
  * adds farmers.verification_status (existing rows -> 'unverified': existing farmers must submit a
                                      soil health card before verified-only features open again)
  * adds lands.plot_type             (existing rows -> 'field')

The server refuses to start while columns are missing and prints this command.
Alternative (loses all data): delete backend/backend.db and restart.
"""
import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect, text

NEW_COLUMNS = {
    "farmers": [
        ("account_type", "VARCHAR NOT NULL DEFAULT 'farmer'"),
        ("verification_status", "VARCHAR NOT NULL DEFAULT 'unverified'"),
    ],
    "lands": [
        ("plot_type", "VARCHAR NOT NULL DEFAULT 'field'"),
    ],
}


def missing_columns(engine) -> list[tuple[str, str, str]]:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    missing = []
    for table, cols in NEW_COLUMNS.items():
        if table not in tables:
            continue  # brand-new database: create_all builds the full table
        have = {c["name"] for c in insp.get_columns(table)}
        missing += [(table, name, ddl) for name, ddl in cols if name not in have]
    return missing


def check_schema(engine) -> None:
    missing = missing_columns(engine)
    if missing:
        cols = ", ".join(f"{t}.{c}" for t, c, _ in missing)
        raise RuntimeError(
            f"The database schema is out of date (missing: {cols}). From backend/ run:  python -m app.migrate  "
            "(keeps your data, backs up SQLite first). Or delete backend/backend.db to start empty."
        )


def _sqlite_file(engine) -> Path | None:
    if engine.url.get_backend_name() != "sqlite" or not engine.url.database or engine.url.database == ":memory:":
        return None
    return Path(engine.url.database)


def migrate(engine, backup: bool = True) -> dict:
    from app import models  # noqa: F401 - registers all tables
    from app.database import Base
    from app.routers import farm_context  # noqa: F401 - registers the farm_context table

    backup_path = None
    db_file = _sqlite_file(engine)
    missing = missing_columns(engine)
    if backup and db_file is not None and db_file.exists() and missing:
        backup_path = db_file.with_name(f"{db_file.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(db_file, backup_path)

    Base.metadata.create_all(bind=engine)  # new tables only; never alters existing ones
    with engine.begin() as conn:
        for table, name, ddl in missing:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
    return {"added": [f"{t}.{c}" for t, c, _ in missing], "backup": str(backup_path) if backup_path else None}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.migrate")
    parser.add_argument("--check", action="store_true", help="only report missing columns")
    parser.add_argument("--no-backup", action="store_true", help="do not copy the SQLite file first")
    args = parser.parse_args(argv)

    from app.database import engine
    print(f"Database: {engine.url.render_as_string(hide_password=True)}")
    if args.check:
        missing = missing_columns(engine)
        print("Up to date." if not missing else "Missing: " + ", ".join(f"{t}.{c}" for t, c, _ in missing))
        return 1 if missing else 0
    result = migrate(engine, backup=not args.no_backup)
    if result["backup"]:
        print(f"Backup written: {result['backup']}")
    print("Added columns: " + ", ".join(result["added"]) if result["added"] else "No columns needed adding (schema up to date).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
