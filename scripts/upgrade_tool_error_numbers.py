"""Install the additive SQLite FM ledger. Never renumber or rewrite an existing report."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from factoryos.modules.tool_errors.models import ToolErrorNumber
from factoryos.modules.tool_errors.services.numbering import parse_number

LEDGER = ToolErrorNumber.__table__
# Logs use "FM26-001 (W123)" and "FM26-001 Rev. 2 (W123)".
SUFFIX = re.compile(r"(?:\s+Rev\.\s+[0-9]+)?\s+\(.*\)$", re.I)


def inspect_schema(conn):
    inspector = inspect(conn)
    for table, columns in (
        ("tool_errors", {"id", "error_no", "revision"}),
        ("change_logs", {"entity_type", "action", "entity_name"}),
        ("record_edit_lock", {"kind", "target"}),
    ):
        if not inspector.has_table(table) or not columns.issubset(
                {c["name"] for c in inspector.get_columns(table)}):
            raise RuntimeError(f"FactoryOS 1.10.1 erforderlich. Bitte {table} prüfen.")
    if inspector.has_table(LEDGER.name):
        pk = inspector.get_pk_constraint(LEDGER.name)["constrained_columns"]
        if pk != ["year_code", "serial"]:
            raise RuntimeError("Die Tabelle tool_error_numbers hat einen unerwarteten Schlüssel.")


def historical_numbers(conn):
    active = conn.exec_driver_sql("SELECT DISTINCT error_no FROM tool_errors")
    numbers = {parse_number(row[0]) for row in active}
    history = conn.exec_driver_sql("""
        SELECT DISTINCT entity_name FROM change_logs
        WHERE entity_type='tool_error' AND action IN ('create','import','revision_create','update')
          AND entity_name LIKE 'FM%'
    """)
    numbers.update(parse_number(SUFFIX.sub("", row[0])) for row in history)
    numbers.discard(None)
    return numbers


def upgrade(engine, check_only=False):
    if engine.dialect.name != "sqlite":
        raise RuntimeError("Diese Einrichtung benötigt SQLite.")
    with engine.begin() as conn:
        if not check_only:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        inspect_schema(conn)
        numbers = historical_numbers(conn)
        duplicates = conn.exec_driver_sql("""
            SELECT COUNT(*) FROM (
              SELECT error_no, revision FROM tool_errors
              GROUP BY error_no, revision HAVING COUNT(*) > 1
            )
        """).scalar_one()
        if duplicates:
            print(f"Hinweis: {duplicates} doppelte Kombinationen aus Nummer und Revision im Altbestand. Bitte prüfen.")
        if check_only:
            print(f"Struktur geprüft. {len(numbers)} belegte FM-Nummern erkannt. Keine Daten geändert.")
            return
        LEDGER.create(conn, checkfirst=True)
        if numbers:
            conn.execute(insert(LEDGER).on_conflict_do_nothing(),
                         [dict(year_code=y, serial=n) for y, n in sorted(numbers)])
        if not numbers.issubset(set(conn.execute(LEDGER.select()).tuples())):
            raise RuntimeError("FM-Nummern wurden nicht vollständig übernommen.")
        print("FM-Nummernkreise eingerichtet. Vorhandene Meldungen und Revisionen sind unverändert.")


def backup(database, folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix="vor_1.10.2_", dir=folder)) / "factoryos.db"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
        if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("Sicherungsprüfung fehlgeschlagen.")
    print("Geprüfte Sicherung:", target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "install"])
    action = parser.parse_args().action
    database = (ROOT / "instance/factoryos.db").resolve(strict=True)
    engine = create_engine(URL.create("sqlite", database=str(database)))
    if action == "install":
        backup(database, ROOT.parent / "backups")
    upgrade(engine, check_only=action == "check")
