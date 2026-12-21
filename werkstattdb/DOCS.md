# WerkstattDB – Dokumentation

## Installation und erster Test

1. In Home Assistant **Einstellungen → Apps** öffnen.
2. **App installieren** und oben rechts **Repositories** wählen.
3. Repository-URL hinzufügen: https://github.com/coeka/ha-werkstattdb
4. Repository neu laden, nach **WerkstattDB** suchen und installieren.
5. App starten und über **Öffnen** die Weboberfläche aufrufen.

## Funktionstest

- Einen Hersteller anlegen.
- Einen Lagerort anlegen (z. B. Werkstatt → Regal 1).
- Einen Artikel anlegen.
- Unter „Bestand buchen“ einen Zugang buchen.
- Inventarliste aktualisieren und Bestand prüfen.
- Eine Entnahme buchen und prüfen, dass der Bestand sinkt.
- Testweise eine Entnahme buchen, die den Bestand unterschreiten würde: sie muss abgelehnt werden.

## Native Home-Assistant-Updates

WerkstattDB verwendet den eingebauten App-/Add-on-Updater des Home Assistant Supervisors. Es gibt keinen separaten Updater im Webinterface.

- Die verfügbare Version steht in `werkstattdb/config.yaml` unter `version`.
- Jede veröffentlichte Änderung mit neuer Version wird nach **Einstellungen → Apps → WerkstattDB** bzw. im Update-Bereich als Update angeboten.
- Im App-Store das Repository neu laden bzw. nach Updates suchen.
- Das Update über Home Assistant installieren. Vorher ein Home-Assistant-Backup erstellen.
- Die Datenbank liegt im persistenten App-Konfigurationsordner unter `/config/werkstattdb.db`; dieser Ordner bleibt bei normalen App-Updates erhalten.

Für Entwickler: Bei jeder Veröffentlichung die Versionsnummer in `werkstattdb/config.yaml` erhöhen und die Änderungen in `werkstattdb/CHANGELOG.md` dokumentieren. Danach das Repository in Home Assistant neu laden.

## Fehlerdiagnose

- App-Start und Laufzeitfehler: **Einstellungen → Apps → WerkstattDB → Protokoll**.
- Wenn das Repository nicht erscheint: Repository-URL prüfen und den App-Store neu laden.
- Wenn ein Update nicht erscheint: prüfen, ob die Versionsnummer in `config.yaml` höher als die installierte Version ist; anschließend Repository neu laden.

## Entwicklungsstatus und Sicherheit

Dies ist ein früher Prototyp. Noch nicht produktiv einsetzen. Vor einem realen Einsatz müssen insbesondere HAOS-Build und Ingress, Authentifizierung, Datenbankmigrationen, Backup/Wiederherstellung und Nextcloud-Anbindung getestet werden. Keine echten Bestands- oder Kundendaten für erste Tests verwenden.

## Lagerorte, Bestände und Stammdaten (Version 0.1.3)

- Lagerorte werden in Auswahlfeldern mit vollständigem Pfad dargestellt, z. B. `Werkstatt › Schrank A › Schublade 2`.
- Hersteller können umbenannt werden; Website und Notizen lassen sich bearbeiten.
- Artikelstammdaten können bearbeitet werden.
- Bestände werden je Artikel und Lagerort über positive oder negative Bewegungen geändert. Eine Entnahme, die einen negativen Bestand erzeugen würde, wird verhindert.
- Die letzten Bestandsbewegungen sind in der Oberfläche einsehbar.

## iPhone / iOS

WerkstattDB wird zunächst als installierbare Web-App (PWA) bereitgestellt, nicht als native App aus dem App Store. Auf dem iPhone:

1. WerkstattDB in **Safari** über die Home-Assistant-Seitenleiste öffnen.
2. **Teilen** antippen.
3. **Zum Home-Bildschirm** wählen und hinzufügen.
4. Das neue WerkstattDB-Symbol vom Home-Bildschirm starten.

Die App benötigt eine Netzwerkverbindung zu Home Assistant; Offlinebetrieb ist nicht vorgesehen. QR-Scan, Artikel-/Lagerortfotos und lokale Spracheingabe sind enthalten. Native iOS-Push-Mitteilungen sind nicht enthalten.


## Version 0.1.4 – Lagerort-QR-Codes und WLAN

