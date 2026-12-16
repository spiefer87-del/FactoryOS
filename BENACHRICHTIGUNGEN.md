# FactoryOS 1.7 · Postfach, Rundnachrichten und Fertigungsaufträge

**Glocke neben dem Profil** öffnet das persönliche Postfach. Der Zähler umfasst ungelesene interne Nachrichten und aktuelle automatische Meldungen. In der linken Navigation entfällt der Eintrag Benachrichtigungen.

**Administration → Benachrichtigungen** ist der zentrale Zugang zu den Zuständigkeiten. Persönliche Nachrichten sind dort auch für Administratoren nicht sichtbar.

## Installation auf dem Raspberry Pi

Das Paket enthält auch die Änderungen aus 1.6.1. Es lässt sich direkt auf FactoryOS 1.6 oder 1.6.1 installieren. Die Anleitung gilt für SQLite mit dem Benutzer `factoryos` und dem Dienst `factoryos.service`. Das Archiv ist ein Patch und enthält auch das Installationsskript. Die Ordner `factoryos` und `scripts` mit den bestehenden Ordnern im Stamm des Projekts zusammenführen und die Anleitung daneben ablegen. Alle Dateien zusammen in den Hauptzweig übernehmen. Keine bestehenden Ordner löschen.

In einem kurzen Wartungsfenster als Benutzer `factoryos` auf dem Pi ausführen. Nach dem Aktualisieren der Dateien zuerst das Installationsskript ausführen, bevor ihr die App wieder benutzt. Bei bereits lokal eingespielten Dateien entfällt der Git-Schritt.

```bash
cd /home/factoryos/FactoryOS
git pull --ff-only origin main
bash scripts/install_notifications.sh
```

Bei Fehlern im Git-Schritt anhalten und den Stand prüfen. Das Skript prüft die Voraussetzungen, sichert die Datenbank unter `/home/factoryos/backups/benachrichtigungen_…/` und ergänzt fehlende Tabellen für interne Nachrichten, Verknüpfungen und Dateien sowie das Recht `notifications.manage`. Die vorhandenen Zuordnungen, Lesestände und Telegram-Verknüpfungen bleiben bestehen. Es richtet den systemd-Timer ein, startet die Anwendung neu und führt einen ersten Prüflauf aus. Für diese Systemaktionen verwendet es sudo. Am Schluss sollten beide Statuszeilen `active` anzeigen. Das Skript kann erneut ausgeführt werden.

## Interne Nachrichten

1. Über die Glocke **+ Neue Nachricht** öffnen und eine Person aus den aktiven Konten auswählen. Alle angemeldeten aktiven Benutzer können den internen Versand verwenden. Bei deaktivierter Rolle ist der Zugang gesperrt.
2. Betreff und Nachricht eingeben. Nach **Nachricht senden** steht die Nachricht sofort im eigenen **Postausgang** und beim Empfänger im **Posteingang**. Die App speichert die Nachricht auch dann, wenn der Empfänger gerade abgemeldet ist.
3. Über **Nachricht öffnen** den vollständigen Text lesen. **Antworten** übernimmt den Absender und schlägt einen Betreff vor. Die ursprüngliche Nachricht lässt sich aufklappen.
4. Im Posteingang nach ungelesenen Einträgen, internen Nachrichten oder automatischen Meldungen filtern. In den Ansichten **Intern** und **System** gilt „Alle als gelesen markieren“ nur für den gewählten Bereich.

Interne Nachrichten enthalten bis zu 120 Zeichen Betreff und 5.000 Zeichen Text. Es gibt keine automatische Weiterleitung an Telegram und keine Lesebestätigung für den Absender. Die Nachrichten werden in der lokalen Datenbank gespeichert. Datenbanksicherungen enthalten auch die Nachrichtentexte und müssen entsprechend geschützt werden.

## Rundnachrichten und Dateien

Mit **+ Weitere Person** können bis zu 20 Empfänger gewählt werden. Der Versand erfolgt gemeinsam in einer Datenbanktransaktion. Falls jemand inzwischen deaktiviert wurde, bitte die Auswahl aktualisieren. Es geht in diesem Fall keine Teilmenge heraus.

Im Postausgang steht ein gemeinsamer Eintrag. Nur der Absender sieht alle Namen. Die Empfänger sehen jeweils ihre eigene Kopie. Lesen und Antworten sind unabhängig voneinander. Eine Antwort geht ausschließlich an den Absender und übernimmt keine Dateien automatisch.

Pro Nachricht lassen sich bis zu drei Dateien mit zusammen höchstens 8 MiB hochladen. Erlaubt sind PDF sowie JPEG, PNG und WebP als Einzelbilder bis 25 Megapixel. PDF-Dateien benötigen das bereits für Zeichnungen verwendete Werkzeug `pdfinfo` aus `poppler-utils`. Bei einem Eingabefehler müssen Dateien erneut ausgewählt werden. Im geöffneten Eintrag den Dateinamen zum Herunterladen anklicken.

