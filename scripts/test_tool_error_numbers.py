"""Integration tests with temporary SQLite data and independent browser sessions."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path
import os
import secrets
import sqlite3
import sys
import tempfile
from threading import Barrier
import types
from unittest.mock import patch

from openpyxl import Workbook
from sqlalchemy import inspect

if not __debug__:
    raise SystemExit("Tests benötigen aktivierte Assertions.")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules["cv2"] = types.ModuleType("cv2")
os.environ["FACTORYOS_SECRET_KEY"] = secrets.token_hex(48)
from factoryos.config import Config
from factoryos import create_app
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.core.models.change_log import ChangeLog
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.masterdata.tools.models import Tool
from factoryos.modules.tool_errors.models import ToolError, ToolErrorNumber
from factoryos.modules.tool_errors.services import numbering, tool_error_service as service, workflow_service
from factoryos.modules.tool_errors.services.error_import_service import import_errors_from_excel
from scripts.upgrade_tool_error_numbers import backup, upgrade


def spreadsheet(*rows):
    book = Workbook()
    sheet = book.active
    sheet.append(["error_no", "tool_no", "revision", "description"])
    for row in rows:
        sheet.append(row)
    data = BytesIO()
    book.save(data)
    data.seek(0)
    return data


def at(utc):
    return patch.object(numbering, "utc_now", return_value=datetime.fromisoformat(utc).replace(tzinfo=timezone.utc))


def run(root):
    database = root / "test.db"
    Config.FACTORYOS_STORAGE_ROOT = str(root / "storage")
    Config.SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(database)
    Config.SESSION_COOKIE_SECURE = False
    with redirect_stdout(StringIO()):
        app = create_app()
    app.config.update(TESTING=True)
    with app.app_context():
        assert Path(db.engine.url.database) == database
        db.create_all()
        ToolErrorNumber.__table__.drop(db.engine)
        role = Role(name="admin", active=True)
        people = [User(username=f"test{i}", password_hash="unused", role=role, active=True) for i in range(8)]
        tool = Tool(tool_no="TEST-001", name="Test")
        db.session.add_all([tool, *people])
        db.session.flush()
        user_ids = [u.id for u in people]
        uid = user_ids[0]
        form = dict(tool_id=str(tool.id), description="FM-Test", error_type="Test")
        for code in ("FM26-042", "FM25-865", "Anderes Format", "FM26-003"):
            db.session.add(ToolError(error_no=code, tool_id=tool.id, reported_by_id=uid, workflow_status="released"))
        db.session.add(ChangeLog(entity_id=888, entity_type="tool_error", action="create",
                                 entity_name="FM26-045 (TEST-001)"))
        db.session.commit()
        original = db.session.execute(db.select(ToolError.__table__)).all()
        db.session.remove()
        upgrade(db.engine, check_only=True)
        assert not inspect(db.engine).has_table(ToolErrorNumber.__tablename__)
        copy = backup(database, root / "backups")
        with closing(sqlite3.connect(copy)) as saved:
            assert saved.execute("SELECT COUNT(*) FROM tool_errors").fetchone()[0] == 4
        upgrade(db.engine)
        upgrade(db.engine)
        assert db.session.execute(db.select(ToolError.__table__)).all() == original
        with at("2026-12-31T22:59:59"):
            assert service.create_tool_error(form, uid).error_no == "FM26-046"
        with at("2026-12-31T23:00:00"):
            first = service.create_tool_error(form, uid)
            assert first.error_no == "FM27-001"
            assert first.created_at == datetime(2026, 12, 31, 23)
        with at("2026-12-31T23:30:00"):
            assert service.create_tool_error(form, uid).error_no == "FM27-002"
        with at("2027-01-01T08:00:00"):
            previous = ToolError.query.filter_by(error_no="FM26-042").one()
            with patch.object(workflow_service, "datetime") as clock:
                clock.utcnow.return_value = datetime(2027, 1, 1, 8)
                revision = workflow_service.create_revision(previous, uid)
            assert revision.error_no == previous.error_no and revision.revision == 2
            assert service.create_tool_error(form, uid).error_no == "FM27-003"
            result = import_errors_from_excel(spreadsheet(
                ["FM26-999", "TEST-001", 1], ["Historie", "TEST-001", 1]), uid)
            assert result["created"] == 2 and not result["errors"], result
            assert service.create_tool_error(form, uid).error_no == "FM27-004"
            result = import_errors_from_excel(spreadsheet(
                ["FM27-011","TEST-001",1], ["FM27-008","TEST-001",1],
                ["FM27-011","TEST-001",2], ["FM27-099","unknown",1]), uid)
            assert result["created"] == 3 and len(result["errors"]) == 1, result
            result = import_errors_from_excel(spreadsheet(["FM27-011","TEST-001",2,"Update"]), uid)
            assert result["updated"] == 1 and not result["errors"], result
            removed = service.create_tool_error(form, uid)
            assert removed.error_no == "FM27-012"
            service.delete_tool_error(removed)
            db.session.remove()
            upgrade(db.engine)
            result = import_errors_from_excel(spreadsheet(["FM27-012","TEST-001",1]), uid)
            assert result["errors"] and not result["created"], result
            assert service.create_tool_error(form, uid).error_no == "FM27-013"
            with patch.object(service, "create_tool_error_folders", side_effect=OSError("test")):
                try:
                    service.create_tool_error(form, uid)
                except OSError:
                    db.session.rollback()
                else:
                    raise AssertionError("Expected failed insert")
            assert service.create_tool_error(form, uid).error_no == "FM27-014"
        with at("2026-06-10T07:00:00"):
            assert service.create_tool_error(form, uid).error_no == "FM26-1000"
        with at("2027-12-31T23:00:00"):
            assert service.create_tool_error(form, uid).error_no == "FM28-001"

    gate = Barrier(len(user_ids))
    def submit(user_id):
        client = app.test_client()
        with client.session_transaction() as state:
            state.update(_user_id=str(user_id), _fresh=True, access_csrf=secrets.token_urlsafe(24))
        gate.wait(timeout=20)
        response = client.post("/tool-errors/create", data=form)
        assert response.status_code == 302 and "new=1" in response.location, response.location

    with at("2027-03-16T08:00:00"), ThreadPoolExecutor(max_workers=len(user_ids)) as pool:
        list(pool.map(submit, user_ids))
    with app.app_context():
        codes = [row.error_no for row in ToolError.query.filter(ToolError.error_no.like("FM27-%"),
                 ToolError.revision == 1).all()]
        assert len(set(codes)) == len(codes)
        assert {f"FM27-{n:03d}" for n in range(15, 23)}.issubset(codes), codes
        assert ToolErrorNumber.query.filter_by(year_code=27, serial=12).count() == 1
        result = import_errors_from_excel(spreadsheet(
            ["FM 29-045","TEST-001",1], ["FM29-045","TEST-001",1]), uid)
        assert result["created"] == 1 and len(result["errors"]) == 1, result
        with at("2028-12-31T23:00:00"):
            assert service.create_tool_error(form, uid).error_no == "FM29-046"
        db.session.remove()
        db.engine.dispose()
    print("PASS: schema, backup, repeat upgrade, Berlin midnight, UTC storage, revisions, XLSX, deletion, rollback, eight simultaneous posts")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as sandbox:
        run(Path(sandbox).resolve())
