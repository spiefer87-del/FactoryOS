#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

spare_parts_python=""
for candidate in "$PWD/.venv/bin/python" "$PWD/venv/bin/python" /home/factoryos/.venv/bin/python /home/factoryos/venv/bin/python; do
    if [ -x "$candidate" ]; then
        spare_parts_python="$candidate"
        break
    fi
done
if [ -z "$spare_parts_python" ]; then
    echo "FactoryOS-Python-Umgebung fehlt."
    exit 1
fi

"$spare_parts_python" scripts/upgrade_tool_spare_parts.py --check
sudo systemctl stop factoryos.service
if ! "$spare_parts_python" scripts/upgrade_tool_spare_parts.py --backup; then
    echo "Upgrade fehlgeschlagen. Der Dienst bleibt zur Prüfung gestoppt."
    exit 1
fi
sudo systemctl start factoryos.service
sudo systemctl is-active factoryos.service
