"""FactoryOS FM numbers. All writes participate in the caller's SQLite transaction."""
from datetime import datetime, timezone
import re
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.dialects.sqlite import insert

from factoryos.extensions import db
from ..models import ToolError, ToolErrorNumber

BERLIN = ZoneInfo("Europe/Berlin")
# The database field allows 20 characters including FM, year and hyphen.
NUMBER = re.compile(r"FM\s*([0-9]{2})-([0-9]{1,15})", re.IGNORECASE | re.ASCII)


def parse_number(value):
    match = NUMBER.fullmatch((value or "").strip())
    if match and int(match[2]) > 0:
        return int(match[1]), int(match[2])
    return None


def utc_now():
    return datetime.now(timezone.utc)


def allocate():
    # A single write statement selects and reserves the next number. SQLite
    # retains the writer lock through the report insert and the caller's commit.
    # No dependency on SQLite RETURNING or local time settings on the Pi.
    instant = utc_now()
    year = instant.astimezone(BERLIN).year % 100
    db.session.execute(text("""
        INSERT INTO tool_error_numbers (year_code, serial)
        SELECT :year, COALESCE(MAX(serial), 0) + 1
        FROM tool_error_numbers WHERE year_code = :year
    """), {"year": year})
    serial = db.session.scalar(db.select(db.func.max(ToolErrorNumber.serial))
                               .where(ToolErrorNumber.year_code == year))
    number = f"FM{year:02d}-{serial:03d}"
    if db.session.scalar(db.select(ToolError.id).where(ToolError.error_no == number).limit(1)) is not None:
        raise ValueError("FM-Nummernkreis unvollständig. Bitte die Einrichtung von 1.10.2 erneut ausführen.")
    return number, instant.astimezone(timezone.utc).replace(tzinfo=None)


def register_import(number):
    """Run before the importer's existence check inside its row savepoint."""
    parsed = parse_number(number)
    if not parsed:
        return  # Keep non-FM identifiers as supplied, outside the FM sequence.
    year, serial = parsed
    reserved = db.session.execute(insert(ToolErrorNumber.__table__).values(
        year_code=year, serial=serial).on_conflict_do_nothing())
    if not reserved.rowcount:
        # Existing reports can be updated or revised. A deleted number or a
        # differently spelled alias must not become a second independent report.
        existing = db.session.scalar(db.select(ToolError.id).where(ToolError.error_no == number).limit(1))
        if existing is None:
            raise ValueError("Diese FM-Nummer ist bereits vergeben oder wurde früher gelöscht.")
