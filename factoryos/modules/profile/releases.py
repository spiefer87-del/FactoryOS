"""FactoryOS-Patch-Notes. Neue Versionen oben ergänzen, bestehende Einträge stehen lassen.

Der erste Eintrag bestimmt die Versionsanzeige und den persönlichen Lesestand.
Jede Veröffentlichung erhält eine eigene Versionsnummer als Text, z. B. "1.10".
"""
RELEASES = (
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
