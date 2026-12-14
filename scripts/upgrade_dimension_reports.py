#!/usr/bin/env python3
"""Create or upgrade the Maßbericht tables."""
import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from factoryos.extensions import db
from factoryos.modules.dimension_reports.models import DimensionReport, DimensionResult
from factoryos.modules.dimension_reports.service import pdf_renderer_path


def run_upgrade(check_only=False):
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Dieser Installer ist für die bestehende SQLite-Installation vorgesehen.")
    tables = [DimensionReport.__table__, DimensionResult.__table__]
    inspector = inspect(db.engine)
    if not inspector.has_table("users"):
        raise RuntimeError("Datenbank der FactoryOS-Installation nicht gefunden.")
    report_columns_to_add = set()
    for table in tables:
        if inspector.has_table(table.name):
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            missing = set(table.c.keys()) - existing
            if table is DimensionReport.__table__ and missing <= {"article_name", "sample_count", "drawing_width", "drawing_height"}:
                report_columns_to_add = missing
            elif missing:
                raise RuntimeError(f"Unvollständige Tabelle: {table.name}")
    if not check_only:
        with db.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            db.metadata.create_all(connection, tables=tables)
            if "article_name" in report_columns_to_add:
                connection.exec_driver_sql("ALTER TABLE qm_dimension_reports ADD COLUMN article_name VARCHAR(200)")
            for column in ("drawing_width", "drawing_height"):
                if column in report_columns_to_add:
                    connection.exec_driver_sql(f"ALTER TABLE qm_dimension_reports ADD COLUMN {column} INTEGER")
            if "sample_count" in report_columns_to_add:
                connection.exec_driver_sql(
                    "ALTER TABLE qm_dimension_reports ADD COLUMN sample_count INTEGER NOT NULL "
                    "DEFAULT 1 CHECK (sample_count BETWEEN 1 AND 30)"
                )
                connection.exec_driver_sql("""
                    UPDATE qm_dimension_reports AS report
                    SET sample_count = min(30, max(1, coalesce((
                        SELECT max(json_array_length(result.readings))
                        FROM qm_dimension_report_results AS result WHERE result.report_id = report.id
                    ), 1)))
                """)
    print("Maßberichte: Datenbankstruktur geprüft." if check_only else "Maßberichte eingerichtet.")


if __name__ == "__main__":
    from factoryos import create_app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    if options.check:
        try:
            pdf_renderer_path()
        except ValueError as error:
            parser.error(str(error))
    with create_app().app_context():
        run_upgrade(check_only=options.check)
