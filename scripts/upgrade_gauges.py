"""Additive SQLite-Erweiterung für Messmittel. Bestehende Datensätze bleiben erhalten."""
import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from factoryos.extensions import db
from factoryos.modules.quality.gauges.models import Gauge, GaugeCalibration, GaugeGroup

COLUMNS = {
    "gauge_group": {},
    "gauge": {"group_code": "VARCHAR(3)", "variant": "VARCHAR(10)",
              "internal_interval": "INTEGER", "internal_last": "DATE",
              "internal_due": "DATE", "internal_failed": "BOOLEAN",
              "external_interval": "INTEGER", "external_last": "DATE",
              "external_due": "DATE", "external_failed": "BOOLEAN",
              "measuring_range": "VARCHAR(100)", "resolution": "VARCHAR(100)",
              "comment": "TEXT", "revision": "INTEGER NOT NULL DEFAULT 1"},
    "gauge_calibration": {"inspection_scope": "VARCHAR(10)", "interval_months": "INTEGER",
                          "laboratory": "VARCHAR(150)", "recorded_by": "VARCHAR(100)",
                          "certificate_size": "INTEGER", "certificate_pdf": "BLOB"},
}


def run_upgrade(check_only=False):
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Dieser Installer ist für SQLite vorgesehen.")
    with db.engine.begin() as conn:
        if not check_only:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        inspector = inspect(conn)
        for name in ("users", "change_logs", "qm_gauge_checks"):
            if not inspector.has_table(name):
                raise RuntimeError(f"FactoryOS-Tabelle {name} fehlt. Installation prüfen.")
        for model in (Gauge, GaugeCalibration, GaugeGroup):
            table = model.__table__
            if not inspector.has_table(table.name):
                if not check_only:
                    table.create(conn)
                continue
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            missing = set(table.c.keys()) - existing
            if missing - COLUMNS[table.name].keys():
                raise RuntimeError(f"Unbekannter Tabellenstand für {table.name}.")
            if not check_only:
                for column in sorted(missing):
                    sql_type = COLUMNS[table.name][column]
                    conn.exec_driver_sql(f'ALTER TABLE "{table.name}" ADD COLUMN "{column}" {sql_type}')
    print("Messmittel geprüft." if check_only else "Messmittelverwaltung eingerichtet.")


if __name__ == "__main__":
    from factoryos import create_app
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with create_app().app_context():
        run_upgrade(args.check)
