# Inkrementeller Datenaustausch mit ChatGPT (1.2.1)

## Ablauf nach der Erstinventur

1. Initiale Inventur wie bisher im oberen Importfeld mit `werkstattdb-inventur-v1` importieren. Sie zählt absolute Bestände. Bereits erzeugte QR- und NFC-Kennungen bleiben erhalten.
2. Unter **Import → Datenaustausch mit ChatGPT** den aktuellen Datenstand exportieren. Die Datei enthält die Datenbankkennung, Artikelkennungen, Lagerort-QR-Schlüssel, aktuelle Mengen, Reservierungen und Revisionen sowie eine Formatbeschreibung.
3. Diese Datei im Inventur-Chat hochladen. Änderungen (Zugänge, Entnahmen, Umbuchungen und Stammdaten) mit eindeutigen Ereignis-UUIDs sammeln. Nicht gleichzeitig dieselben Bewegungen lokal buchen.
4. Eine neue Änderungsdatei erzeugen lassen, im unteren Importfeld hochladen, Vorschau prüfen und bestätigen. Die Datei ist kein Erstinventurimport.
5. Nach erfolgreichem Import neuen Datenstand exportieren und im Chat verwenden. Nur die seitdem neuen Ereignisse übertragen. Das Protokoll zeigt die letzten 100 Importdateien mit Zeitpunkt und Ereignisanzahl; der Export enthält die Ereigniskennungen der letzten Datei.

Bereits importierte Dateien oder Ereignisse werden abgelehnt. Bei einem Konflikt wird die gesamte Datei zurückgerollt. Nicht einfach neue UUIDs erfinden: aktuellen Stand exportieren und abgleichen, welche Änderungen wirklich noch fehlen. Korrekturen vor erfolgreichem Import behalten ihre UUIDs. Alle Datenübertragungen erfolgen manuell, es gibt keine automatische Verbindung zwischen ChatGPT und Home Assistant.

## Beispiel (Platzhalter)

```json
{
  "format": "werkstattdb-changes-v1",
  "dataset_id": "aus dem Export unverändert übernehmen",
  "batch_id": "50a985c4-5e76-4fad-90bf-2140ab93d9ed",
  "events": [
    {
      "kind": "stock",
      "event_id": "523f8cc3-017d-49cc-a6ec-9ced33dab490",
      "item_key": "WDB-ITEM-11111111111111111111111111111111",
      "location_key": "WDB-LOC-22222222222222222222222222222222",
      "expected_quantity": 20,
      "expected_revision": 15,
      "delta": -2,
      "unit": "Stück",
      "reason": "Verbrauch",
      "occurred_at": "2026-12-21T14:30:00+01:00"
    }
  ]
}
```

Die Kennungen und Zahlen im Beispiel sind keine echten Inventardaten. UUIDs in jeder echten Datei eindeutig erzeugen. Das Feld `occurred_at` ist optional; wenn angegeben, ISO-8601 mit Zeitzone. Der ursprüngliche Zeitpunkt wird in der Bestandsbewegung gespeichert, der Importzeitpunkt im Protokoll. Ohne Angabe gilt der Buchungszeitpunkt.

## Ereignisarten
- `stock`: positive/negative Änderung, nicht gezählter Bestand; erwartete Menge und Stock-Revision aus Export, Einheit muss passen.
- `transfer`: beide Lagerortschlüssel, erwartete Mengen und Revisionen, positive Menge und Einheit.
- `location_create`: neue Kennung `WDB-LOC-` + 32 kleine UUID-Hexzeichen, Name, parent_key (null für oberste Ebene).
- `location_update`: bestehende Kennung, bisherige Revision, Zielname und Ziel-Überort. QR/NFC bleiben unverändert, auch bei Umzug samt Inhalt.
- `item_create`: neue Kennung `WDB-ITEM-` + 32 kleine UUID-Hexzeichen, data mit name/unit/item_type und optionalen Stammdaten. Bei gleichnamigen Artikeln muss der vorhandene Schlüssel geprüft werden.
- `item_update`: bestehende Kennung und erwartete Revision, data mit explizit geänderten Feldern. Einheitsänderung, Löschungen, QR/NFC-Änderungen, Fotos und Dokumente sind nicht im Änderungsformat enthalten. Eigenschaften werden bei ausdrücklicher Änderung als gesamtes Objekt übertragen.

Das genaue Feldschema ist zusätzlich im Export enthalten. Ereignisse in zeitlicher Reihenfolge anordnen. Neu angelegte Orte/Artikel zuerst anlegen, dann referenzieren (Stammdatenrevision 0). Bei mehreren Stamm-/Lagerortupdates desselben Objekts Revision pro Änderung um 1 erhöhen. Für mehrere Bestandsbewegungen desselben Artikel-Lagerort-Paars innerhalb einer Datei die ursprüngliche Stock-Revision aus dem Export beibehalten, die erwartete Menge jeweils fortschreiben. Kein Bestandspaar im Export = Menge 0, Revision 0. Max. 250 Ereignisse und 1 MB pro Änderungsdatei; größere Änderungen in getrennten Dateien mit jeweils aktualisiertem Export verarbeiten.

## Sicherheit
- Der Export enthält private Inventardaten, einschließlich optionaler Seriennummern und Freitext, aber keine Nextcloud-Zugangsdaten, Fotos oder Belege. Vor externer Weitergabe prüfen.
- Artikelkennungen werden bei der Migration erzeugt und dürfen nicht wiederverwendet werden. Alte QR-Tokens werden nicht neu erzeugt. Die Vorschau simuliert den vollständigen Import in SQLite und rollt zurück; erst Bestätigung und erneute Konfliktprüfung speichern.
- Zurücksetzen einer Datenbank auf eine alte Sicherung kann auch das Importprotokoll zurücksetzen. Danach immer neu exportieren und tatsächliche Bestände abgleichen. Eine importierte Ereigniskennung bleibt auch nach manuellem Storno verbraucht.
- Vor Update vollständiges Home-Assistant-Backup anlegen und die Migration im echten HAOS testen.