- Jeder Lagerort bekommt beim Anlegen eine dauerhafte Kennung im Format `WDB-LOC-…`.
- Bestehende Lagerorte erhalten beim ersten Start nach dem Update automatisch eine Kennung. Vorhandene Bestände und Lagerorte bleiben erhalten.
- Unter **Lagerorte → QR-Etiketten** können QR-Codes einzeln oder gesammelt gedruckt werden.
- Die Lagerortansicht kann den aktuell an diesem Ort gebuchten Bestand anzeigen.
- Der QR-Code enthält absichtlich eine stabile interne Kennung und keine wechselnde Home-Assistant-Ingress-Adresse. Damit bleibt das Etikett auch nach Updates gültig.
- In Version 0.1.4 ist die QR-Erzeugung und der Etikettendruck enthalten. Das direkte Öffnen des Lagerorts nach einem Scan mit der iPhone-Kamera bzw. ein integrierter Scanner ist noch der nächste Entwicklungsschritt.

### Zugriff von mehreren Geräten im WLAN

WerkstattDB läuft als App innerhalb von Home Assistant. Jedes Gerät im Heimnetz kann sie verwenden, wenn es Home Assistant über die lokale Netzwerkadresse erreicht und sich dort anmelden darf.

1. Auf iPhone, iPad oder PC dieselbe Home-Assistant-Adresse im WLAN öffnen, z. B. die lokal eingerichtete HA-Adresse mit Port 8123.
2. Mit einem Home-Assistant-Benutzer anmelden.
3. WerkstattDB über die Home-Assistant-Seitenleiste öffnen.
4. Auf dem iPhone kann die Seite aus Safari zum Home-Bildschirm hinzugefügt werden.

Es wird bewusst kein ungeschützter zusätzlicher WerkstattDB-Port im WLAN freigegeben. Der Zugriff läuft über Home Assistant und dessen Anmeldung/Berechtigungen. Von außerhalb des Heimnetzes ist ein entsprechend sicher eingerichteter Fernzugriff auf Home Assistant erforderlich.

### NFC und RFID

Die Kennung eines Lagerorts ist so aufgebaut, dass dieselbe Kennung später auch auf einem NFC-Tag gespeichert werden kann. Ein NFC-Tag kann diese Kennung als NDEF-Text enthalten. Das Schreiben/Lesen solcher Tags direkt in der iPhone-Web-App ist in dieser Version noch nicht umgesetzt.

- **NFC:** kurze Reichweite; iPhones können geeignete NFC-Tags lesen, die Nutzung durch eine Web-App ist auf iOS jedoch eingeschränkt. Für eine komfortable Integration ist später die Home-Assistant-App bzw. eine native iOS-Komponente zu prüfen.
- **UHF-RFID:** benötigt üblicherweise ein separates Lesegerät. Ein solches Lesegerät kann später über WLAN oder eine Schnittstelle an Home Assistant angebunden werden.
- QR, NFC und UHF-RFID sollen dieselbe dauerhafte Lagerortkennung verwenden, damit keine getrennten Lagerortdatensätze entstehen.


## Version 0.1.5 – QR-Scanner

- Über **Scannen** in der Kopfzeile wird der QR-Scanner geöffnet.
- Nach dem Erkennen einer Lagerortkennung wird der Lagerort automatisch aufgelöst und in der Lagerortansicht geöffnet.
- Angezeigt werden der vollständige hierarchische Lagerpfad sowie die am Ort gebuchten Artikel und Mengen.
- Über **Bestand buchen** wird der Lagerort in der Buchungsmaske vorausgewählt. Artikel und Menge können dort gewählt und die Buchung wie gewohnt bestätigt werden.
- Falls die Kamera nicht verfügbar ist, kann die Kennung (z. B. `WDB-LOC-…`) manuell eingegeben werden.
- Die Scanner-Bibliothek ist lokal im App-Paket enthalten; für das Scannen muss keine externe QR-Scanner-Seite geöffnet werden.

### Kamera-Berechtigung auf dem iPhone

Der Browser erlaubt Kamerazugriff nur in einem sicheren Kontext. Für zuverlässiges Scannen muss Home Assistant daher über HTTPS geöffnet werden. Bei einer reinen lokalen HTTP-Adresse kann iOS die Kamera blockieren. In diesem Fall Home Assistant über eine eingerichtete HTTPS-Adresse öffnen oder die QR-Kennung manuell eingeben. Beim ersten Start muss Safari den Kamerazugriff erlauben.


