#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if [[ "$PWD" != /home/factoryos/FactoryOS || "$(id -un)" != factoryos ]]; then
    echo "Als factoryos unter /home/factoryos/FactoryOS ausführen."
    exit 1
fi
exec 9>instance/install_calendar_permission.lock
flock -n 9 || { echo "Einrichtung läuft bereits."; exit 1; }
test -s instance/factoryos.db
python3 scripts/upgrade_calendar_permission.py check
sudo systemctl stop factoryos.service
if ! python3 scripts/upgrade_calendar_permission.py install; then
    echo "Einrichtung fehlgeschlagen. Webdienst bleibt gestoppt. Fehler prüfen und Einrichtung erneut ausführen."
    exit 1
fi
sudo systemctl start factoryos.service
sudo systemctl is-active factoryos.service
