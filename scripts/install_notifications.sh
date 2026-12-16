#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if [ "$PWD" != /home/factoryos/FactoryOS ] || [ "$(id -un)" != factoryos ]; then
    echo "Im Konto factoryos unter /home/factoryos/FactoryOS ausführen."
    exit 1
fi
py=""
for candidate in "$PWD/.venv/bin/python" "$PWD/venv/bin/python" /home/factoryos/.venv/bin/python /home/factoryos/venv/bin/python; do
    if [ -x "$candidate" ]; then py="$candidate"; break; fi
done
if [ -z "$py" ]; then echo "FactoryOS-Python-Umgebung fehlt."; exit 1; fi
test -s instance/factoryos.db
"$py" scripts/notification_worker.py check
mkdir -p /home/factoryos/backups
backup=$(mktemp -d "/home/factoryos/backups/benachrichtigungen_$(date +%Y%m%d_%H%M%S)_XXXXXX")
"$py" - "$backup/factoryos.db" <<'PY'
import sqlite3, sys
with sqlite3.connect("file:instance/factoryos.db?mode=ro", uri=True) as source, sqlite3.connect(sys.argv[1]) as backup:
    source.backup(backup)
    if backup.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise SystemExit("Fehler bei der Sicherung.")
print("Sicherung:", sys.argv[1])
PY
"$py" scripts/notification_worker.py install
sed "s|^ExecStart=.*|ExecStart=$py scripts/notification_worker.py run|" \
    scripts/notifications/factoryos-notifications.service > "$backup/factoryos-notifications.service"
sudo install -m 0644 "$backup/factoryos-notifications.service" /etc/systemd/system/
sudo install -m 0644 scripts/notifications/factoryos-notifications.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart factoryos.service
sudo systemctl enable --now factoryos-notifications.timer
sudo systemctl start factoryos-notifications.service
sudo systemctl is-active factoryos.service
sudo systemctl is-active factoryos-notifications.timer