## Version 0.3.2 – Offline-Sprachaufnahme und Sammelbuchung

- Die iPhone-Web-App kann bis zu fünf Artikel in einer Aufnahme erfassen.
- Die Audioaufnahme wird im Browser in ein einheitliches Audioformat umgewandelt und nur zur lokalen Verarbeitung an das Add-on übertragen.
- Die Spracherkennung läuft lokal mit Whisper.cpp auf dem Raspberry Pi. Es wird kein OpenAI-Konto, API-Schlüssel oder KI-Abo benötigt.
- Beim ersten Aufruf lädt WerkstattDB einmalig das deutsche Mehrsprachenmodell (ca. 75 MB) in den persistenten Add-on-Konfigurationsordner. Dafür ist beim ersten Start eine Internetverbindung erforderlich. Danach erfolgt die Transkription offline.
- Die temporäre Audiodatei wird im Arbeitsspeicher verarbeitet und anschließend gelöscht. Es werden keine Sprachaufnahmen archiviert.
- Die erkannte Liste wird gegen Artikel und Lagerorte abgeglichen. Vorhandene Artikel können ausgewählt werden; unbekannte Artikel sind ausdrücklich als mögliche Neuanlage markiert.
- Für jeden Eintrag müssen Artikel bzw. Neuanlage, Menge, Zugang/Entnahme und Lagerort geprüft werden. Erst nach der Sammelbestätigung werden die Buchungen gespeichert.
- Die Engine wird beim Add-on-Build aus Whisper.cpp kompiliert. Der erste Build kann daher deutlich länger dauern als ein normales Update.
- Für Mikrofonzugriff muss Home Assistant im iPhone-Browser über HTTPS geöffnet werden. Bei fehlendem Mikrofonzugriff kann der erkannte Text auch manuell in das Textfeld eingegeben werden.

**Hinweis:** Die Spracherkennung ist lokal, die regelbasierte Zuordnung ist bewusst vorsichtig. Fachbegriffe, Artikelbezeichnungen und gesprochene Lagerorte sollten zunächst mit Testbuchungen geprüft werden. Bei unklaren Angaben darf nicht gebucht werden.


## Version 0.3.0 – Inventar, Lagerorte, Bestände und Nextcloud

### Artikelverwaltung
- Artikel über **＋ Artikel** anlegen und aus der Detailansicht bearbeiten.
- Stammdaten: Typ, Hersteller, Lieferant, Kategorie, Modell, Seriennummer, Hersteller-/Artikelnummer, Einheit, Zustand, Beschreibung und Mindestbestand.
- Fotos direkt mit der iPhone-Kamera aufnehmen oder aus der Mediathek wählen.
- Artikel lassen sich nur löschen, wenn kein Bestand mehr vorhanden ist. Dadurch wird versehentliches Löschen von Inventar mit Bestand verhindert.
- Unterschreitet der Gesamtbestand den Mindestbestand, erscheint eine Warnung in der Artikelliste.
- Bestände werden je Lagerort angezeigt; die Artikeldetailansicht zeigt die Verteilung und die letzten Bewegungen.

### Lagerorte
- Lagerorte können angelegt, umbenannt, verschoben und mit einem Foto versehen werden.
- Die Hierarchie kann beliebig tief sein. Eine Verschiebung, die eine Schleife erzeugen würde, wird abgelehnt.
- Löschen ist nur für leere Lagerorte ohne Unterlagerorte möglich.
- QR-Kennungen bleiben stabil. Ein optionaler NFC-Wert (UID oder gespeicherter NDEF-Text) wird am gleichen Lagerortdatensatz hinterlegt.
- Der Scanner kann eine bekannte QR-Kennung oder NFC-Kennung manuell auflösen.

### Bestand und Inventur
- Zugang und Entnahme lassen sich mit einem Grund buchen.
- **Zwischen Lagerorten** verschiebt Bestand in einer Buchung. Die Bewegung wird am Ausgangs- und Zielort protokolliert.
- Eine Entnahme über den tatsächlich am Lagerort verfügbaren Bestand hinaus wird abgelehnt.
- Eine Inventurkorrektur kann als Zugang oder Entnahme mit dem Grund „Inventur“ gebucht werden.
- Die letzten 200 Bewegungen werden angezeigt.

