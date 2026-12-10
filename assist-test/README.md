# Assist 0.3.4 – experimentell

1. WerkstattDB über den normalen HA-App-Store aktualisieren. Nicht deinstallieren. Vorher optional eine HA-Sicherung der App erstellen.
2. In der App-Konfiguration assist_enabled aktivieren und assist_token auf ein zufälliges ASCII-Geheimnis mit mindestens 32 Zeichen setzen. App neu starten. Internen Hostnamen in der App-Info nachsehen. Keine Ports veröffentlichen.
3. packages/werkstattdb_assist.yaml nach /config/packages/werkstattdb_assist.yaml kopieren und REPLACE_ADDON_HOST durch den internen Hostnamen ersetzen. custom_sentences/de/werkstattdb.yaml nach /config/custom_sentences/de/werkstattdb.yaml kopieren.
4. In secrets.yaml ergänzen: werkstattdb_assist_authorization: "Bearer DEIN_TOKEN" (denselben Token einsetzen). In configuration.yaml unter dem bestehenden homeassistant:-Abschnitt packages: !include_dir_named packages ergänzen, falls noch nicht eingerichtet. Keine doppelten YAML-Schlüssel erzeugen.
5. Konfiguration prüfen und HA neu starten. In Assist den lokalen deutschen Assistenten auswählen. Erst als Text, dann gesprochen: Werkstatt Bestand Hammer (oder einen tatsächlich vorhandenen Artikelnamen).
6. Rückbau: assist_enabled deaktivieren, App neu starten, die beiden neuen YAML-Dateien und den neuen Secret-Eintrag entfernen, Konfiguration prüfen und HA neu starten. Bei Bedarf kann der alte Programmstand als höher nummeriertes Update veröffentlicht werden.

Nur lesender Zugriff auf bestehende Inventardaten. Keine zusätzliche Datenbankmigration. Die interne HTTP-Verbindung ist nicht TLS-verschlüsselt; keine LAN-Portfreigabe. Die tatsächliche HA-Kompatibilität muss vor Ort geprüft werden.
