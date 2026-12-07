#!/usr/bin/env python3
"""Add the tool spare parts catalog to an existing FactoryOS SQLite database."""
import argparse
from datetime import datetime
import sqlite3
import sys
from pathlib import Path

from sqlalchemy import inspect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from factoryos.extensions import db
from factoryos.modules.masterdata.tools.models import ToolSparePart
from factoryos.modules.masterdata.tools.spare_parts import canonical_category


def run_upgrade(check_only=False, backup=False):
    inspector = inspect(db.engine)
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Dieses Upgrade erwartet SQLite.")
    if not inspector.has_table("tools"):
        raise RuntimeError("Werkzeugtabelle fehlt. Bitte das bestehende FactoryOS-Verzeichnis prüfen.")

    table = ToolSparePart.__table__
    add_quantity = False
    if inspector.has_table(table.name):
        columns = {column["name"] for column in inspector.get_columns(table.name)}
        missing = set(table.columns.keys()) - columns
        add_quantity = missing == {"quantity_per_change"}
        if missing and not add_quantity:
            raise RuntimeError("Vorhandene Ersatzteiltabelle ist nicht kompatibel.")
    if check_only:
        print("Datenbankstruktur für Werkzeug-Ersatzteile geprüft.")
        return

    if backup:
        database = db.engine.url.database
        if not database or not Path(database).is_file():
            raise RuntimeError("Die FactoryOS-Datenbankdatei wurde nicht gefunden.")
        folder = Path(database).resolve().parent / "backups"
        folder.mkdir(mode=0o700, exist_ok=True)
        target = folder / f"before_tool_spare_parts_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
        target.touch(mode=0o600, exist_ok=False)
        source = db.engine.raw_connection()
        try:
            with sqlite3.connect(target) as destination:
                source.driver_connection.backup(destination)
        finally:
            source.close()
        print(f"Datenbanksicherung: {target}")

    with db.engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        table.create(bind=connection, checkfirst=True)
        if add_quantity:
            connection.exec_driver_sql(
                "ALTER TABLE tool_spare_parts ADD COLUMN quantity_per_change INTEGER CHECK (quantity_per_change > 0)"
            )
        categories = connection.execute(table.select().with_only_columns(table.c.category).distinct()).scalars().all()
        normalized = 0
        for category in categories:
            canonical = canonical_category(category)
            if canonical != category:
                result = connection.execute(
                    table.update().where(table.c.category == category)
                    .values(category=canonical, version=table.c.version + 1)
                )
                normalized += result.rowcount
        connection.exec_driver_sql("""
            CREATE TRIGGER IF NOT EXISTS preserve_tool_spare_parts
            BEFORE DELETE ON tools
            WHEN EXISTS (SELECT 1 FROM tool_spare_parts WHERE tool_id = OLD.id)
            BEGIN
                SELECT RAISE(ABORT, 'Werkzeug hat Ersatzteile');
            END
        """)
        connection.exec_driver_sql("""
            CREATE TRIGGER IF NOT EXISTS require_tool_for_spare_part
            BEFORE INSERT ON tool_spare_parts
            WHEN NOT EXISTS (SELECT 1 FROM tools WHERE id = NEW.tool_id)
            BEGIN
                SELECT RAISE(ABORT, 'Werkzeug fuer Ersatzteil fehlt');
            END
        """)
    print(f"Werkzeug-Ersatzteile eingerichtet. Kategorien vereinheitlicht: {normalized}.")


if __name__ == "__main__":
    from factoryos import create_app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--backup", action="store_true")
    options = parser.parse_args()
    with create_app().app_context():
        run_upgrade(check_only=options.check, backup=options.backup)