### Nextcloud / WebDAV
1. In **Einstellungen → Nextcloud** die Nextcloud-Basisadresse (ohne /remote.php/dav), den Benutzernamen und ein Nextcloud-App-Passwort eintragen.
2. Als Zielordner standardmäßig **WerkstattDB** verwenden.
3. **Verbindung testen** ausführen und anschließend **Speichern**.
4. In der Artikeldetailansicht eine Datei auswählen und den Dokumenttyp festlegen.
5. Die Datei wird in Nextcloud unter **WerkstattDB/Hersteller/<Hersteller>/<Artikel>/** abgelegt. Ohne Hersteller wird der Ordner **Ohne Hersteller** verwendet.
6. Dokumente erscheinen anschließend in der Artikeldetailansicht und können über **Öffnen** abgerufen werden.

Unterstützte Dokumenttypen sind Bedienungsanleitungen, Datenblätter, technische Zeichnungen, Sicherheitsdatenblätter, Rechnungen, Garantie- und Reparaturunterlagen. Uploads sind derzeit auf 12 MB pro Datei begrenzt. Bilddateien für Artikel und Lagerorte werden lokal unter /config/uploads gespeichert und nicht automatisch nach Nextcloud synchronisiert.

Die aktive SQLite-Datenbank bleibt lokal auf Home Assistant. Sie wird ausdrücklich nicht über WebDAV synchronisiert, weil gleichzeitige Datei-Synchronisierung die Datenbank beschädigen könnte. Die Nextcloud-Anbindung überträgt nur Dokumente.

**Zugangsdaten:** Das Nextcloud-App-Passwort wird lokal in der WerkstattDB-Datenbank gespeichert und nicht an den Browser zurückgegeben. Die Datenbank liegt im persistenten App-Konfigurationsordner; dieser Ordner sollte nur über Home Assistant zugänglich sein.

## Version 0.3.1 – lokale Spracheingabe ohne Abo

- Das Mikrofon-Symbol neben der Suche öffnet die Spracheingabe für mehrere Artikel.
- Bis zu fünf Artikel können in einer Aufnahme genannt werden. Sinnvoll ist eine Formulierung wie: „Drei Packungen Holzschrauben Zugang im Regal A; zwei Bohrer Entnahme aus Schrank B.“
- Die Aufnahme wird als WAV an das lokale Home-Assistant-Add-on gesendet. Die Erkennung erfolgt mit whisper.cpp auf dem Home-Assistant-Gerät; es wird kein Cloud-KI-Abo verwendet.
- Beim ersten Gebrauch lädt WerkstattDB das Whisper-Tiny-Modell (ca. 75 MB) einmalig herunter. Dafür ist Internetzugriff erforderlich; danach läuft die Erkennung lokal.
- Vor jeder Änderung erscheint eine Prüfübersicht. Artikel, Menge, Einheit, Zugang/Entnahme und Lagerort können korrigiert werden.
- Unklare oder fehlende Angaben müssen ergänzt werden. Erst **Alle Einträge bestätigen und buchen** legt neue Artikel an und verändert Bestände.
- Für Mikrofonzugriff ist HTTPS und die Freigabe durch Safari erforderlich. Auf Raspberry Pi kann die erste Modellinitialisierung je nach Gerät einige Minuten dauern.

### NFC und RFID – aktueller Umfang
Die Datenbank kann NFC-Kennungen speichern und beim Auflösen wie QR-Kennungen behandeln. Das direkte Lesen/Schreiben von NFC-Tags in Safari auf iOS ist weiterhin nicht allgemein unterstützt; die NFC-Kennung muss daher derzeit manuell eingetragen oder über eine kompatible Home-Assistant-/Lesegerät-Integration übergeben werden. Ein UHF-RFID-Lesegerät ist nicht Bestandteil dieser Version.

## Nicht Bestandteil dieser Veröffentlichung
Automatisierte Datenbank-Backups, Wiederherstellung und CSV-/Excel-Export sind bewusst nicht enthalten. Die aktive Datenbank liegt ausschließlich lokal auf Home Assistant. Vor dem Update sollte daher ein Home-Assistant-Backup erstellt werden.


## Version 0.3.3 – Hersteller und hierarchische Lagerorte per Sprache

Die Sprachaufnahme kann jetzt neben Artikelbuchungen auch neue Stammdaten erfassen. Du kannst mehrere Anweisungen in einer Aufnahme kombinieren. Die App verändert noch nichts, bevor du die Vorschau geprüft und **Alle Einträge bestätigen und buchen** gedrückt hast.

### Beispiele für gesprochene Befehle

- „Lege den Hersteller Bosch an.“
- „Erstelle Hersteller Makita.“
- „Lege Lagerort Werkstatt, Schrank 2, Fach 4 an.“
- „Erstelle den Lagerort Fach 4 unter Schrank 2 unter Werkstatt.“
- „Lege Hersteller Bosch an und erstelle Lagerort Werkstatt, Regal 1, Schublade 3.“

### So wird die Lagerort-Hierarchie interpretiert

Bei einer durch Kommas oder „dann“ getrennten Folge gilt die Reihenfolge **von oben nach unten**:

\`Werkstatt, Schrank 2, Fach 4\`

ergibt:

- Werkstatt (oberste Ebene)
  - Schrank 2 (liegt in Werkstatt)
    - Fach 4 (liegt in Schrank 2)

Mit dem Wort **„unter“** kannst du auch von innen nach außen sprechen:

\`Fach 4 unter Schrank 2 unter Werkstatt\`

Die App dreht diese Reihenfolge automatisch um und erstellt denselben Pfad. Du kannst in der Vorschau für jeden neuen Lagerort den übergeordneten Lagerort ändern oder einen bereits bestehenden Lagerort auswählen.

### Prüfung und Sicherheit

- Vorhandene Hersteller werden erkannt und nicht nochmals angelegt.
- Vorhandene Lagerorte im passenden Hierarchiepfad werden wiederverwendet.
- Neue Lagerorte erhalten automatisch eine QR-Kennung. Bereits vorhandene QR-Kennungen werden nicht verändert.
- Die Vorschau zeigt alle neuen Hersteller und Lagerorte einzeln. Namen und Elternzuordnung lassen sich korrigieren.
- Artikel, Hersteller, Lagerorte und Bestandsbuchungen können gemeinsam in einer Aufnahme vorbereitet werden.
- Erst nach der ausdrücklichen Bestätigung werden neue Datensätze und Bestandsänderungen gespeichert.
- Wenn ein Name oder die Zuordnung unklar erkannt wurde, bitte vor der Bestätigung korrigieren. Bei einer Bestandsentnahme wird weiterhin geprüft, ob am ausgewählten Lagerort genug Bestand vorhanden ist.

Die Spracherkennung läuft weiterhin lokal über whisper.cpp auf Home Assistant. Für die Mikrofonaufnahme im iPhone-Browser ist HTTPS und eine Mikrofonfreigabe erforderlich.

## Lagerplanung, Einkauf und Datensicherung (1.0.0)

Siehe [Anleitung zu Lager, Einkauf, Sicherungen und Statistik](../docs/WAREHOUSE-PURCHASE.md).

## Werkstattassistent & Artikelpflege (1.2.0)

[Anleitung](../docs/SMART-ENRICHMENT.md)

## Inkrementeller ChatGPT-Datenaustausch (1.2.1)

[Anleitung](../docs/SYNC-EXCHANGE.md)

## Preis-Massenimport (1.2.2)

[Anleitung](../docs/PRICE-IMPORT.md)

## QR-Etikettendruck (1.2.3)

Unter **Lagerorte → QR-Etiketten** oder **Lagerplanung → Belegung & Etiketten** stehen 30 Etiketten pro DIN-A4-Seite (5 × 6, Standard) oder 24 (4 × 6, mehr Platz für lange Namen) zur Auswahl. Die Auswahl gilt auch für einzelne Etiketten. Im Druckdialog DIN A4, Hochformat, 100 % Skalierung und keine Kopf-/Fußzeilen einstellen. Die QR-Codes sind ca. 25 mm breit inklusive Ruhezone; bei sehr langen Lagerortpfaden kann die Beschriftung gekürzt sein, die QR-Kennung bleibt unverändert. Vor einem größeren Druckauftrag ein Testblatt drucken und scannen.
