# Messmittelverwaltung in FactoryOS

Der Patch basiert auf dem GitHub-Stand 3b3becfc vom 16.12.2026. Den Inhalt des ZIP-Archivs mit seinen Unterordnern in das Hauptverzeichnis des Repositorys übernehmen. Auf dem Raspberry Pi im üblichen FactoryOS-Konto ausführen

```bash
cd /home/factoryos/FactoryOS &&
git pull --ff-only origin main &&
bash scripts/install_gauges.sh
```

Das Skript prüft die bestehende SQLite-Installation, sichert die Datenbank unter /home/factoryos/backups, ergänzt die Tabellen und startet den Dienst neu. Es gibt den Sicherungspfad aus. Bei einer Fehlermeldung die Ausgabe aufbewahren. Die Erweiterung benötigt den vorhandenen Prüfplaner und dessen Tabellen.

## Erste Schritte für die QS

1. Unter Qualität → Messmittel einen Datensatz anlegen. Die Messmittelnummer ist eindeutig und bleibt fest. Messmittelart und Standort lassen sich vorschlagen oder frei eingeben.
2. Das vorgeschlagene Intervall von zwölf Monaten anhand der eigenen Vorgaben prüfen. Das Datum der letzten bestandenen Kalibrierung nur bei gesichertem Nachweis eintragen. Ansonsten bleibt das Gerät ohne Termin und ist noch nicht auswählbar.
3. Über „Kalibrieren“ das Ergebnis buchen. Die Prüfstelle, die Zertifikatsnummer und die Bemerkung sind optional. Nach dem Speichern kann die QS im Verlauf je Eintrag ein PDF bis 8 MB dauerhaft zuordnen. Das Uploadlimit des vorgeschalteten Servers kann niedriger sein. Die Kalibrierung bleibt bei einem Uploadfehler gespeichert.
4. Über die Nummer den Verlauf und die zugeordneten Lehrenprüfungen öffnen. Das QR-Etikett bei 100 % auf 60 × 35 mm drucken. Für die Erzeugung die FactoryOS-Adresse verwenden, die auch vom Handy erreichbar ist. Der QR-Code verweist auf die Geräteakte. Die Anmeldung und die Berechtigungen bleiben erforderlich.
5. Die Übersicht markiert aktive Geräte bis einschließlich 30 Tage vor dem Termin. Am Fälligkeitstag ist das Gerät noch auswählbar. Datum und Fristen richten sich nach Europe/Berlin. Die Zähler beziehen sich auf den Gesamtbestand. Die CSV-Ausgabe berücksichtigt die eingestellten Filter.

## Entscheidungen im Betrieb

- Eine nicht bestandene Kalibrierung oder eine manuelle Sperre löscht den aktuellen Folgetermin. Die bisherigen Kalibriereinträge bleiben erhalten. Zur erneuten Freigabe ist eine bestandene Kalibrierung erforderlich. Geräte außer Betrieb bleiben nach bestandener Kalibrierung außer Betrieb, bis die QS sie aktiviert.
- Änderungen des Intervalls gelten ab der nächsten Kalibrierung. Bei Nachträgen gilt das Datum der letzten Buchung als Untergrenze. Mehrere Einträge am selben Tag sind möglich. Eine erneute Buchung am selben Tag bestimmt den aktuellen Stand.
- Lehrenprüfungen lassen bei der Auswahl, Prüfung und Freigabe nur aktive Messmittel mit gültigem Termin zu. Bereits freigegebene Prüfpläne werden nicht umgeschrieben. Ein Warnhinweis im Editor macht auf nicht mehr einsetzbare Messmittel aufmerksam. Verknüpfte Bezeichnungen sind gegen Änderungen geschützt.
- Ausgemusterte Geräte über „Status ändern“ außer Betrieb setzen. Die Historie bleibt verfügbar. Kalibriertermine werden in der App angezeigt. Es gibt keinen automatischen E-Mail-Versand.
- Die QS benötigt quality.view für Übersicht, Detail und CSV. Zusätzlich erlaubt quality.inspect die Datenpflege und quality.pdf_export das Herunterladen von Zertifikaten und QR-Etiketten. Für das zentrale Aktivitätenprotokoll ist auch activity.view erforderlich.

## Kurzer Funktionstest

Ein Testmessmittel ohne Termin anlegen, eine bestandene Kalibrierung erfassen und den Termin in der Übersicht kontrollieren. Danach bei diesem Testmessmittel eine nicht bestandene Prüfung dokumentieren. Die Akte muss „Gesperrt“ anzeigen, die Lehrenprüfung darf das Gerät nicht mehr zur Auswahl anbieten und die Aktivitäten müssen beide Buchungen enthalten.
