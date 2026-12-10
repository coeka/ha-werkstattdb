# Änderungsprotokoll

## 0.1.5
- Integrierten QR-Scanner für iPhone und andere Kamerageräte ergänzt.
- QR-Kennung kann alternativ manuell eingegeben werden.
- QR-Kennungen werden serverseitig einem Lagerort zugeordnet; der vollständige Lagerpfad und der dort gebuchte Bestand werden geöffnet.
- Direkter Wechsel von der Lagerortansicht zur Bestandsbuchung mit vorausgewähltem Lagerort.
- QR-Scanner-Bibliothek lokal eingebunden, inklusive Apache-2.0-Lizenzdatei.


## 0.1.4
- Dauerhafte, eindeutige QR-Kennung je Lagerort ergänzt; bestehende Lagerorte werden automatisch migriert.
- QR-Codes als SVG bereitgestellt und Einzel-/Sammeldruck von Etiketten ergänzt.
- Lagerort-Bestandsdetails in der Oberfläche ergänzt.
- WLAN-Zugriff über Home Assistant und die RFID/NFC-Roadmap dokumentiert.
- QR-Code-Bibliothek in das App-Image aufgenommen.


## 0.1.3
- Lagerort-Auswahllisten zeigen den vollständigen hierarchischen Pfad.
- Hersteller können umbenannt und Website/Notizen bearbeitet werden.
- Artikelstammdaten können bearbeitet werden.
- Bestandsbewegungen werden protokolliert und angezeigt.
- Erste iPhone-installierbare Web-App-Metadaten und App-Symbol ergänzt.

## 0.1.1
- Native Home-Assistant-App-Updates über die Supervisor-Versionierung dokumentiert.
- Installations- und Funktionstest-Anleitung ergänzt.
- Keine automatische Datenbankmigration oder produktive Freigabe in dieser Version.

## 0.1.0
- Erste Prototypversion mit SQLite-Grundschema und einfacher Weboberfläche.
