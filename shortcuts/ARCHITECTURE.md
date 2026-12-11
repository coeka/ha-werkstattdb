# Apple Intelligence – 0.3.5 (Entwurf)

Das iPhone verarbeitet Sprache und Modellantworten lokal. Kein Ollama, kein Modell auf HAOS. Der Kurzbefehl lädt das aktuelle Schema und die Anweisung vom Server. Originaltext und Modellantwort sind nicht vertrauenswürdig; nur validierte Vorschläge werden angezeigt. Keine automatische Buchung.

## SD-Karte
- Dialogzustand ausschließlich im RAM, mit Ablaufzeit und Obergrenzen für Sitzungen und Nutzdaten.
- Keine Sprachdateien, Rohtexte, KI-Antworten oder Debug-Protokolle dauerhaft speichern.
- Keine periodischen Datenbankabfragen, kein zusätzlicher Swap, keine Modellinstallation.
- Vorschau und Kontextabruf lesen die DB; bestätigte Buchungen erfolgen atomar in einer Transaktion mit normaler SQLite-Dauerhaftigkeit. Nur fachliche Buchungsdaten und neutraler Buchungsgrund werden gespeichert.
- Keine Änderung an HAOS-Swap, SQLite-Sicherheitsparametern oder bestehenden Aufzeichnungen.

## Sicherheit und Funktionsumfang
- Authentifizierter Transport über Home Assistant; keine ungeschützte Portfreigabe. TLS oder eine gleichwertig geschützte Verbindung für Zugangsdaten erforderlich. Interner Assist-Port ist nicht direkt vom iPhone erreichbar.
- Schema aus tatsächlich unterstützten Feldern ableiten, unbekannte Felder ablehnen. Abmessungen und Modellnummern bewahren; indirekte Lagerorte nur bei eindeutiger Zuordnung auflösen.
- Server prüft Pflichtfelder, IDs, Einheiten, Dubletten und Mengen. Neue Artikel/Hersteller/Lagerorte explizit anzeigen. Bestätigung an konkreten Vorschlag binden; Wiederholungsbuchungen verhindern.
- Bestehende Assist-Abfrage bleibt erhalten. Keine Freigabe vor Tests für ungültige Antworten, Abbruch, Ablauf, Wiederholung und atomare Buchung.

Status: Architekturentwurf, noch keine funktionsfähige Siri-Schnittstelle. Freihändige Bedienung und Transport auf dem Zielgerät separat prüfen.