Anhänge werden pro Versand einmal in SQLite gespeichert und sind über die App nur nach Anmeldung und Zugriffsprüfung abrufbar. Die Dateiprüfung ersetzt keinen Virenscanner. Die Datenbank und ihre Sicherungen enthalten die Dateien. Speicherplatz regelmäßig prüfen. Falls der vorgeschaltete Webserver bei größeren Anhängen HTTP 413 meldet, dessen Uploadlimit für `/notifications/new` inklusive Multipart-Daten prüfen. Für maximal 8 MiB Nutzdaten sind zum Beispiel 10 MiB ausreichend. Dieses Update ändert die nginx-Konfiguration nicht.

## Austausch zu einem Auftrag

1. Einen **Fertigungsauftrag** öffnen und **Meine Nachrichten zum Auftrag** wählen. Über **+ Neue Nachricht** bleibt der aktuelle Auftrag verknüpft.
2. Als Empfänger stehen aktive Personen mit dem Recht **Aufträge → Ansehen** zur Auswahl. Auch beim Antworten bleibt der Bezug erhalten.
3. Die Auftragsansicht zeigt nur selbst gesendete oder empfangene Nachrichten. Alleinige Leserechte am Auftrag erlauben keinen Zugriff auf fremde Unterhaltungen. Der Entzug von `orders.view` sperrt auch bestehende Nachrichten und Dateien mit Auftragsbezug, solange das Recht fehlt.
4. Bei einer Auftragslöschung bleiben die bisherigen Nachrichten mit der damaligen Auftragsnummer erhalten. Der Link und die Antwortfunktion entfallen. Sie gehen nicht auf einen späteren Auftrag mit derselben internen ID über.

Der Einstieg über die Glocke ohne Auftragsbezug bleibt für persönliche Nachrichten verfügbar. Eine manuell in den Text geschriebene Auftragsnummer erzeugt keine Rechtebindung. Für auftragsbezogene Informationen immer vom Auftrag aus starten. Musterungs- und Projektaufträge sind in diesem Schritt ausgenommen.

## Rechte vergeben

Die Systemadministration hat Zugriff. Für die Delegation unter **Administration → Rechteverwaltung** die gewünschte Rolle aufklappen und unter **Benachrichtigungen** das Recht **Zuständigkeiten verwalten** aktivieren und speichern. Es gilt für beide Bereiche und schließt die zur Auswahl benötigten Geräte-, Maschinen- und Empfängerlisten ein. Die bisherigen QS-Rechte allein reichen dafür nicht mehr aus. Rollen erhalten das neue Recht beim Update nicht automatisch.

## Wen soll die App informieren?

1. **Administration → Benachrichtigungen → Messmittel** öffnen.
2. **Standard für alle** auswählen, eine Person bestimmen und **Zuständigkeit speichern**. Diese Person bekommt auch bereits überfällige Prüfungen. Ohne gültigen Standard werden nur einzeln zugeordnete Messmittel berücksichtigt.
3. Für eine Ausnahme das betreffende Messmittel auswählen und eine andere Person speichern. **Standard verwenden** hebt die Ausnahme auf. Die Einzelzuordnung hat Vorrang. Verliert die Person das erforderliche Recht oder wird ihr Konto inaktiv, greift der gültige Standard.
4. Bei Bedarf unter **Maschinenstörungen** unabhängig davon einen Standard oder einzelne Zuständigkeiten festlegen. Ohne Zuordnung bleibt dieser Bereich still.

Pro Ereignis gibt es einen Empfänger mit aktivem Konto und dem Leserecht für Qualität beziehungsweise Produktion. Die Auswahl der Telegram-Bereiche erteilt keine zusätzlichen Rechte.

## Was passiert bei einer Meldung?

- **Messmittel** · Ab dem Kalendertag nach der Fälligkeit in Berlin meldet FactoryOS überfällige interne und externe Prüfungen aktiver Messmittel getrennt. Bei alten Datensätzen ohne getrennte Prüfarten gilt der bisherige Prüftermin. Ohne Datum wird keine Fälligkeit angenommen.
- **Maschinenstörungen** · Erfasst werden beim Prüflauf offene Störungsbuchungen. Die App fragt keine Maschinensignale ab. Der Timer prüft ungefähr jede Minute. Kurze Störungen, die zwischen zwei Läufen beginnen und enden, können entfallen. Für sicherheitskritische Echtzeitalarme ist die Funktion ungeeignet.
- **Posteingang** · Der Glockenzähler aktualisiert sich bei sichtbarer Seite etwa alle 45 Sekunden. Die Übersicht allein setzt keine Meldung auf gelesen. Das Öffnen des Messmittels oder der Maschine aus der Meldung markiert sie als gelesen. Auch manuelles Markieren ist möglich.
- **Verlauf** · Ein unverändert offener Vorgang erzeugt bei weiteren Läufen keine neuen Einträge. Lesen verändert keine Prüf- oder Buchungsdaten. Wenn die Frist aktualisiert, die Störung beendet oder die Zuständigkeit abgegeben wurde, wandert die Meldung in den Verlauf. Eine Meldung im Verlauf ist daher kein Prüfnachweis.

