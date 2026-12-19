"""FactoryOS-Patch-Notes. Neue Versionen oben ergänzen, bestehende Einträge stehen lassen.

Der erste Eintrag bestimmt die Versionsanzeige und den persönlichen Lesestand.
Jede Veröffentlichung erhält eine eigene Versionsnummer als Text, z. B. "1.10".
"""
RELEASES = (
    {
        "version": "1.10.4", "date": "19.12.2026",
        "title": "Produktionskalender für Fachrollen",
        "summary": "Die Berechtigungsmatrix enthält das neue Recht „Produktionskalender bearbeiten“.",
        "changes": (
            ("Berechtigungen", "Administratoren können das Recht gezielt an Fachrollen vergeben. Es umfasst den Wochenplan und das Anlegen, Ändern und Löschen von Ausnahmen. Bestehende Rollenrechte bleiben unverändert."),
            ("Bearbeitung", "Alle Kalenderänderungen benötigen eine gültige Bearbeitungssperre und Formularbestätigung. Die Datensatzsperre und das Aktivitätenprotokoll gelten weiterhin."),
        ),
    },
    {
        "version": "1.10.3", "date": "18.12.2026",
        "title": "Produktionskalender: Ausnahmen bearbeiten",
        "summary": "Feiertage, Brückentage und Betriebsruhen können nachträglich korrigiert werden, ohne sie zu löschen.",
        "changes": (
            ("Bearbeiten", "Ändere Bezeichnung, Von-/Bis-Datum, Uhrzeiten oder Notiz direkt bei der hinterlegten Ausnahme. Bei ganztägigen Ausnahmen ist das Bis-Datum eingeschlossen."),
            ("Planung und Sicherheit", "Der korrigierte Zeitraum wird bei der nächsten Berechnung berücksichtigt. Die bestehende Admin-Berechtigung und Kalendersperre gelten weiterhin. Änderungen werden unter Aktivitäten protokolliert."),
        ),
    },
    {
        "version": "1.10.2", "date": "18.12.2026",
        "title": "Fehlermeldungen zum Jahreswechsel",
        "summary": "Der jährliche Nummernkreis wechselt um Mitternacht deutscher Zeit. Die erste freie Nummer im neuen Jahr ist zum Beispiel FM27-001.",
        "changes": (
            ("Nummernvergabe", "Gleichzeitig angelegte Meldungen erhalten unterschiedliche Nummern. Vergebene Nummern bleiben nach dem Löschen gesperrt."),
            ("Revisionen und Import", "Revisionen behalten die ursprüngliche FM-Nummer. Beim Excel-Import zählt das Jahr in der Nummer. Frühere Jahrgänge verändern den aktuellen Zähler nicht."),
        ),
    },
    {
        "version": "1.10.1", "date": "18.12.2026",
        "title": "Kompakte Bearbeitungsleiste",
        "summary": "Die Bearbeitungsleiste benötigt weniger Platz. Mit „Bearbeitung beenden“ kommst du direkt zur Übersicht.",
        "changes": (
            ("Anzeige", "Der Name steht neben der Aktion. Über das Info-Symbol erfährst du, wann die Sperre abläuft."),
            ("Navigation", "„Bearbeitung beenden“ gibt den Datensatz frei und öffnet die zugehörige Liste. Speichere deine Eingaben vorher."),
        ),
    },
    {
        "version": "1.10", "date": "18.12.2026",
        "title": "Gemeinsam arbeiten ohne Überschreiben",
        "summary": "Beim Bearbeiten siehst du, wer den Datensatz gerade geöffnet hat.",
        "changes": (
            ("Bearbeitung", "Die Sperre gilt jetzt auch für Artikel, Werkzeuge, weitere Stammdaten, Aufträge, Projekte, Berichte und weitere Bearbeitungsformulare."),
            ("Freigabe", "Mit „Bearbeitung beenden“ gibst du den Datensatz frei. Nach drei Minuten ohne Verlängerung läuft die Sperre ab."),
            ("Glocke", "Wähle bei belegten Datensätzen „Benachrichtigen, wenn frei“. Die einmalige Nachricht kannst du vorher abbestellen."),
        ),
    },
    {
        "version": "1.9", "date": "17.12.2026",
        "title": "Zeichnungsausschnitte und Prüftermine",
        "summary": "Die QS kann Ausschnitte nachbearbeiten und Prüftermine einzeln sortieren.",
        "changes": (
            ("Messmittel", "Interne und externe Prüftermine lassen sich getrennt nach Datum sortieren."),
            ("Maßprüfung", "Die Einstellung für das Eingabefenster steht bei der Zeichnung. Ausschnitte lassen sich zuschneiden, beschriften und mit Prüfmaßen, Kreisen und Pfeilen im Prüfplan und PDF kennzeichnen."),
        ),
    },
    {
        "version": "1.8.1",
        "date": "17.12.2026",
        "title": "Benachrichtigung für belegte Prüfpläne",
        "summary": "Wähle neben „Erneut öffnen“ die Option „Benachrichtigen, wenn frei“.",
        "changes": (
            ("Glocke", "Wenn die Bearbeitung endet oder die Sperre abläuft, erhältst du einmalig eine Nachricht mit einem Link zur aktuellen Revision. Du kannst sie vorher abbestellen."),
            ("Bearbeitung", "Die automatische Verlängerung der Sperre verwendet jetzt die richtige Zieladresse, auch wenn der Button zum Beenden denselben Feldnamen hat."),
        ),
    },
    {
        "version": "1.8",
        "date": "17.12.2026",
        "title": "Prüfpläne gemeinsam bearbeiten",
        "summary": "Im Prüfplan seht ihr, wer gerade daran arbeitet. Andere können ihn währenddessen lesen.",
        "changes": (
            ("Zeichnungsausschnitte", "Bilder aufnehmen, zuschneiden und vor dem Speichern prüfen. Auch aus der vorhandenen Zeichnung könnt ihr einen Ausschnitt wählen."),
            ("Prüfmittel", "Für Prüfmaße stehen Messmittel zur Auswahl, für Lehrenprüfungen nur Lehren. Unklare Geräte lassen sich in der Messmittelverwaltung zuordnen."),
            ("Bearbeitung", "Mit „Bearbeitung beenden“ gebt ihr den Plan wieder frei. Nach drei Minuten ohne Rückmeldung läuft die Sperre ab."),
        ),
    },
    {
        "version": "1.7.1",
        "date": "16.12.2026",
        "title": "Mehrere Empfänger für automatische Meldungen",
        "summary": "Unter Administration → Benachrichtigungen könnt ihr mehrere zuständige Personen auswählen.",
        "changes": (
            ("Zuständigkeiten", "Legt Empfänger für alle Messmittel oder Maschinen fest. Eine eigene Liste am Gerät ersetzt den jeweiligen Standard."),
            ("Zustellung", "Jede Person hat ihren eigenen Lesestatus und entscheidet selbst über Telegram."),
        ),
    },
    {
        "version": "1.7",
        "date": "16.12.2026",
        "title": "Postfach für Teams und Fertigungsaufträge",
        "summary": "Über die Glocke könnt ihr interne Nachrichten mit Anhängen an eine oder mehrere Personen senden.",
        "changes": (
            ("Rundnachrichten", "Wählt bis zu 20 Personen. Jede erhält eine eigene Kopie. Antworten gehen nur an den Absender."),
            ("Anhänge", "Sendet bis zu drei PDF- oder Bilddateien mit insgesamt 8 MB. Nachrichten und Anhänge bleiben in FactoryOS."),
            ("Fertigungsaufträge", "Über „Meine Nachrichten zum Auftrag“ seht ihr euren eigenen Austausch und könnt direkt zum Auftrag schreiben. Dafür braucht ihr und die Empfänger das Auftragsleserecht."),
            ("Zuständigkeiten", "Automatische Empfänger verwaltet ihr unter Administration → Benachrichtigungen mit dem Recht „Zuständigkeiten verwalten“."),
        ),
    },
    {
        "version": "1.6.1",
        "date": "16.12.2026",
        "title": "Persönliches Postfach und interne Nachrichten",
        "summary": "Die Glocke neben dem Profil öffnet den Posteingang für interne Nachrichten und automatische Meldungen.",
        "changes": (
            ("Nachrichten", "Schreibt Kollegen direkt in FactoryOS, antwortet auf Nachrichten und seht gesendete Nachrichten im Postausgang. Die Nachrichten bleiben in der App."),
            ("Administration", "Zuständigkeiten findet ihr unter Administration → Benachrichtigungen. Sie erfordern das neue Recht „Zuständigkeiten verwalten“ oder die Systemadministration."),
            ("Telegram", "Die persönlichen Telegram-Einstellungen bleiben über die Glocke erreichbar."),
        ),
    },
    {
        "version": "1.6",
        "date": "16.12.2026",
        "title": "Persönliche Benachrichtigungen",
        "summary": "Die Glocke neben dem Profil zeigt die Zahl der ungelesenen Meldungen.",
        "changes": (
            ("Zuständigkeiten", "Die QS kann Empfänger für überfällige Prüfungen festlegen. Administratoren können offene Maschinenstörungen einem Empfänger zuweisen."),
            ("Posteingang", "Öffnet das betreffende Messmittel oder die Maschine direkt aus der Meldung. Nicht mehr aktuelle Meldungen wandern in den Verlauf."),
            ("Telegram", "Sobald der Firmenbot eingerichtet ist, könnt ihr den privaten Versand für eure Bereiche einzeln aktivieren."),
        ),
    },
    {
        "version": "1.5.1",
        "date": "16.12.2026",
        "title": "Prüfmittelgruppen selbst verwalten",
        "summary": "Unter Qualität → Messmittel → Prüfmittelgruppen könnt ihr eigene Gruppen anlegen und vorhandene bearbeiten.",
        "changes": (
            ("Gruppen pflegen", "Ändert Nummer, Messmittelart oder Ausführung. Inaktive Gruppen bleiben bei zugeordneten Messmitteln und im Filter erhalten."),
            ("Intervallvorschläge", "Legt für interne und externe Prüfungen eigene Vorschläge fest. Die Fristen und Intervalle bestehender Messmittel bleiben erhalten."),
        ),
    },
    {
        "version": "1.5",
        "date": "16.12.2026",
        "title": "Messmittel intern und extern prüfen",
        "summary": "Die QS kann pro Messmittel zwei unabhängige Prüftermine führen.",
        "changes": (
            ("Prüfmittelgruppen", "Wählt das Messmittel mit Gruppennummer und Ausführung aus. Den Intervallvorschlag könnt ihr für jede Prüfart einzeln übernehmen."),
            ("Getrennte Termine", "Eine bestandene interne Prüfung lässt den externen Termin unverändert und umgekehrt. Bei Altgeräten ordnet ihr die bisherige Frist unter „Bearbeiten“ zu."),
            ("Übersicht und Export", "Ihr könnt nach Gruppe, Ausführung und Prüfart filtern. Die CSV enthält beide Prüfintervalle und Termine."),
        ),
    },
    {
        "version": "1.4.1",
        "date": "16.12.2026",
        "title": "Mehr Platz für die Maschinen-Timeline",
        "summary": "Beim Blättern bleibt ihr an derselben Stelle auf der Seite.",
        "changes": (
            ("Zeitraum wechseln",
             "Die Pfeile laden das nächste oder vorherige Zeitfenster direkt in der Ansicht. Die seitliche Scrollposition bleibt nach Möglichkeit erhalten."),
            ("Informationen bei Bedarf",
             "Das i neben der Überschrift zeigt den Produktionskalender und die Hinweise zur Zeitachse. Die Legende lässt sich unter der Timeline aufklappen."),
        ),
    },
    {
        "version": "1.4",
        "date": "16.12.2026",
        "title": "In der Maschinen-Timeline blättern",
        "summary": "Mit den Pfeilen neben dem Zeitraum springt ihr direkt zum vorherigen oder nächsten Zeitfenster.",
        "changes": (
            ("Schrittweite wie ausgewählt",
             "Bei 7 Tagen springt ihr eine Woche, bei 1 Stunde genau eine Stunde. Auch ein eigener Zeitraum lässt sich um seine gesamte Länge verschieben."),
            ("Zurück zu jetzt",
             "Mit „Zurück zu jetzt“ seht ihr wieder die aktuelle Zeit. Bei festen Zeiträumen bleibt eure Auswahl erhalten. Der Maschinenstatus zeigt beim Blättern weiterhin den aktuellen Stand."),
        ),
    },
    {
        "version": "1.3",
        "date": "16.12.2026",
        "title": "Verfügbarkeit in der Auftragsplanung",
        "summary": "Manuelle Schätzungen lassen sich direkt an der Maschine zurücksetzen.",
        "changes": (
            ("Zurück zur automatischen Planung",
             "„Annahme zurücksetzen“ entfernt den geschätzten Termin und die Begründung. Die Planung berechnet Folgeaufträge neu. Laufende Buchungen und die Reihenfolge bleiben erhalten."),
            ("Zeitumstellung nur bei Bedarf",
             "FactoryOS erkennt die Berliner Ortszeit automatisch. Nur wenn eine Uhrzeit im Herbst zweimal vorkommt, wählt ihr vor oder nach der Umstellung. Bei einer übersprungenen Uhrzeit im Frühjahr erscheint ein Hinweis."),
        ),
    },
    {
        "version": "1.2",
        "date": "16.12.2026",
        "title": "Buchungsjournal und Maschinenstatus",
        "summary": "In der Buchungsübersicht bleibt mehr Platz für die Zeitauswertung.",
        "changes": (
            ("Buchungsjournal aufklappen und sortieren",
             "Öffnet das Journal unter der Auswertung. Ein Klick auf eine Spaltenüberschrift sortiert alle Treffer. Ein zweiter Klick kehrt die Reihenfolge um. Auf dem Handy gibt es dafür ein Auswahlmenü."),
            ("Maschinenstatus vollständig lesbar",
             "Unter „Aktueller Stand“ haben auch längere Hinweise wie „Keine aktive Tätigkeit · Werkzeugzustand ungeklärt“ Platz und verdecken die Maschinenbezeichnung nicht mehr."),
        ),
    },
    {
        "version": "1.1",
        "date": "16.12.2026",
        "title": "Messmittelverwaltung für die QS",
        "summary": "Unter Qualität → Messmittel findet ihr jetzt alle Geräte, ihre Kalibriertermine und die zugehörigen Prüfpläne.",
        "changes": (
            ("Schneller finden",
             "Sucht nach Nummer, Bezeichnung oder Seriennummer. Filter zeigen überfällige, bald fällige und gesperrte Geräte. Die Auswahl könnt ihr als CSV exportieren."),
            ("Kalibrierungen dokumentieren",
             "Erfasst Ergebnis, Prüfstelle und Zertifikat. FactoryOS berechnet den Folgetermin und sperrt das Messmittel bei einer nicht bestandenen Kalibrierung."),
            ("Direkt am Gerät nachsehen",
             "Mit dem QR-Etikett öffnet ihr die Geräteakte auf dem Handy. Dort seht ihr den Status, frühere Kalibrierungen und hinterlegte PDF-Zertifikate."),
            ("Prüfpläne und Aktivitäten",
             "Für neue Lehrenprüfungen stehen nur aktive Messmittel mit gültigem Termin zur Wahl. Änderungen und Kalibrierungen erscheinen auch unter Aktivitäten."),
        ),
    },
)
