# Assist-Test 0.3.4

Nur lesende Bestandsabfrage. Keine Cloud, keine Portfreigabe, keine Datenbankmigration.
Die produktive Installation bleibt bestehen. Für den ersten Test eine separate lokale App mit eigener Datenbank verwenden.

1. Den Branch experimental/assist als ZIP herunterladen und entpacken. Den Ordner werkstattdb in den lokalen HAOS-Apps-Ordner /addons/werkstattdb_assist_test kopieren (z. B. über Samba).
2. In dessen config.yaml name auf WerkstattDB Assist Test und slug auf werkstattdb_assist_test ändern. Im App-Store nach Updates suchen, lokale App installieren. Nicht die produktive App deinstallieren.
3. In der Test-App assist_enabled auf true setzen und assist_token auf ein zufälliges ASCII-Geheimnis mit mindestens 32 Zeichen. Starten. Im Info-Bereich den internen Hostnamen nachsehen (typischerweise local-werkstattdb-assist-test); keinen Port veröffentlichen.
4. In der Test-App einen Artikel Schrauben M8 anlegen und 12 Stück einbuchen.
5. packages/werkstattdb_assist.yaml nach /config/packages/werkstattdb_assist.yaml kopieren und REPLACE_ADDON_HOST durch den internen Hostnamen ersetzen. custom_sentences/de/werkstattdb.yaml nach /config/custom_sentences/de/werkstattdb.yaml kopieren.
6. In secrets.yaml ergänzen: werkstattdb_assist_authorization: "Bearer DEIN_TOKEN" (denselben Token einsetzen). In configuration.yaml unter dem bestehenden homeassistant:-Abschnitt packages: !include_dir_named packages ergänzen, falls noch nicht eingerichtet. Keine doppelten YAML-Schlüssel erzeugen.
7. Konfiguration prüfen und Home Assistant neu starten. In Assist den lokalen deutschen Assistenten auswählen. Erst als Text, dann gesprochen: Werkstatt Bestand Schrauben M8. Erwartet: Bestand Schrauben M8: 12 Stück.
8. Rückbau: Test-App stoppen und deinstallieren, die beiden neuen YAML-Dateien und den neuen Secret-Eintrag entfernen, Konfiguration prüfen und HA neu starten. Die produktive App und deren Daten nicht löschen.

Die interne HTTP-Verbindung ist nicht TLS-verschlüsselt; das Token ist nur für diese lesende Schnittstelle bestimmt. Keine LAN-Portfreigabe konfigurieren. Die tatsächliche HA-Kompatibilität und der interne Hostname müssen vor Ort geprüft werden. Der Test verwendet bewusst keine produktiven Inventardaten.