## Telegram freiwillig einschalten

### Einmalig für die Administration

Einen eigenen Bot über [@BotFather](https://t.me/BotFather) mit `/newbot` anlegen. Den Bot ausschließlich für diese Installation nutzen. FactoryOS ruft [getUpdates](https://core.telegram.org/bots/api#getupdates) ab. Ein aktiver Webhook oder ein zweiter Abrufdienst würde den Empfang stören. Der Pi braucht ausgehenden HTTPS-Zugriff auf `api.telegram.org`.

Als Benutzer `factoryos` ohne sudo ausführen und das Bot-Token erst in die verdeckte Eingabe einfügen.

```bash
cd /home/factoryos/FactoryOS
python3 scripts/configure_telegram.py
```

Das Token liegt mit Dateirechten 0600 in `~/.config/factoryos/telegram.token`. Niemals ins Repository, in die Befehlszeile oder in den Chat kopieren. Der nächste Lauf prüft den Bot. Bei Wechsel auf einen anderen Bot müssen alle Personen die Verbindung erneut herstellen.

### Pro Person

1. **Glocke → Telegram** öffnen und den verlinkten Bot im eigenen privaten Telegram-Chat starten. `/start` senden.
2. Den nächsten Prüflauf abwarten und den eigenen Einmalcode innerhalb von zehn Minuten in FactoryOS eingeben. Den Code nicht weitergeben. Bei Ablauf erneut `/start` senden.
3. Gewünschte Bereiche auswählen und **Telegram aktivieren**. Nur neu entstehende Meldungen werden versandt. Frühere Posteingangseinträge werden nicht nachgeschickt.
4. Unter **Telegram** lässt sich die Auswahl ändern. **Verbindung trennen** beendet den Versand. Alternativ bei laufendem Bot `/stop` im privaten Chat senden.

Telegram erhält für den Versand die Chat-ID und einen knappen Meldungstext, bei Prüfungen auch die Prüfart. Messmittelnummern, Maschinennummern, Auftragsdaten und Namen aus FactoryOS bleiben in der App. Die Datenbank enthält die Verknüpfungen mit den Chat-IDs. Entsprechend auch die Sicherungen vertraulich behandeln.

Zum zentralen Abschalten im Projektverzeichnis `python3 scripts/configure_telegram.py --disable` ausführen. Beim nächsten Lauf werden offene Sendungen verworfen. Persönliche Verknüpfungen bleiben für eine spätere Aktivierung desselben Bots bestehen. In-App-Meldungen laufen weiter.

## Funktion prüfen und Fehler eingrenzen

In einer Testumgebung ein aktives Testmessmittel mit einer gestern fälligen internen Prüfung einer Testperson zuordnen. In deren Posteingang sollte genau eine Meldung erscheinen. Beim zweiten Lauf sollte der Zähler unverändert bleiben. Meldung öffnen, neuen Prüftermin hinterlegen und nach dem nächsten Lauf den Verlauf prüfen. Für einen Telegram-Test vor dem Erzeugen des Testfalls ein eigenes Testkonto koppeln.

Der Posteingang zeigt den letzten Prüflauf an. Bei mehr als fünf Minuten ohne Lauf erscheint ein Hinweis. Bei Telegram-Problemen bleiben die Meldungen in der App sichtbar. Vorübergehend fehlgeschlagene Sendungen werden mit wachsendem Abstand bis zu fünfmal insgesamt versucht.

```bash
systemctl status factoryos-notifications.timer --no-pager
sudo journalctl -u factoryos-notifications.service -n 30 --no-pager
```

Der Dienst selbst beendet sich nach jedem Lauf. Der Timer bleibt aktiv. Bei fehlenden Meldungen zuerst die Zuordnung, das Leserecht, den Messmittelstatus und das Fälligkeitsdatum prüfen. Bei Telegram zusätzlich den Bot-Status in der App und die persönliche Bereichsauswahl prüfen.

Bei einem Rückwechsel zuerst `sudo systemctl disable --now factoryos-notifications.timer` ausführen, den laufenden Prüflauf abwarten, dann den bisherigen Programmstand wiederherstellen und `sudo systemctl restart factoryos.service` ausführen. Die zusätzlichen Tabellen können für 1.6 bestehen bleiben. Dabei gilt wieder die frühere Regelung für QS-Berechtigungen. Version 1.6.1 kennt die nachträglich ergänzten Auftragsrechte im Postfach nicht. Nach Verwendung des Auftragsbezugs daher kein unkontrollierter Rückwechsel auf 1.6.1. Ein Zurückspielen der gesamten alten Datenbank würde neuere Buchungen überschreiben.
