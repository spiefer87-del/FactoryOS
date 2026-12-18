#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if [[ "$PWD" != /home/factoryos/FactoryOS || "$(id -un)" != factoryos ]]; then
    echo "Als factoryos unter /home/factoryos/FactoryOS ausführen."
    exit 1
fi
exec 9>instance/install_tool_error_numbers.lock
flock -n 9 || { echo "Einrichtung läuft bereits."; exit 1; }
python_bin=""
for candidate in "$PWD/.venv/bin/python" "$PWD/venv/bin/python" /home/factoryos/.venv/bin/python /home/factoryos/venv/bin/python; do
    if [[ -x "$candidate" ]]; then python_bin="$candidate"; break; fi
done
if [[ -z "$python_bin" ]]; then echo "FactoryOS-Python-Umgebung fehlt."; exit 1; fi
test -s instance/factoryos.db
"$python_bin" scripts/upgrade_tool_error_numbers.py check
sudo systemctl stop factoryos.service
if ! "$python_bin" scripts/upgrade_tool_error_numbers.py install; then
    echo "Einrichtung fehlgeschlagen. Webdienst bleibt gestoppt. Fehler prüfen und Einrichtung erneut ausführen."
    exit 1
fi
sudo systemctl start factoryos.service
sudo systemctl is-active factoryos.service
