# WerkstattDB 0.4.7 / 0.4.8

## Suche
Im Artikeltab Suchbegriffe, Artikelnummern, Modelle, vollständige Lagerorte oder einfache natürliche Fragen eingeben. Beispiel: „Wo sind meine verzinkten M8-Schrauben, die mindestens 30 Millimeter lang sind?“ Alternative Namen lassen sich in der Artikelbearbeitung hinterlegen (Semikolon-Trennung). Technische Eigenschaften je Zeile als Name: Wert, z. B. Länge: 30 mm oder Oberfläche: verzinkt. Längenfilter mindestens/höchstens/maximal/genau verwenden bekannte Länge in mm/cm oder Maße in M8 x 30; unbekannte Längen werden nicht geschätzt. Die lokale regelbasierte Suche ist keine allgemeine KI und Treffer sind keine Buchungsfreigabe. Die Suche wird auch im vorhandenen Assist-Endpunkt /stock verwendet.

Für Sprache kann man das Tastaturdiktat nutzen oder im Artikeltab das Suchmikrofon wählen (HTTPS, Mikrofonfreigabe, lokales Whisper-Modell; ggf. einmaliger Modelldownload). Der bestehende funktionierende Apple-Kurzbefehl für Buchung/Vorschau bleibt unverändert. QR/NFC öffnet einen Lagerort mit dem Bestand seiner Unterlagerorte; die bestehenden Tags bleiben unverändert.

## Bestand
Mindestbestand am Artikel einstellen; Nachbestellliste = Mindestbestand minus Gesamtbestand, falls positiv. Export als Textdatei. Gezählten Bestand im Bestandstab wählen, aktuellen Bestand und neuen Sollbestand prüfen, ausdrücklich bestätigen. Abweichungen werden als eigene Buchung gespeichert.

Die Historie zeigt bis zu 200 Bewegungen mit Zeit, Lagerort, Grund und ab 0.4.8 Vorher-/Nachher-Mengen. Storno erzeugt Gegenbuchungen, löscht keine Geschichte und storniert die gesamte bestätigte Gruppe (z. B. beide Seiten einer Umbuchung oder alle Positionen einer Siri-/Importbuchung). Spätere Änderungen, abweichende Einheit oder bereits erfolgtes Storno sperren Rückgängig; ältere Buchungen vor 0.4.8 haben keine verlässlichen Vorher-Werte und bleiben nur lesbar. Neue Stammdaten und Import-IDs bleiben auch nach Storno erhalten. Artikel/Lagerorte mit Buchungshistorie können nicht einfach gelöscht werden.

## Dubletten
Im Artikeltab „Dubletten prüfen und zusammenführen“ öffnen. Vorschläge verwenden Namen, alternative Namen und Hersteller-/Artikelnummer; sie beweisen keine Identität. Quelle und Ziel ausdrücklich auswählen, Vorschau prüfen und endgültig bestätigen. Die Ziel-ID bleibt; Bestände werden je Lagerort addiert, Dokumente und Bewegungen übertragen. Widersprüche bei Einheit, Typ, Hersteller, Modell, Artikel-/Seriennummer oder technischen Eigenschaften blockieren den Vorgang. Ziel-Stammdaten haben Vorrang; fehlende Werte werden ergänzt, Beschreibungen kombiniert, Mindestbestand ist der größere Wert. Quell-Stammdaten werden archiviert; Zusammenführung nur über HA Ingress, nicht per Storno umkehrbar. Alte Stornogruppen werden vorsorglich blockiert. Vor einer größeren Bereinigung eine Home-Assistant-Sicherung erstellen.

Alle Schemaänderungen sind additiv bei Upgrade von 0.4.6; keine automatische Zusammenführung. Kein zusätzlicher Cloud-Dienst oder API-Abo nötig.
