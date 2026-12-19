#!/usr/bin/env python3
"""Add the calendar permission without modifying role assignments or business data."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "production.edit_calendar"
DESCRIPTION = ("Regelmäßige Arbeitszeiten ändern sowie Feiertage, Brückentage und "
               "Betriebsruhen anlegen, bearbeiten und löschen.")


def inspect_schema(conn):
    for table, columns in (
        ("permissions", {"id", "name", "description"}),
        ("role_permissions", {"role_id", "permission_id"}),
        ("production_calendar_settings", {"id"}),
        ("production_calendar_exceptions", {"id"}),
    ):
        if not columns.issubset({row[1] for row in conn.execute(f"PRAGMA table_info({table})")}):
            raise RuntimeError(f"Tabelle {table} fehlt oder ist inkompatibel.")
    rows = conn.execute("SELECT id FROM permissions WHERE name=?", (NAME,)).fetchall()
    if len(rows) > 1:
        raise RuntimeError("Das Kalenderrecht ist mehrfach vorhanden. Bitte Datenbank prüfen.")
    return rows


def upgrade(conn, check_only=False):
    if check_only:
        inspect_schema(conn)
        print("Struktur geprüft. Keine Daten geändert.")
        return
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not inspect_schema(conn):
            conn.execute("INSERT INTO permissions(name, description) VALUES (?, ?)", (NAME, DESCRIPTION))
        if len(inspect_schema(conn)) != 1:
            raise RuntimeError("Das Kalenderrecht konnte nicht eingerichtet werden.")
    print("Kalenderrecht vorhanden. Bestehende Rollenrechte unverändert.")


def backup(database, folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix="vor_1.10.4_", dir=folder)) / "factoryos.db"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
        if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("Sicherungsprüfung fehlgeschlagen.")
    print("Geprüfte Sicherung:", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "install"])
    action = parser.parse_args().action
    database = (ROOT / "instance/factoryos.db").resolve(strict=True)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        upgrade(conn, check_only=True)
    if action == "install":
        backup(database, ROOT.parent / "backups")
        with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=30)) as conn:
            upgrade(conn)
