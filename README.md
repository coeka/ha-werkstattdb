# HA WerkstattDB

Home-Assistant-App zur Verwaltung von Werkzeugen, Materialien, Lagerorten und Werkstattbestand.

> **Entwicklungsstand: früher Prototyp – nicht produktiv einsetzen.** Noch nicht auf einer realen HAOS-Installation validiert.

## Erste Schritte

Die App läuft auf Home Assistant OS und wird über das Home-Assistant-App-Repository installiert:

`https://github.com/coeka/ha-werkstattdb`

Die Installations- und Testanleitung steht in [werkstattdb/DOCS.md](werkstattdb/DOCS.md).

## Geplante Funktionen

- Werkzeuge, Verbrauchsmaterialien, Hersteller und Lieferanten verwalten
- Hierarchische Lagerorte und Bestände je Lagerort
- Bestandsbewegungen, Ausleihe und Wartung
- QR-Codes, druckbare Lagerort-Etiketten und integrierter QR-Scanner (ab 0.1.5)
- Dokumente über Nextcloud/WebDAV verwalten
- Lokale SQLite-Datenbank mit geprüften Backups
- Home Assistant Assist-Anbindung

## Native Updatefunktion

Updates werden über den Home-Assistant-Supervisor bereitgestellt. Bei jeder Veröffentlichung wird die Versionsnummer in `werkstattdb/config.yaml` erhöht. Home Assistant zeigt anschließend ein verfügbares App-Update an. Details: [Dokumentation](werkstattdb/DOCS.md#native-home-assistant-updates).

## Zielplattform

Home Assistant OS. Einzelbenutzerbetrieb, Online-Weboberfläche/PWA. Bild-/KI-Erkennung ist zunächst nicht Bestandteil.

## Sicherheit und Status

Die aktuelle Prototypversion benötigt vor produktivem Einsatz unter anderem eine Prüfung von Ingress/Zugriffsschutz, HAOS-Build, Datenbankmigrationen sowie Backup und Wiederherstellung. Für erste Tests nur Testdaten verwenden.
