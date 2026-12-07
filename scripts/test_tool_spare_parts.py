"""Test Werkzeug-Ersatzteile with a temporary SQLite database."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FACTORYOS_SECRET_KEY", secrets.token_hex(48))

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from factoryos import create_app
from factoryos.config import Config
from factoryos.core.models.change_log import ChangeLog
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.masterdata.tools.models import Tool, ToolSparePart
from scripts.upgrade_tool_spare_parts import run_upgrade


def client_for(app, user_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
        session["access_csrf"] = "test-csrf"
    return client


def run_test(folder):
    database = Path(folder) / "factoryos-test.db"
    Config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{database}"
    Config.FACTORYOS_STORAGE_ROOT = str(Path(folder) / "storage")
    Config.SESSION_COOKIE_SECURE = False
    with redirect_stdout(StringIO()):
        app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        db.create_all()
        ToolSparePart.__table__.drop(db.engine)
        tools_view = Permission(name="tools.view")
        activity_view = Permission(name="activity.view")
        admin_role = Role(name="admin", active=True)
        reader_role = Role(name="spare-parts-reader", active=True, permissions=[tools_view])
        observer_role = Role(name="activities-only", active=True, permissions=[activity_view])
        admin = User(username="parts-admin", password_hash="unused", role=admin_role, active=True)
        reader = User(username="parts-reader", password_hash="unused", role=reader_role, active=True)
        observer = User(username="parts-observer", password_hash="unused", role=observer_role, active=True)
        tool = Tool(tool_no="PARTS-1")
        other = Tool(tool_no="PARTS-2")
        db.session.add_all([admin, reader, observer, tool, other])
        db.session.commit()
        tool_id, other_id = tool.id, other.id
        admin_id, reader_id, observer_id = admin.id, reader.id, observer.id

        run_upgrade(check_only=True)
        assert not inspect(db.engine).has_table("tool_spare_parts")
        run_upgrade(backup=True)
        run_upgrade()
        with sqlite3.connect(next((Path(folder) / "backups").glob("*.db"))) as backup:
            assert backup.execute("SELECT COUNT(*) FROM tools").fetchone()[0] == 2
            assert not backup.execute("SELECT name FROM sqlite_master WHERE name='tool_spare_parts'").fetchone()

    owner = client_for(app, admin_id)
    reader = client_for(app, reader_id)
    observer = client_for(app, observer_id)
    detail = f"/masterdata/tools/{tool_id}"
    create = f"{detail}/spare-parts/new"
    payload = dict(access_csrf="test-csrf", category="Jahresstempel", name="Datumsring",
                   part_no="001-A", supplier="Stempellieferant", supplier_part_no="AB-19",
                   position="Nest 1", interval_months="12", next_replacement="2000-02-29")

    assert "Ersatzteil hinzufügen" in owner.get(detail).text
    assert "Ersatzteil hinzufügen" not in reader.get(detail).text
    assert owner.get(create).status_code == 200
    assert reader.get(create).status_code == 403
    assert reader.post(create, data=payload).status_code == 403
    assert owner.post(create, data={**payload, "access_csrf": ""}).status_code == 400
    assert owner.post(create, data={**payload, "next_replacement": "2026-02-29"}).status_code == 422
    assert owner.post(create, data={**payload, "interval_months": "0"}).status_code == 422
    assert owner.post(create, data={**payload, "category": " "}).status_code == 422
    result = owner.post(create, data=payload)
    assert result.status_code == 303 and result.location == f"{detail}#ersatzteile"
    assert owner.post(create, data=payload).status_code == 409
    assert owner.post(create, data={**payload, "position": "Nest 2", "name": "Zweiter Ring"}).status_code == 303
    contents = reader.get(detail).text
    for value in ("Datumsring", "Jahresstempel", "001-A", "Stempellieferant", "AB-19",
                  "12 Monate", "29.02.2000", "Überfällig"):
        assert value in contents
    assert "Datumsring" not in reader.get(f"/masterdata/tools/{other_id}").text

    with app.app_context():
        part = ToolSparePart.query.filter_by(position="Nest 1").one()
        part_id, version = part.id, part.version
    update = f"{detail}/spare-parts/{part_id}/edit"
    wrong_tool = f"/masterdata/tools/{other_id}/spare-parts/{part_id}/edit"
    assert owner.get(wrong_tool).status_code == 404
    assert owner.post(wrong_tool, data=payload).status_code == 404
    assert reader.get(update).status_code == 403
    assert owner.post(update, data={**payload, "version": version, "archived": "1"}).status_code == 303
    assert owner.post(update, data={**payload, "version": version}).status_code == 409
    assert "Archivierte Ersatzteile (1)" in reader.get(detail).text
    assert owner.post(update, data={**payload, "version": version + 1, "supplier": "Neuer Lieferant"}).status_code == 303
    assert "Neuer Lieferant" in reader.get(detail).text
    assert "Ersatzteil reaktiviert" in owner.get("/activity/").text
    assert "Stempellieferant" not in observer.get("/activity/").text

    blocked = owner.post(f"/masterdata/tools/delete/{tool_id}", data={"access_csrf": "test-csrf"}, follow_redirects=True)
    assert "Für dieses Werkzeug sind Ersatzteile hinterlegt" in blocked.text
    with app.app_context():
        assert db.session.get(Tool, tool_id)
        assert ToolSparePart.query.count() == 2
        assert ChangeLog.query.filter_by(category="tool_spare_parts").count() == 4
        try:
            with db.engine.begin() as connection:
                connection.exec_driver_sql("DELETE FROM tools WHERE id = ?", (tool_id,))
        except IntegrityError:
            pass
        else:
            raise AssertionError("Entfernen eines Werkzeugs mit Ersatzteilen wurde nicht blockiert.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="factoryos-spare-parts-") as directory:
        run_test(directory)
    print("Werkzeug-Ersatzteile erfolgreich geprüft.")
