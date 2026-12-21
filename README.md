# HA WerkstattDB

Home-Assistant-App zur Verwaltung von Werkzeugen, Materialien, Lagerorten und Werkstattbestand.

> **Entwicklungsstand: Version 1.2.4.** Noch nicht auf einer realen HAOS-Installation und auf allen Zielarchitekturen validiert. Vor dem produktiven Einsatz unbedingt mit Testdaten prüfen.

## Funktionen

- Artikelverwaltung mit Hersteller, Lieferant, Kategorie, Modell, Seriennummer, Zustand, Mindestbestand und Fotos
- Hierarchische Lagerorte mit Fotos, QR-Codes und gespeicherten NFC-Kennungen
- Bestände pro Lagerort, Zugang/Entnahme, Inventurkorrektur, Umbuchung und Bewegungsverlauf
- Integrierter iPhone-QR-Scanner
- Lokale Spracheingabe für bis zu fünf Artikel pro Aufnahme, neue Hersteller und hierarchische Lagerorte; Whisper.cpp lokal auf dem Raspberry Pi, ohne Cloud-Abo
- Dokumente je Artikel über Nextcloud/WebDAV hochladen und abrufen
- SQLite-Datenbank lokal auf Home Assistant; kein SQLite-Sync über Nextcloud
- Installierbare iPhone-PWA; Online-Verbindung zu Home Assistant erforderlich

## Installation

Repository in Home Assistant unter **Einstellungen → Apps → Repositories** hinzufügen:

https://github.com/coeka/ha-werkstattdb

Installations-, Funktions- und Updateanleitung: [werkstattdb/DOCS.md](werkstattdb/DOCS.md).

## Version

Aktuelle App-Version: **1.2.4**. Updates erfolgen über den Home-Assistant-Supervisor.

## Noch nicht enthalten

- CSV-/Excel-Export (vollständiger strukturierter JSON-Export vorhanden)
- Native iOS-App und direktes Web-NFC-Schreiben/Lesen in Safari
- UHF-RFID-Hardwareintegration
- Home Assistant Assist-Intent-Integration

## Datenhaltung und Sicherheit

Die SQLite-Datenbank und Fotos liegen im persistenten App-Konfigurationsordner. Dokumente werden optional zu Nextcloud übertragen. Das Nextcloud-App-Passwort wird lokal in der Datenbank gespeichert. Keine echten Bestandsdaten verwenden, bevor HAOS-Installation, Datenbankmigration, Ingress und Nextcloud-Verbindung praktisch getestet wurden. Vor Updates ein Home-Assistant-Backup erstellen.

## Weitere Funktionen bis 1.2.4

[Artikelsuche, Bestandsmanagement und Dubletten](docs/SEARCH-STOCK.md) · [Batch-Erstinventur](docs/BATCH-IMPORT.md)

[Werkzeuge, HA-Sensoren, Fotoanalyse und Projekte](docs/WORKSHOP-PROJECTS.md)

[Lagerplanung, Einkauf, Sicherungen und Werkstattstatistik](docs/WAREHOUSE-PURCHASE.md)

[Werkstattassistent und Artikelanreicherung](docs/SMART-ENRICHMENT.md)

[Inkrementeller Datenaustausch mit ChatGPT](docs/SYNC-EXCHANGE.md)

[Preis-Massenimport und Bestandsbewertung](docs/PRICE-IMPORT.md)

QR-Etiketten: DIN A4, 30 (5 × 6) oder 24 (4 × 6) Etiketten je Seite. Bestehende Lagerortkennungen bleiben unverändert.
