#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
reports_python=""
for candidate in "$PWD/.venv/bin/python" "$PWD/venv/bin/python" /home/factoryos/.venv/bin/python /home/factoryos/venv/bin/python; do
    if [ -x "$candidate" ]; then reports_python="$candidate"; break; fi
done
if [ -z "$reports_python" ]; then echo "FactoryOS-Python-Umgebung fehlt."; exit 1; fi
"$reports_python" -m compileall -q factoryos scripts
"$reports_python" scripts/upgrade_dimension_reports.py --check
test -f instance/factoryos.db
sudo systemctl stop factoryos.service
reports_backup="/home/factoryos/backups/dimension_reports_$(date +%Y-%m-%d_%H%M%S)"
mkdir -p "$reports_backup"
cp -a instance/factoryos.db "$reports_backup/factoryos.db"
for suffix in -wal -shm; do
    if [ -f "instance/factoryos.db$suffix" ]; then cp -a "instance/factoryos.db$suffix" "$reports_backup/factoryos.db$suffix"; fi
done
echo "Datenbanksicherung: $reports_backup"
if ! "$reports_python" scripts/upgrade_dimension_reports.py; then echo "Upgrade fehlgeschlagen; Dienst bleibt zur Prüfung gestoppt. Fehlerausgabe weitergeben."; exit 1; fi
sudo systemctl start factoryos.service
sudo systemctl is-active factoryos.service
echo "FactoryOS neu laden. Maßberichte sind unter Qualität verfügbar."
