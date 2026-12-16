# Messmittelverwaltung in FactoryOS

Version 1.5.1 baut auf FactoryOS 1.5 auf. Den Inhalt des ZIP-Archivs mit seinen Unterordnern in das Hauptverzeichnis des Repositorys übernehmen. Auf dem Raspberry Pi im üblichen FactoryOS-Konto ausführen

```bash
cd /home/factoryos/FactoryOS &&
git pull --ff-only origin main &&
bash scripts/install_gauges.sh
```

Das Skript prüft die bestehende SQLite-Installation, sichert die Datenbank unter /home/factoryos/backups, ergänzt die Tabellen und startet den Dienst neu. Es gibt den Sicherungspfad aus. Bei einer Fehlermeldung die Ausgabe aufbewahren. Die Erweiterung benötigt den vorhandenen Prüfplaner und dessen Tabellen.

## Prüfmittelgruppen ab Version 1.5.1

Unter **Qualität → Messmittel → Prüfmittelgruppen** stehen die 13 bisherigen Gruppen nach dem Update als bearbeitbare Einträge zur Verfügung. Beim erneuten Ausführen des Installationsskripts bleiben eigene Änderungen erhalten.

1. Mit **Gruppe anlegen** eine eindeutige Nummer, die Messmittelart und die Ausführung wählen. Auch Buchstaben sind möglich, etwa PM-130. Die App speichert die Nummer in Großbuchstaben.
2. Vorschläge für intern und extern getrennt eintragen oder leer lassen. Erlaubt sind 1 bis 120 Monate. Beim Anlegen und Bearbeiten von Messmitteln kann die QS jeden Vorschlag einzeln übernehmen.
3. Die Zahl in der Spalte **Messmittel** öffnet die zugehörigen Geräte. Wer die Nummer, Art oder Ausführung einer bereits verwendeten Gruppe ändert, bestätigt die Übernahme für die angezeigte Anzahl. Gerätenamen, Prüfintervalle, Termine und Nachweise bleiben erhalten.
4. Über **Bearbeiten → Status → Inaktiv** verschwindet die Gruppe aus der Neuauswahl. Bereits zugeordnete Messmittel behalten sie. Im Gruppenverzeichnis kann die QS sie wieder aktivieren.

Mit quality.view lässt sich die Übersicht lesen. Für Änderungen ist zusätzlich quality.inspect erforderlich. Unter Aktivitäten sind Einträge im Bereich Prüfmittelgruppen mit activity.view und quality.view sichtbar.

## Umstellung auf Version 1.5

Die Erweiterung ergänzt nur Spalten. Vorhandene Prüftermine, Zuordnungen zu Prüfplänen, Zertifikate und Buchungen bleiben bestehen. Die frühere Einzelprüfung war weder als intern noch als extern gekennzeichnet.

1. Im Filter „Prüfart“ die Option „Noch nicht zugeordnet“ wählen.
2. Über „Zuordnen“ die Gruppe und die Prüfart des bisherigen Termins festlegen. Das bisherige Intervall prüfen. Die alte Frist bleibt beim Speichern unverändert.
3. Bei Bedarf das zweite Intervall ergänzen. Dafür anschließend unter „Kalibrierung erfassen“ einen eigenen Nachweis eintragen. Sind beide Prüfarten vorgesehen, ist das Messmittel erst mit zwei gültigen Terminen einsetzbar. Historische Buchungen bleiben als Altbestand erkennbar.

## Erste Schritte für die QS

