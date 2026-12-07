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


def test_catalog(folder):
    database = Path(folder) / "legacy-test.db"
    Config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{database}"
    Config.FACTORYOS_STORAGE_ROOT = str(Path(folder) / "storage")
    Config.SESSION_COOKIE_SECURE = False
    with redirect_stdout(StringIO()):
        app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        db.create_all()
        ToolSparePart.__table__.drop(db.engine)
        admin = User(username="catalog-admin", password_hash="unused",
                     role=Role(name="admin", active=True), active=True)
        reader = User(username="catalog-reader", password_hash="unused", active=True,
                      role=Role(name="catalog-reader", active=True, permissions=[Permission(name="tools.view")]))
        observer = User(username="catalog-observer", password_hash="unused", active=True)
        tool = Tool(tool_no="WK-1", name="Werkzeug Eins")
        other = Tool(tool_no="WK-2")
        db.session.add_all([admin, reader, observer, tool, other])
        db.session.commit()
        tool_id, other_id = tool.id, other.id
        admin_id, reader_id, observer_id = admin.id, reader.id, observer.id
        with db.engine.begin() as connection:
            connection.exec_driver_sql("""
                CREATE TABLE tool_spare_parts (
                    id INTEGER PRIMARY KEY, tool_id INTEGER NOT NULL REFERENCES tools(id),
                    name VARCHAR(150) NOT NULL, category VARCHAR(80) NOT NULL,
                    part_no VARCHAR(100) NOT NULL, supplier VARCHAR(150), supplier_part_no VARCHAR(100),
                    position VARCHAR(100) NOT NULL, interval_months INTEGER CHECK (interval_months BETWEEN 1 AND 120),
                    next_replacement DATE, note VARCHAR(1000), archived BOOLEAN NOT NULL, version INTEGER NOT NULL,
                    UNIQUE (tool_id, part_no, position)
                )
            """)
            connection.exec_driver_sql("""
                INSERT INTO tool_spare_parts
                    (id, tool_id, name, category, part_no, position, archived, version, next_replacement)
                VALUES (1, ?, 'Alter Ring', 'Datumsstempel', 'A-1', 'Nest 1', 0, 3, '2026-12-15'),
                       (2, ?, 'Alter Einsatz', 'datumstempel ', 'A-1', 'Nest 2', 0, 4, '2026-12-15'),
                       (3, ?, 'Archivierter Stempel', 'Jahresstempel', 'ALT-3', '', 1, 1, '2026-12-15'),
                       (4, ?, 'Dichtung', 'Sonderkategorie', 'D-1', '', 0, 1, NULL)
            """, (tool_id, other_id, other_id, tool_id))
        run_upgrade(check_only=True)
        assert "quantity_per_change" not in {col["name"] for col in inspect(db.engine).get_columns("tool_spare_parts")}
        run_upgrade(backup=True)
        run_upgrade()
        with sqlite3.connect(next((Path(folder) / "backups").glob("before_tool_spare_parts_*.db"))) as backup:
            assert backup.execute("SELECT category FROM tool_spare_parts WHERE id=1").fetchone()[0] == "Datumsstempel"
        assert db.session.get(ToolSparePart, 1).category == "Jahresstempel"
        assert db.session.get(ToolSparePart, 1).version == 4
        assert db.session.get(ToolSparePart, 2).version == 5
        assert db.session.get(ToolSparePart, 4).category == "Sonderkategorie"
        assert db.session.get(ToolSparePart, 1).quantity_per_change is None

    owner = client_for(app, admin_id)
    reader = client_for(app, reader_id)
    observer = client_for(app, observer_id)
    catalog = "/masterdata/tools/spare-parts"
    assert catalog in reader.get("/masterdata/tools/").text
    assert observer.get(catalog).status_code == 403
    response = reader.get(catalog)
    assert response.status_code == 200 and 'id="spare-parts-table"' in response.text
    assert "Datumsstempel" not in response.text and "Sonderkategorie" in response.text
    assert "Archivierter Stempel" not in response.text

    create = f"/masterdata/tools/{tool_id}/spare-parts/new"
    payload = dict(access_csrf="test-csrf", category=" Datum-Stempel ", name="Neuer Ring",
                   part_no="001-A", supplier="Stempellieferant", quantity_per_change="5",
                   position="Nest 3", next_replacement="2026-12-31")
    assert owner.post(create, data={**payload, "quantity_per_change": "0"}).status_code == 422
    assert owner.post(create, data=payload).status_code == 303
    assert owner.post(create, data={**payload, "part_no": "001-B", "name": "Terminlos", "next_replacement": ""}).status_code == 303
    filters = "category=Jahresstempel&year=2026&status=all"
    response = owner.get(f"{catalog}?{filters}")
    assert response.status_code == 200
    assert "3 aktive Positionen an 2 Werkzeugen" in response.text
    assert "5 Stück erfasst" in response.text and "Menge fehlt bei 2 Positionen." in response.text
    assert "Archivierter Stempel" in response.text and "Terminlos" not in response.text
    assert "Terminlos" in reader.get(f"{catalog}?category=Jahresstempel&year=undated").text
    assert "Alter Ring" not in reader.get(f"{catalog}?status=archived").text
    response = reader.get(f"{catalog}?q=wk-1+stempellieferant&year=2026")
    assert "Neuer Ring" in response.text and "Alter Ring" not in response.text
    assert "/spare-parts/5/edit" not in response.text

    update = f"/masterdata/tools/{tool_id}/spare-parts/5/edit?from_catalog=1&{filters}"
    response = owner.get(update)
    assert response.status_code == 200
    assert 'value="Jahresstempel"' in response.text
    result = owner.post(update, data={**payload, "quantity_per_change": "7", "version": "1"})
    assert result.status_code == 303 and result.location.startswith(f"{catalog}?")
    assert "year=2026" in result.location and "status=all" in result.location
    assert "7 Stück erfasst" in owner.get(result.location).text


if __name__ == "__main__":
    with TemporaryDirectory(prefix="factoryos-spare-parts-") as directory:
        run_test(directory)
    with TemporaryDirectory(prefix="factoryos-spare-parts-catalog-") as directory:
        test_catalog(directory)
    print("Werkzeug-Ersatzteile und Übersicht erfolgreich geprüft.")
