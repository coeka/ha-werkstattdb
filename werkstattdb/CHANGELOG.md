# Änderungsprotokoll

## 1.2.4
- Fehlende HTTP-Route für das QR-Druckmodul ergänzt. QR-Etiketten lassen sich wieder öffnen; A4-Formate 24/30 unverändert.
- Verständliche Rückmeldung bei fehlendem Druckmodul oder blockiertem Druckfenster, aktualisierter App-Cache und HTTP-Regressionstest.

## 1.2.3
- Kompakter DIN-A4-Druck für einzelne, ausgewählte und alle QR-Etiketten: 30 pro Seite (5 × 6), optional 24 (4 × 6).
- Feste Millimetermaße, explizite Seitenumbrüche, QR-Ruhezone mit vier Modulen und Prüfung der Bildladefehler vor dem Drucken; bestehende QR-/NFC-Kennungen bleiben gültig.

## 1.2.2
- Erstinventur übernimmt optionale strukturierte Euro-Preise und zeigt sie in der Vorschau; bestehende Inventurdateien bleiben kompatibel.
- Eigenständiger, geprüfter Preis-Massenimport für vorhandene Artikel nach stabiler Artikelkennung oder eindeutigen Stammdaten, ohne Bestandsänderung.
- Einkaufspreise, Packungsgrößen, Lieferantenangabe, optionales Datum und Quelle, Schätzwerte und historische Angebotspreise.
- Preisverlauf am Artikel und im Einkauf; Bestandswert nach Einkaufspreis-, Schätz- und Angebotsbasis aufgeteilt. Historische Preisimporte erzeugen keine Wareneingänge oder Ausgaben.

## 1.2.1
- Separater ChatGPT-Änderungsimport und Bestands-/Stammdatenexport mit dauerhaft eindeutigen Artikel- und Lagerortschlüsseln.
- Zugänge, Entnahmen, Umbuchungen, Stammdatenänderungen, neue Artikel/Lagerorte und Hierarchieänderungen in einer atomaren Vorschau.
- Schutz vor doppelten Datei-/Ereignisimporten, veralteten Revisionen, Mengen- und Reservierungskonflikten; Importprotokoll und optional tatsächlicher Bewegungszeitpunkt.
- Bestehende QR-/NFC-Kennungen und Erstinventurformat unverändert.

## 1.2.0
- Lokale Artikelanreicherung: getrennte Referenzdaten (JSON/CSV), Barcode-Erfassung, OCR, lokaler Vergleich, Rechercheaufträge und überprüfter Batch-Import.
- Bestehende Werte bleiben geschützt; Quellen und angegebene Vertrauensstufe werden pro übernommenem Feld gespeichert.
- Optionale GTIN-Abfrage bei Open Products Facts nur nach ausdrücklicher Bestätigung; externe Webrecherche per Klick oder ChatGPT-Rechercheauftrag. Keine externe KI-API, keine automatische Internetübermittlung.

## 1.1.0 (in 1.2.0 enthalten)
- Lokaler Werkstattassistent für Freitextfragen, Alternativvarianten, vorhandene Projekte und Materialbedarf, geführte Sammelbuchungen mit Konflikt- und Reservierungsprüfung. Lokales Whisper-Diktat und iPhone-Tastaturdiktat.

## 1.0.0
- Lagerplanung: Vorschläge aus vorhandenen ähnlichen Artikeln, Platzbelegung nach Artikelpositionen, Variantenfamilien, Reststücke, Sammelumbuchung, Lagerortinventur und QR-Auswahl zum Drucken.
- Einkauf: Lieferantenangebote, Packungsgrößen, Preisverlauf, Einkaufsbedarf nach Lieferant, Bestellungen, Teilwareneingänge, Belegdateien, Belegtext/OCR zur Zuordnung.
- Automatische tägliche und manuelle SQLite-Sicherungen, Integritätsprüfung, geprüfte Wiederherstellung nach Neustart und strukturierter JSON-Export.
- Mobil optimierte Navigation, bedarfsgerechte QR-Erzeugung, Cache für statische Dateien und zusätzliche Tests.
- Vorgezogene Werkstattstatistik: geschätzter Bestandswert, Entnahmen je Einheit, Einkaufskosten, häufig bewegte und länger nicht bewegte Artikel, Ausleihen.
- Alle Daten bleiben lokal; Ausnahmen sind bereits konfigurierte optionale Integrationen. LED-Beleuchtung, neue Assist-Funktionen, QR-/NFC-Automatisierung und Versionen 1.1–1.5 bleiben zurückgestellt.