1. Unter Qualität → Messmittel eine Prüfmittelgruppe auswählen. Die Auswahl „120 · Messschieber · digital“ setzt Messmittelart und Ausführung. Die Bezeichnung ist anpassbar, solange sie in keinem Prüfplan verwendet wird. Die Messmittelnummer bleibt fest.
2. Intern, extern oder beide Intervalle in Monaten eintragen. Ein leeres Feld bedeutet, dass diese Prüfung nicht geplant ist. Die Schaltfläche „Vorschlag übernehmen“ trägt den Gruppenwert nur im jeweiligen Feld ein. Die QS legt die Intervalle verbindlich fest. Für Gruppe 800 und individuelle Arten gibt es keinen automatischen Vorschlag. Das letzte bestandene Prüfdatum nur bei gesichertem Nachweis eintragen.
3. Über „Kalibrieren“ die Prüfart wählen und das Ergebnis buchen. Prüfstelle, Zertifikatsnummer und Bemerkung sind optional. Im Verlauf kann die QS je Eintrag ein PDF bis 8 MB dauerhaft zuordnen. Das Uploadlimit des vorgeschalteten Servers kann niedriger sein. Die Kalibrierung bleibt bei einem Uploadfehler gespeichert.
4. Über die Nummer den Verlauf und die zugeordneten Lehrenprüfungen öffnen. Das QR-Etikett bei 100 % auf 60 × 35 mm drucken. Für die Erzeugung die FactoryOS-Adresse verwenden, die auch vom Handy erreichbar ist. Der QR-Code verweist auf die Geräteakte. Die Anmeldung und die Berechtigungen bleiben erforderlich.
5. Die Übersicht markiert aktive Geräte bis einschließlich 30 Tage vor dem Termin. Am Fälligkeitstag ist das Gerät noch auswählbar. Datum und Fristen richten sich nach Europe/Berlin. Die Zähler beziehen sich auf den Gesamtbestand. Die CSV-Ausgabe berücksichtigt die eingestellten Filter.

## Entscheidungen im Betrieb

- Eine nicht bestandene Prüfung sperrt das Gerät und hebt den Folgetermin dieser Prüfart auf. Die andere Frist bleibt erhalten. Eine bestandene Prüfung der jeweils anderen Art hebt die Sperre nicht auf. Eine manuelle Sperre hebt beide Folgetermine auf.
- Eine Intervalländerung gilt ab der nächsten Prüfung der jeweiligen Art. Zum Beenden einer Prüfart das Intervall leeren und die Änderung bestätigen. Mindestens eine Prüfart bleibt erforderlich. Offene Fehlprüfungen können nicht auf diesem Weg entfernt werden.
- Jede Prüfart hat ein eigenes letztes Prüfdatum. Nachträge davor sind ausgeschlossen. Am selben Tag ist die letzte Buchung maßgeblich. Wenn alle Nachweise vorliegen, entscheidet der frühere Termin über den Einsatz. Die Kombination der Filter „Prüfart“ und „Fälligkeit“ prüft gezielt die ausgewählte Frist. Die Zähler beziehen sich immer auf den Gesamtbestand.
- Lehrenprüfungen lassen bei der Auswahl, Prüfung und Freigabe nur aktive Messmittel mit gültigem Termin zu. Bereits freigegebene Prüfpläne werden nicht umgeschrieben. Ein Warnhinweis im Editor macht auf nicht mehr einsetzbare Messmittel aufmerksam. Verknüpfte Bezeichnungen sind gegen Änderungen geschützt.
- Ausgemusterte Geräte über „Status ändern“ außer Betrieb setzen. Die Historie bleibt verfügbar. Kalibriertermine werden in der App angezeigt. Es gibt keinen automatischen E-Mail-Versand.
- Die QS benötigt quality.view für Übersicht, Detail und CSV. Zusätzlich erlaubt quality.inspect die Datenpflege und quality.pdf_export das Herunterladen von Zertifikaten und QR-Etiketten. Für das zentrale Aktivitätenprotokoll ist auch activity.view erforderlich.

## Kurzer Funktionstest

Ein Testmessmittel ohne Termin anlegen, eine bestandene Kalibrierung erfassen und den Termin in der Übersicht kontrollieren. Danach bei diesem Testmessmittel eine nicht bestandene Prüfung dokumentieren. Die Akte muss „Gesperrt“ anzeigen, die Lehrenprüfung darf das Gerät nicht mehr zur Auswahl anbieten und die Aktivitäten müssen beide Buchungen enthalten.
