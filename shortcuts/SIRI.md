# Siri – WerkstattDB 0.3.7 (Vorschau)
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
   - Wörterbuch mit original (Original als Text) und output (Modellantwort als Wörterbuch, nicht als JSON-String).
   - Home Assistant: Aktion ausführen, rest_command.werkstattdb_ki_vorschau, Aktionsdaten aus dem Wörterbuch (als JSON).
   - Wörterbuch aus Ergebnis, content, darin speech abrufen; Text sprechen. HTTP-Status prüfen; bei Fehler keine Erfolgsmeldung.
   - Optional session aus content für Korrekturen übernehmen. Korrektur neu diktieren, zusammen mit ursprünglicher Eingabe und bisheriger Vorschau ans Modell geben; vollständige korrigierte Artikelliste erzeugen. rest_command.werkstattdb_ki_korrektur mit session, original (gesamter korrigierter Eingabetext) und output (Wörterbuch) aufrufen, speech vorlesen. rest_command.werkstattdb_ki_abbruch mit session beendet die Sitzung.
5. „Siri, Werkstatt“ sagen. Beim ersten Start können Berechtigungsdialoge erscheinen.

Keine Buchung möglich. Keine automatische Rückfrage-Schleife als installierter Shortcut ausgeliefert; Aufbau erfolgt einmalig auf dem iPhone. Companion-Aktionsdaten und Antwortform auf dem Zielgerät prüfen. Die App speichert keine Dialoge auf Datenträger, HA-eigene Protokolle/Diagnose sind davon unabhängig. 
Referenz: https://companion.home-assistant.io/docs/integrations/siri-shortcuts/