## 0.7.0
- Projekte, Materialbedarf, verbindliche Reservierungen, Verbrauch, fehlende Materialien, Einkaufslisten sowie Plan-/Istkosten.

## 0.6.0
- Lokale OCR von Typenschildern und Verpackungen, Katalogabgleich und Vorschläge für vorhandene Lagerorte.
- Geprüfter Import manueller Bild-KI-JSON-Auswertung aus dem Erstinventur-Chat, optionaler privater LAN-Vision-Server; keine automatische Buchung.

## 0.5.0
- Optionaler, token-geschützter Nur-Lese-Status und Home-Assistant-Paket für Bestände, Ausleihe und Wartung.
- LED-Beleuchtung, neue Assist-Integration und QR-/NFC-Automatisierung ausdrücklich zurückgestellt.

## 0.4.9
- Werkzeugausleihe/Rückgabe, Defekt/Fehlt-Kennzeichnung, Wartungspläne und Verlauf, Zubehör/Ersatzteilbeziehungen.
- Vorhandene Artikelbilder und Nextcloud-Dokumente bleiben nutzbar.

## 0.4.8
- Mindestbestandsbasierte Nachbestellliste mit Textdatei-Export.
- Gezählten Bestand je Lagerort mit Konfliktprüfung korrigieren.
- Buchungshistorie mit Vorher-/Nachher-Werten und gruppierten Stornos (manuell, Siri, Umbuchung, lokale Stimme, Batch).
- Dubletten anhand Name, Alias oder Artikelnummer vorschlagen und ausdrücklich zusammenführen; Ziel-ID, Bestände, Dokumente und Historie bleiben erhalten.
- Vorhandene Buchungen ohne sichere Vorher-Werte bleiben lesbar, aber nicht stornierbar.

## 0.4.7
- Lokale fehlertolerante Artikelsuche mit Synonymen, Alias, technischen Eigenschaften und Längenfiltern.
- Suchergebnisse und Assist-Antworten zeigen vollständige Lagerortpfade. QR/NFC-Lagerortansicht umfasst auch Unterlagerorte.
- Technische Eigenschaften und alternative Namen im Artikeleditor und optionalen Batch-Import.
- PWA-Mikrofon-Suche über vorhandene lokale Whisper-Engine; iPhone-Tastaturdiktat als Alternative.

## 0.3.3
- Spracheingabe kann neue Hersteller erkennen, zur Prüfung anzeigen und erst nach Bestätigung anlegen.
- Spracheingabe kann hierarchische Lagerorte in einer Aufnahme anlegen, z. B. „Werkstatt, Schrank 2, Fach 4“.
- Alternativ wird die umgekehrte Form „Fach 4 unter Schrank 2 unter Werkstatt“ verstanden.
- Bereits vorhandene Lagerorte und Hersteller werden erkannt und nicht doppelt angelegt.
- Für jeden neuen Lagerort wird der übergeordnete Ort in der Vorschau angezeigt und kann vor dem Speichern geändert werden.
- Hersteller, Lagerorte und bis zu fünf Artikel-/Bestandsaktionen können gemeinsam geprüft und in einem Bestätigungsschritt gespeichert werden.
- Jeder neue Lagerort erhält automatisch eine dauerhafte QR-Kennung; bestehende Hierarchie und QR-Kennungen bleiben erhalten.

