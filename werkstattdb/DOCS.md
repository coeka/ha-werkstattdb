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
