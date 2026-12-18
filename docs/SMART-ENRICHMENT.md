# WerkstattDB 1.2 – Werkstattassistent und Artikelanreicherung

Die neuen Funktionen laufen im Home-Assistant-Ingress. Die Daten bleiben lokal. Keine automatische Übermittlung an einen externen Anbieter. Die optionale Online-GTIN-Abfrage sendet nur nach ausdrücklicher Bestätigung die Kennung an Open Products Facts. Die ursprüngliche Siri-Variante bleibt unverändert.

## Werkstattassistent (1.1)
Unter **Assistent** Fragen schreiben, mit der bestehenden lokalen Whisper-Erkennung diktieren oder per iPhone-Tastaturdiktat eingeben:
- Wo sind Schrauben M8?
- Wie viele Schrauben M8 habe ich?
- Bedarf 12 Stück Schrauben M8
- Was fehlt für Projekt Regal?
- Alternativen für Schrauben M8
- Was muss ich nachbestellen?
- Entnahme 2 Stück Schrauben M8 aus Schrank 1; Zugang 5 Stück Schrauben M8 in Schrank 2

Mehrere Fragen durch Semikolon trennen. Die lokale regelbasierte Verarbeitung versteht diese Muster, kein frei generierendes Sprachmodell. Alternativen stammen aus gepflegten Varianten; Zubehörverknüpfungen sind keine automatisch geprüfte Kompatibilität. Projektbedarf bezieht sich auf bestehende Projekte oder konkret eingegebene Mengen. Ein unbekanntes Bauvorhaben wird nicht automatisch in eine Stückliste zerlegt.

Buchungswünsche benötigen eindeutige exakte Artikel- und Lagerortnamen. Die Menge bezieht sich auf die gespeicherte Artikeleinheit. Die Vorschau zeigt Vorher/Nachher; erst ausdrücklich bestätigen. Mehrere Buchungen werden atomar durchgeführt, bei veralteter Vorschau oder verletzter Reservierung wird nichts gespeichert. Unklare Wünsche werden nicht gebucht. Maximal zehn Anfragen. 

## Referenzimport
CSV/TSV oder JSON-Export in die getrennte Referenztabelle importieren, maximal 30.000 Artikel / 12 MB pro Datei. Keine Bestands-, Lagerort- oder Seriennummernübernahme. Beispiel CSV:

```csv
name;manufacturer;part_number;model;description;category;gtin
Schrauben M8;Beispiel;M8-30;M8x30;Verzinkt;Befestigung;
```

JSON: Liste von Objekten mit denselben Feldern sowie optional properties (Objekt aus Textwerten) und aliases (Semikolon-getrennt). Auch oberste Objekte mit articles/parts/items werden akzeptiert. Deutsche Feldnamen wie Hersteller, Artikelnummer und Bezeichnung sowie MPN werden unterstützt. Part-DB-Versionen haben unterschiedliche Exportformate; ein roher SQL-Dump oder vollständiges Backup wird nicht direkt eingespielt. Ggf. vorher in dieses Format umwandeln. Doppelte Importzeilen derselben Quelle werden übersprungen.

## Artikelpflege
1. Artikel auswählen, lokale Quellen prüfen (Name allein = niedrige Sicherheit; GTIN oder Hersteller und Modell/Artikelnummer = hohe Übereinstimmung).
2. EAN/GTIN manuell erfassen oder per Kamera scannen (Prüfziffer erforderlich; UPC-E wird nicht getrennt expandiert). Foto-OCR erkennt beschriftete Typenschildfelder. Seriennummern werden nicht durch die Anreicherung übertragen.
3. Einzelne vorgeschlagene Felder prüfen und übernehmen. Bestehende Werte werden nicht überschrieben; abweichende Vorschläge können im normalen Artikeleditor separat geprüft werden. Angaben zur Quelle und zur angegebenen Vertrauensstufe bleiben gespeichert; die Einstufung ist keine unabhängige Verifizierung.
4. Eine lokale Stapelprüfung durchsucht bis zu 20 unvollständige Artikel pro Durchgang. Nur jeweils eine eindeutige starke Referenz wird als Vorschlag ausgegeben. Startposition wählen, um weitere Artikel zu prüfen.
5. Für externe Recherche einen Einzelauftrag oder Batch-JSON für bis zu 100 unvollständige Artikel herunterladen. Der Auftrag enthält nur Produktstammdaten (keine Bestände, Lagerorte, internen Zugangsdaten oder Seriennummernfelder). Freitext vor externer Weitergabe prüfen. Die Aufgabe in ChatGPT hochladen, recherchieren lassen und Ergebnis als JSON importieren. Die Produkt-Websuche öffnet nur nach Klick einen externen Suchdienst.

Rechercheergebnis: format "werkstattdb-enrichment-v1", articles als Liste mit item_id, identity (aus Auftrag unverändert), data (manufacturer, model, part_number, description, aliases, category, gtin, properties), source, confidence ("hoch", "mittel" oder "niedrig"). Konflikte zwischen Quellen vor Import auflösen. Maximal 200 Einträge pro Vorschau.

Optionaler öffentlicher Barcode-Abgleich via [Open Products Facts](https://world.openproductsfacts.org/) (experimentelle, nicht vollständige Datenbank; kein Anspruch auf Treffer oder Verfügbarkeit). Marken-, Produktname-, Kategorie- und Packungsangaben erscheinen als ungeprüfte technische Eigenschaften mit Quellenlink. Kein universeller Internet-Produktdienst, kein automatisches Web-Scraping, kein automatischer Download von Produktbildern/Handbüchern. Quellen und Linkinformationen können in den Eigenschaften gespeichert werden; vorhandene Nextcloud-Dokumentfunktion bleibt verfügbar. Ein tatsächlicher Part-DB-Dump muss anhand des konkreten Exportformats separat getestet werden. HAOS/iPhone-Kamera und Diktat sind nach dem Update praktisch zu prüfen.
