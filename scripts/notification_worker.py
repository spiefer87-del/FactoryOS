"""One systemd run. Install the notification tables separately before enabling the timer."""
from contextlib import redirect_stdout
import argparse
import fcntl
import os
from pathlib import Path
import sys
import secrets
from sqlalchemy import inspect
from sqlalchemy.dialects.sqlite import insert

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# This standalone process never reads browser sessions. It can run independently
# of the web service's private environment and must not modify its session key.
if __name__ == "__main__":
    os.environ.setdefault("FACTORYOS_SECRET_KEY", secrets.token_hex(48))
from factoryos.extensions import db
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.notifications.models import TABLES


def install(check=False):
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Die automatische Einrichtung benötigt SQLite.")
    with db.engine.begin() as conn:
        inspector = inspect(conn)
        for table, columns in {
            "users":["id","role_id","active"], "roles":["id","active"],
            "gauge":["internal_due","external_due","next_calibration","internal_interval","external_interval"],
            "permissions":["id","name","description"],
            "gauge_group":["id"], "time_bookings":["id","process","end_time","machine_id"],
            "orders":["id","order_no","is_project"], "machines":["machine_no"]
        }.items():
            if not inspector.has_table(table) or set(columns) - {c["name"] for c in inspector.get_columns(table)}:
                raise RuntimeError(f"FactoryOS 1.5.1 erforderlich. Tabelle {table} prüfen.")
        for model in TABLES:
            table = model.__table__
            if inspector.has_table(table.name):
                if set(table.c.keys()) - {c["name"] for c in inspector.get_columns(table.name)}:
                    raise RuntimeError(f"Abweichende Struktur bei {table.name}.")
            elif not check:
                table.create(conn)
        if not check:
            # SQLite deployments without FK enforcement must also detach deleted orders.
            conn.exec_driver_sql("""
                CREATE TRIGGER IF NOT EXISTS internal_mail_order_detach
                BEFORE DELETE ON orders
                BEGIN
                    UPDATE internal_message_context SET order_id = NULL WHERE order_id = OLD.id;
                END
            """)
            # Register the right, but never silently assign it to existing roles.
            conn.execute(insert(Permission.__table__).values(
                name="notifications.manage", description="Zuständigkeiten für Benachrichtigungen verwalten"
            ).on_conflict_do_nothing(index_elements=["name"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check","install","run"])
    args = parser.parse_args()
    from factoryos import create_app
    from factoryos.modules.notifications.service import scan, monitor
    from factoryos.modules.notifications.telegram import run_telegram
    with open(os.devnull, "w") as quiet, redirect_stdout(quiet):
        app = create_app()
    with app.app_context(), (ROOT/"instance"/"notification.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action != "run":
            install(check=args.action=="check")
            print("Benachrichtigungen geprüft." if args.action=="check" else "Benachrichtigungen eingerichtet.")
            return
        scan()
        run_telegram()
        if monitor().telegram_status == "error":
            print("Telegram nicht erreichbar. Bot-Token, Netzwerk und konkurrierende Empfänger prüfen.",file=sys.stderr)


if __name__ == "__main__":
    main()
