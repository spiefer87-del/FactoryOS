#!/usr/bin/env python3
"""Add the two independent Maßbericht tables."""
import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from factoryos.extensions import db
from factoryos.modules.dimension_reports.models import DimensionReport, DimensionResult


def run_upgrade(check_only=False):
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Dieser Installer ist für die bestehende SQLite-Installation vorgesehen.")
    tables = [DimensionReport.__table__, DimensionResult.__table__]
    inspector = inspect(db.engine)
    if not inspector.has_table("users"):
        raise RuntimeError("Datenbank der FactoryOS-Installation nicht gefunden.")
    for table in tables:
        if inspector.has_table(table.name):
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            if not set(table.c.keys()).issubset(existing):
                raise RuntimeError(f"Unvollständige Tabelle: {table.name}")
    if not check_only:
        with db.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            db.metadata.create_all(connection, tables=tables)
    print("Maßberichte: Datenbankstruktur geprüft." if check_only else "Maßberichte eingerichtet.")


if __name__ == "__main__":
    from factoryos import create_app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    with create_app().app_context():
        run_upgrade(check_only=options.check)
