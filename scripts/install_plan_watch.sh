#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
py=""
for candidate in "$PWD/.venv/bin/python" "$PWD/venv/bin/python" /home/factoryos/.venv/bin/python /home/factoryos/venv/bin/python; do
    if [ -x "$candidate" ]; then py="$candidate"; break; fi
done
if [ -z "$py" ]; then echo "FactoryOS-Python-Umgebung fehlt."; exit 1; fi
"$py" - <<'PY'
import sqlite3
with sqlite3.connect("file:instance/factoryos.db?mode=ro", uri=True) as db:
    for name in ("qm_plans","qm_edit_locks","notification"):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
            raise SystemExit("FactoryOS 1.8 erforderlich. Tabelle fehlt: " + name)
PY
"$py" scripts/test_plan_watch.py
bash scripts/install_notifications.sh
echo "FactoryOS 1.8.1 eingerichtet. Prüfplanseite bitte neu laden."
