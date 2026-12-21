# WerkstattDB – Batch-Erstinventur (ab 0.4.6)

1. In ChatGPT die Bestände eines Schranks, Regals oder Raums diktieren; Unklarheiten klären.
2. ChatGPT eine UTF-8-JSON-Datei im unten beschriebenen Format erstellen lassen.
3. WerkstattDB über Home Assistant öffnen, Tab **Import**, Datei wählen oder JSON einfügen, **Import prüfen**.
4. Vorschau kontrollieren. Positionen können korrigiert/entfernt werden; weitere Änderungen direkt im JSON. Danach erneut prüfen.
5. Neuanlagen und Änderungen vorhandener Bestände separat bestätigen, dann den Import verbindlich bestätigen.

## Format

```json
{
  "format": "werkstattdb-inventur-v1",
  "import_id": "d75aac34-d585-4da9-bcae-7158c3d720a2",
  "lagerorte": [
    ["Garage", "Schrank 5", "Fach 3"]
  ],
  "artikel": [
    {
      "name": "Schrauben M8 x 30",
      "typ": "Verbrauchsmaterial",
      "menge": 200,
      "einheit": "Stück",
      "lagerort": ["Garage", "Schrank 5", "Fach 2", "Kiste 3"]
    }
  ]
}
```

**Beispiel, keine echten Bestände.** Pro neuer Inventurdatei eine neue UUID erzeugen. Bei Korrekturen vor dem Import dieselbe UUID verwenden.

- Die Menge ist der **gezählte Sollbestand pro Artikel und Lagerort**, kein Zugang. Null ist ein ausdrücklich gezählter Nullbestand; unbekannte Mengen nicht erfinden.
- Nicht aufgeführte Artikel und Lagerorte bleiben unverändert. Mehrfach vorkommende identische Artikel am gleichen Lagerort vorab zusammenfassen. Derselbe Artikel an verschiedenen Lagerorten ist erlaubt.
- Lagerorte als vollständige Pfade von der obersten Ebene nach innen angeben. Jede Ebene ist ein eigener Array-Eintrag. Komma, › und > sind in Ebenennamen hier nicht erlaubt. Leere Lagerorte können über lagerorte separat angelegt werden; das Array darf leer sein. Auch reine Lagerortdateien sind möglich.
- Pflichtfelder je Artikel: name, einheit, menge, lagerort. Optionale Felder: hersteller, modell, artikelnummer, seriennummer, beschreibung, typ. Unbekannte optionale Werte auslassen oder null verwenden. Typen: Werkzeug, Elektrowerkzeug, Verbrauchsmaterial, Material, Maschine, Sonstiges. Ohne Typ wird ein neuer Artikel als Werkzeug angelegt.
- Bestehende Artikel werden anhand des exakten normalisierten Namens und angegebener Identifikationsmerkmale gesucht. Mehrdeutige Treffer und abweichende Einheiten verhindern den Import. Bestehende Stammdaten werden nicht überschrieben; neue Artikel und ähnliche Namen sorgfältig prüfen.
- Vorhandene QR-/NFC-Kennungen bleiben unangetastet. Neue Lagerorte erhalten automatisch eine QR-Kennung.
- 250 Artikelpositionen, 250 zusätzliche Lagerortpfade, 1000 unterschiedliche Pfad-Ebenen, maximal 12 Ebenen pro Pfad, maximal 1 MB JSON-Anfrage inklusive Freigabedaten.
- Eine erfolgreich importierte UUID und der normalisierte Dateiinhalt werden als Prüfsummenmerkmal in SQLite erfasst; Wiederholung auch mit neuer UUID und geänderter Zeilenreihenfolge wird abgelehnt. Geänderte Inhalte sind eine neue Inventur und bedürfen einer neuen Prüfung und Freigabe. Die Originaldatei wird nicht gespeichert.
- Import ist atomar. Wenn sich der geprüfte Bestand oder eine relevante Zuordnung ändert, muss die Vorschau neu erstellt werden. Ein Neustart macht alte Freigaben ungültig.
- Fotos können in ChatGPT zur Identifizierung helfen; Bilddateien werden in diesem Format nicht importiert. Keine separate Hersteller-Stammdatenanlage ohne Artikel, kein Verschieben vorhandener Lagerorte durch den Import.
- Kein API-Abo, keine Cloud-Anbindung in WerkstattDB, kein neuer Port. Der normale Siri-Kurzbefehl bleibt unverändert.

## Optionale Erweiterungen ab 0.4.7

Für neue Artikel zusätzlich möglich: `"synonyme": "Schraube; Sechskantschraube"` (Text, maximal 1000 Zeichen) und `"eigenschaften": {"Länge": "30 mm", "Oberfläche": "verzinkt"}` (bis 40 kurze Textpaare). Nur bekannte Angaben verwenden. Vorhandene Stammdaten bleiben unverändert; abweichende Angaben werden in der Vorschau gemeldet. Die bisherigen Dateien und Import-IDs bleiben kompatibel.

Ab 0.4.8 kann eine neu importierte Gruppe von Bestandsänderungen über den Bestandstab storniert werden, solange keine spätere Buchung ihre Positionen verändert hat. Stammdaten und angelegte Lagerorte bleiben bestehen. Die Import-ID bleibt auch nach dem Storno verbraucht.

## Optionale Preise ab 1.2.2

Erstinventurdateien können optionale Preisangaben je Artikel enthalten. Siehe [Preisimport und Bestandsbewertung](PRICE-IMPORT.md). Bereits importierte Inventurdateien nicht erneut einspielen; stattdessen den separaten Preisimport nutzen.
