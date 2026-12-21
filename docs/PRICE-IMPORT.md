# Preise übernehmen und Bestandswert berechnen (1.2.2)

## Bereits importierte Erstinventur
Keinen zweiten Erstinventurimport ausführen! In **Import → Preis-Massenimport (bereits vorhandene Artikel)** die nachfolgende Datei laden, Vorschau prüfen und bestätigen. Nur Preisdatensätze werden angelegt. Artikel, Bestände, Lagerorte und QR-/NFC-Kennungen bleiben unangetastet.

Für ChatGPT: Aktuellen Datenstand unter Import → Datenaustausch exportieren und zusammen mit dem Part-DB-Preisexport hochladen. Preise anhand stabiler Artikelkennung, Namen und Identifikationsmerkmalen zuordnen. Kein Preis ohne belegte Quelle, keine erfundenen Lieferanten, Währungen oder Verpackungsmengen. Part-DB-Rohdaten müssen je nach Exportformat zuerst in dieses JSON-Format umgewandelt werden.

```json
{
  "format": "werkstattdb-preise-v1",
  "import_id": "93ee25d0-960d-4c7e-866d-36f369715b24",
  "artikel": [
    {
      "name": "Schrauben M8 x 30",
      "einheit": "Stück",
      "preise": [
        {
          "art": "einkauf",
          "packungspreis": 8.50,
          "packungsmenge": 100,
          "lieferant": "Beispiel-Lieferant",
          "datum": "2025-03-10",
          "quelle": "Part-DB-Export",
          "waehrung": "EUR"
        }
      ]
    }
  ]
}
```

Beispielwerte, keine echten Preise. Für jede neue Datei eine neue UUID. Optional `item_key` aus aktuellem WerkstattDB-Export (empfohlen), `hersteller`, `modell`, `artikelnummer`, `seriennummer` ergänzen. Die Zuordnung verlangt genau einen Treffer und passende Einheit. Keine Mengen- oder Lagerortfelder im separaten Preisformat.

## Noch nicht importierte Erstinventur
Jede Artikelposition im vorhandenen Format `werkstattdb-inventur-v1` kann die gleiche optionale `preise`-Liste enthalten. Mehrfach vorkommende gleiche Preisangaben desselben Artikels werden dedupliziert. Die ursprüngliche Erstinventur-Prüfsumme bleibt preisunabhängig, damit eine Datei nicht durch hinzugefügte Preise erneut Bestände überschreibt. 

Alternative Kurzform: `einkaufspreis` (tatsächlicher Preis pro Artikeleinheit in EUR), optional `lieferant` und `kaufdatum`; `schaetzwert` (geschätzter Wert je Artikeleinheit). Unspezifisches `preis` wird vorsichtshalber als Schätzwert je Artikeleinheit gespeichert. Verwende entweder die strukturierten Preise oder die Kurzform, nicht beides. Unbekannte Preise nicht als null angeben; Felder auslassen. Numerischer Wert 0 bedeutet ausdrücklich kostenlos.

## Preisarten und Statistik
- `einkauf`: tatsächlicher bekannter Einkaufspreis, `datum` optional tatsächliches Kaufdatum.
- `schaetzung`: geschätzter Wert, optionales Schätzdatum.
- `angebot`: unverbindlicher historischer Angebotspreis, optionales Angebotsdatum.
- `packungspreis`: EUR je Packung, `packungsmenge`: Artikeleinheiten pro Packung. Einzelpreis = Preis / Packungsmenge. Einzelpreis ohne Packung: Packungsmenge 1. Lieferant als strukturierte Textangabe je Preis gespeichert, kein neuer primärer Artikellieferant und kein aktuelles Einkaufsangebot automatisch angelegt.
- Der Bestandswert priorisiert tatsächliche Einkaufspreise, danach Schätzwerte, danach Angebote. Innerhalb der Preisart gewinnt das jüngste bekannte Datum (bei gleichem Datum wird ein gebuchter Wareneingang bevorzugt); undatierte Angaben sind nachrangig. Bei geänderter Artikeleinheit werden unpassende Preise nicht verwendet. Unbewertete Artikel bleiben ausgewiesen.
- Historische Preise erzeugen keine Wareneingänge oder Ausgaben. Ohne tatsächliche historische Kaufmenge sind vergangene Gesamtausgaben nicht rekonstruierbar. Der Wareneingangswert bleibt auf tatsächlich in WerkstattDB gebuchten Bestellungen basiert.
- Preisverlauf am Artikel und im Einkauf. Angaben werden angehängt, vorhandene Angaben nicht überschrieben; identische Preisdatensätze werden übersprungen.
- Kein direkter SQL-Dump-/CSV-Preisimport; zuvor in das JSON-Schema konvertieren. Quellenangaben sind keine Verifizierung. Preise, die nur in Freitext/Eigenschaften gespeichert sind, werden nicht automatisch als Preis interpretiert.
- Max. 250 Artikel/1500 verschiedene Preise/1 MB je Datei; pro Artikel höchstens 30 Preise. Vorschau und Bestätigung erforderlich; falsche, veraltete oder mehrdeutige Datei wird nicht gebucht. Datensicherung vor dem Update erstellen.
