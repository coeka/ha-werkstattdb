# WerkstattDB 1.0.0: Lager, Einkauf, Datensicherung und Statistik

## Lager
- Vorschläge sortieren vorhandene Lagerorte anhand von ähnlichen Artikeln, Kategorien und Varianten. Die Kapazität zählt unterschiedliche direkt eingelagerte Artikelpositionen, nicht Kubikzentimeter; untergeordnete Orte werden separat geführt.
- Varianten lassen sich zu einer Familie zusammenfassen. Reststücke sind eigene Artikel mit Abmessungen; die explizit angegebene Quellmenge wird abgebucht.
- Sammelumbuchungen und Lagerortinventur zeigen Vorher-/Nachher-Bestände; erst die bestätigte Vorschau schreibt. Reservierungen bleiben geschützt. Eine zwischenzeitliche Bestandsänderung macht die Vorschau ungültig.
- QR-Etiketten lassen sich gezielt auswählen und drucken. Orte behalten ihre unveränderten Kennungen bei Hierarchieänderungen.

## Einkauf
1. Lieferanten anlegen, Artikelangebote mit Preis in EUR pro Packung und Packungsgröße in Artikeleinheiten erfassen.
2. Einkaufsbedarf berücksichtigt Mindestbestand, offene Bestellungen und Packungsrundung; die günstigste bekannte passende Packungskombination pro Artikel wird vorgeschlagen. Versandkosten und Rabatte sind nicht enthalten.
3. Bestellung als Entwurf erstellen, Positionen hinzufügen, als bestellt markieren. Erst bestätigter Wareneingang erhöht den Bestand. Teilmengen sind möglich; wiederholte oder veraltete Bestätigungen werden abgelehnt.
4. Lieferscheintext per iPhone-Tastaturdiktat oder Texterkennung eines Bildes erfassen. Zuordnungsvorschläge sind keine automatische Buchung; Mengen und Lagerorte prüfen. PDF-, JPEG- und PNG-Belege sind über Ingress hochladbar (maximal 8 MB).

## Sicherungen
- In den Einstellungen können SQLite-Sicherungen erstellt, heruntergeladen, geprüft und für die Wiederherstellung vorgemerkt werden. Eine tägliche lokale Sicherung wird automatisch versucht. Es bleiben bis zu sieben tägliche, zehn manuelle und fünf Vor-Wiederherstellungs-Sicherungen.
- Eine Sicherung enthält die Datenbank inklusive lokal gespeicherter Zugangsdaten. Sicher verwahren. JSON-Export enthält strukturierte Bestandsdaten, keine App-Zugangsdaten oder Bild-/Belegdateien. Er ist kein vollständiges Wiederherstellungsarchiv.
- Wiederherstellung nur über Home Assistant Ingress und nach Bestätigung. Hochgeladene SQLite-Sicherungen (bis 128 MB) müssen exakt zum aktuellen Schema passen und die Integritätsprüfung bestehen. Beim nächsten Add-on-Neustart wird vor dem Austausch eine Sicherung des aktuellen Bestands angelegt. Bis zum Neustart kann der Wiederherstellungsauftrag abgebrochen werden.
- Fotos, Belege und lokale Modell-Dateien sind außerhalb der SQLite-Datei gespeichert; für eine vollständige Wiederherstellung immer zusätzlich ein Home-Assistant-Backup inklusive Add-on-Daten erstellen. Nextcloud-Dokumente separat sichern.

## Statistik
- Bestandswert: letzte bekannte Einkaufspreise, ersatzweise Angebotspreise; fehlende Preise werden ausgewiesen, nicht geschätzt.
- Ausgaben: gebuchte Wareneingänge zu erfassten Bestellpreisen (keine Buchhaltungsfunktion).
- Entnahmen nach Einheiten, häufige Entnahmen und Ausleihen, länger nicht bewegte Artikel auf Basis der erfassten Historie. Umbuchungen sind keine Verbräuche; alte Bewegungen ohne Zuordnung können fehlen.
- Zeitraum wählbar. Mengen unterschiedlicher Einheiten werden nicht addiert.

## Vor dem Echtbetrieb
Home-Assistant-Backup erstellen. Auf dem Raspberry Pi mit Testdaten Lagerumbuchung, Teilwareneingang, iPhone-Ansicht und Wiederherstellung kontrollieren. GitHub-Tests ersetzen den HAOS-/iPhone-Praxistest nicht. Offlinebuchungen, LED-Steuerung, zusätzliche Assist-Intents, QR/NFC-Automatisierung und die ursprünglich geplanten Versionen 1.1–1.5 werden nicht in dieser Version umgesetzt.
