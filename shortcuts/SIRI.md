# Siri – WerkstattDB 0.4.0
Voraussetzungen: iPhone mit Apple Intelligence, aktuelle Home Assistant Companion App mit der Aktion „Perform action“ (Aktion ausführen), bestehender authentifizierter HA-Zugang. Keine neuen Netzwerkports, kein neuer Token auf dem iPhone. Bestehende HTTP-Verbindungen sind nicht verschlüsselt; nur im vertrauenswürdigen Heimnetz verwenden, für untrusted Netze TLS oder geschützten Tunnel verwenden.

1. In WerkstattDB-Konfiguration assist_enabled und apple_preview_enabled aktivieren; bisherigen assist_token behalten; App neu starten.
2. Die Einträge aus ha-rest-commands.yaml unter dem bestehenden rest_command: in configuration.yaml ergänzen, nicht einen zweiten rest_command:-Block erstellen. Bestehendes Secret behalten. HA-Konfiguration prüfen und REST-Befehle neu laden (alternativ Core neu starten).
3. Entwicklerwerkzeuge > Aktionen: rest_command.werkstattdb_ki_anweisung ausführen. Erwartet: status 200, content mit prompt und fields.
4. Kurzbefehl „Werkstatt“ erstellen:
   - Home Assistant: Aktion ausführen, Server auswählen, rest_command.werkstattdb_ki_anweisung, keine Aktionsdaten.
   - Wörterbuch aus Ergebnis abrufen; Wert content, daraus prompt. Bei Bedarf JSON-Text als Wörterbuch konvertieren. Status 200 prüfen.
   - Text sprechen: Was möchtest du erfassen?
   - Text diktieren (Deutsch); Ergebnis als Variable Original speichern.
   - Text: dynamischer prompt + Zeilenumbruch + Eingabe: + Original (Variablen einsetzen).
   - Modell verwenden: Auf dem Gerät; Eingabe aus vorheriger Textaktion.
   - Wörterbuch aus Modellantwort abrufen. Bei Fehler abbrechen, nichts speichern.
   - Wörterbuch mit original (Original als Text) und output (Modellantwort als Wörterbuch oder JSON-Text).
   - Home Assistant: Aktion ausführen, rest_command.werkstattdb_ki_vorschau, Aktionsdaten aus dem Wörterbuch (als JSON).
   - Wörterbuch aus Ergebnis, content, darin speech abrufen; Text sprechen. HTTP-Status prüfen; bei Fehler keine Erfolgsmeldung.
   - Optional session aus content für Korrekturen übernehmen. Korrektur neu diktieren, zusammen mit ursprünglicher Eingabe und bisheriger Vorschau ans Modell geben; vollständige korrigierte Artikelliste erzeugen. rest_command.werkstattdb_ki_korrektur mit session, original (gesamter korrigierter Eingabetext) und output (Wörterbuch) aufrufen, speech vorlesen. rest_command.werkstattdb_ki_abbruch mit session beendet die Sitzung.
5. „Siri, Werkstatt“ sagen. Beim ersten Start können Berechtigungsdialoge erscheinen.

Buchungen sind standardmäßig deaktiviert. Die folgende Erweiterung wird einmalig auf dem iPhone eingerichtet; kein fertiger importierbarer Shortcut wird ausgeliefert. Companion-Aktionsdaten und Antwortform auf dem Zielgerät prüfen. Die App speichert keine Dialoge auf Datenträger, HA-eigene Protokolle/Diagnose sind davon unabhängig. 
Referenz: https://companion.home-assistant.io/docs/integrations/siri-shortcuts/

## Dialog und Buchung ab 0.4.0

- Bestehenden Kurzbefehl behalten. Nur die beiden neuen REST-Befehle werkstattdb_ki_freigabe und werkstattdb_ki_buchen aus ha-rest-commands.yaml unter rest_command ergänzen. HA-Konfiguration prüfen und neu laden. In der Add-on-Konfiguration apple_booking_enabled bewusst aktivieren und Add-on neu starten.
- Nach Vorschau: HTTP-Status 200 prüfen. Aus content die Variablen session, correction_context und speech speichern. Speech vorlesen. 
- Maximal fünf Dialogrunden (Wiederholen 5-mal). „Text diktieren“ als Antwort. Bei „Abbrechen“ rest_command.werkstattdb_ki_abbruch mit session aufrufen und Kurzbefehl stoppen.
- Bei „Weiter“ rest_command.werkstattdb_ki_freigabe mit session aufrufen. Bei status needs_correction die Rückfragen vorlesen und nächste Runde. Bei awaiting_confirmation die vollständige speech vorlesen (einschließlich Neuanlagen), approval als Variable speichern. Erst dann separat Text diktieren. Nur wenn die gesprochene Antwort exakt Ja buchen (optionale Satzzeichen) lautet, rest_command.werkstattdb_ki_buchen mit session, approval und der unveränderten diktierten confirmation aufrufen. HTTP 200 und content.status booked prüfen; speech vorlesen und stoppen. Bei jeder anderen Antwort keine Buchung; abbrechen oder zur Korrektur zurückkehren. Bei Netzwerkfehler keinen neuen Buchungsvorgang automatisch starten, Bestand prüfen.
- Bei Korrektur: an Original den neuen diktierten Korrekturtext anhängen. Text für lokales Modell erstellen aus KIAnweisung, bisherigem correction_context als JSON, gesamtem Original und Korrekturauftrag: „Gib die vollständige korrigierte Artikelliste zurück; ändere nur ausdrücklich korrigierte Angaben.“ Modellantwort als JSON-Text oder Wörterbuch, rest_command.werkstattdb_ki_korrektur mit session, original und output ausführen. Status prüfen, correction_context und speech ersetzen, neue Vorschau vorlesen. Jede Korrektur entwertet eine frühere Freigabe.
- Nach fünf Runden ohne Buchung abbrechen und Sitzung löschen.
- Neue Artikel nutzen derzeit den bestehenden Standardtyp Werkzeug; Beschreibung und Modell werden bei Neuanlage übernommen. Keine automatische Änderung vorhandener Stammdaten. Neue Lagerorte müssen mit eindeutigem vollständigem Pfad angegeben werden; bei Mehrdeutigkeit korrigieren.
- Schutz gilt für Wiederholung desselben Freigabevorgangs, nicht für zwei unabhängig gestartete Sprachvorgänge. Sitzungen verfallen nach zehn Minuten oder Neustart. Keine Gesprächsprotokolle auf der Add-on-Disk.
