"""Configure a dedicated Telegram bot without passing its token on the command line."""
import argparse
from getpass import getpass
import os
from pathlib import Path
import re
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--disable",action="store_true")
args = parser.parse_args()
if os.geteuid()==0:
    raise SystemExit("Bitte im FactoryOS-Konto ohne sudo ausführen.")
path = Path.home()/".config"/"factoryos"/"telegram.token"
if args.disable:
    path.unlink(missing_ok=True)
    print("Telegram ist ab dem nächsten Prüflauf deaktiviert.")
else:
    value = getpass("Token des eigenen FactoryOS-Bots (unsichtbar): ").strip()
    if not re.fullmatch(r"[0-9]{5,20}:[A-Za-z0-9_-]{20,128}",value):
        raise SystemExit("Ungültiges Token-Format. Keine Änderung.")
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as handle:
        handle.write(value+"\n")
    os.replace(handle.name,path)
    print("Token gespeichert. Beim nächsten Prüflauf wird der Bot geprüft.")