## 0.3.2
- Unbekannte Artikel werden in der Sprachvorschau deutlich als Neuanlage markiert.
- Neuanlagen müssen ausdrücklich ausgewählt werden; bestehende Artikel werden vor versehentlichen Dubletten geschützt.
- Hersteller können bei neuen Artikeln aus dem gesprochenen Text erkannt und zugeordnet werden.
- Mengenparser berücksichtigt Zahlen in Verbindung mit Einheiten und Dezimal-Kommas/Punkten, damit Modellnummern wie M6 nicht versehentlich als Menge gelesen werden.


## 0.3.1
- Lokale Offline-Spracherkennung mit Whisper.cpp ergänzt; kein Cloud-Abo und keine externe KI-API.
- Das Whisper-Modell wird einmalig in den persistenten Add-on-Konfigurationsordner geladen; Aufnahmen werden temporär im Arbeitsspeicher verarbeitet und gelöscht.
- Unbekannte Artikel werden deutlich markiert und müssen vor einer Neuanlage ausdrücklich ausgewählt werden.
- Bereits vorhandene Hersteller können bei neuen Artikeln per Sprache erkannt und zugeordnet werden.
- Bis zu fünf Artikel pro Aufnahme erfassen.
- Erkannte Artikel, Menge, Einheit, Zugang/Entnahme und Lagerort werden vor der Buchung einzeln angezeigt und können korrigiert werden.
- Erst nach ausdrücklicher Bestätigung werden Artikel angelegt und Bestände gebucht.
- Mikrofonaufnahme wird im Browser als WAV an Home Assistant übertragen; die Spracherkennung läuft lokal im Add-on.
- PWA-Cache aktualisiert.

## 0.3.0
- Artikel vollständig anlegen, bearbeiten und löschen; Löschen nur ohne Restbestand.
- Artikelstammdaten um Lieferant, Kategorie, Zustand, Mindestbestand, Fotos und Detailansicht erweitert.
- Fotos für Artikel und Lagerorte; Bilddateien liegen im persistenten Add-on-Konfigurationsordner.
- Hierarchische Lagerorte bearbeiten, verschieben und löschen; Zyklen und Löschen belegter Lagerorte werden verhindert.
- NFC-Kennung je Lagerort speicherbar; QR- und NFC-Kennung werden über denselben Lagerortdatensatz aufgelöst.
- Bestände zwischen Lagerorten umbuchen; Bewegungen werden an beiden Orten protokolliert.
- Mindestbestandswarnungen, Bestandskorrekturen mit Buchungsgrund und Bewegungsverlauf.
- Nextcloud-WebDAV-Verbindung, Dokument-Upload, Metadaten und Abruf aus der Artikeldetailansicht.
- Bestehende SQLite-Datenbanken werden beim Start per Schema-Migration erweitert; vorhandene IDs und Bestände bleiben bestehen.

## 0.1.5
- Integrierten QR-Scanner für iPhone und andere Kamerageräte ergänzt.
- QR-Kennung kann alternativ manuell eingegeben werden.
- Lagerort wird mit Bestand geöffnet; direkte Bestandsbuchung ist möglich.
- Scanner-Bibliothek lokal eingebunden, inklusive Apache-2.0-Lizenzdatei.

## 0.1.4
- Dauerhafte, eindeutige QR-Kennung je Lagerort ergänzt; bestehende Lagerorte werden automatisch migriert.
- QR-Codes als SVG bereitgestellt und Einzel-/Sammeldruck von Etiketten ergänzt.
- Lagerort-Bestandsdetails und WLAN-Zugriff über Home Assistant dokumentiert.

## 0.1.3
- Lagerort-Auswahllisten zeigen den vollständigen hierarchischen Pfad.
- Hersteller können umbenannt und Website/Notizen bearbeitet werden.
- Artikelstammdaten können bearbeitet werden.
- Bestandsbewegungen werden protokolliert und angezeigt.
- Erste iPhone-installierbare Web-App-Metadaten und App-Symbol ergänzt.

## 0.1.1
- Native Home-Assistant-App-Updates über die Supervisor-Versionierung dokumentiert.
- Installations- und Funktionstest-Anleitung ergänzt.

## 0.1.0
- Erste Prototypversion mit SQLite-Grundschema und einfacher Weboberfläche.
