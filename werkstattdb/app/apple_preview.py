"""Read-only prototype; no model, audio, transcript or dialog files."""
import json
import math
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

FIELDS = {
    "name": "Vollständiger Artikelname inklusive Abmessungen, z.B. Schrauben M6 x 40",
    "hersteller": "Herstellername",
    "modell": "Exakte Modellnummer",
    "menge": "Positive Zahl",
    "einheit": "Mengeneinheit",
    "lagerort": "Vollständiger hierarchischer Lagerort von außen nach innen, durch Kommas getrennt",
    "richtung": "in für Zugang, out für Entnahme; sonst null",
    "beschreibung": "Weitere ausdrücklich genannte Eigenschaften"
}

def instructions():
    example = {"artikel": [
        {"name":"Schrauben M8 x 30","hersteller":None,"modell":None,"menge":50,"einheit":"Stück","lagerort":"Schrank 2, Fach 4","richtung":"in","beschreibung":None},
        {"name":"Akkuschrauber","hersteller":"Bosch","modell":"GSR 18V-55","menge":2,"einheit":"Stück","lagerort":"Schrank 2, Fach 4","richtung":"in","beschreibung":None},
        {"name":"Stichsäge","hersteller":"Makita","modell":None,"menge":1,"einheit":"Stück","lagerort":"Schrank 2, Fach 4","richtung":"in","beschreibung":"Farbe: rot"}
    ]}
    return {"version": 2, "fields": FIELDS, "prompt":
        "Extrahiere bis zu fünf unterschiedliche Artikel als getrennte JSON-Objekte. "
        "Ein Objekt je Artikeltyp, niemals Werkzeuge in Beschreibungen anderer Artikel verstecken. "
         "Hersteller, Modell und Farbe gelten ausschließlich für den ausdrücklich zugehörigen Artikel. "
        "Eine Modellnummer ist kein Hersteller. Wenn kein Hersteller genannt wird, hersteller null. "
         "Nur ausdrücklich gemeinsame Angaben auf mehrere Artikel übertragen. "
        "Lagerorte immer von außen nach innen als getrennte Ebenen angeben: Werkstatt, Schrank 5, Fach 2, Kiste 3. "
        "Bei Kiste 3 in Fach 2 von Schrank 5 lautet der Pfad Schrank 5, Fach 2, Kiste 3. "
        "Keine Ebenen erfinden oder Kisten mit Artikeln verwechseln. Keine Lagerortverschiebungen als Bestandsbuchung interpretieren. "
        "Artikelname ohne Hersteller und Modell, aber mit allen Maßen, Gewinden und Größen. "
        "Modellnummern vollständig und unverändert. Gekauft, erhalten, hinzugefügt = in; "
        "verbraucht, entnommen = out. Bei unklarer Absicht null; keine Buchung selbst ausführen. "
        "Einheit Stück für einzelne Werkzeuge. Fehlende Angaben null. "
        "Korrekturen berücksichtigen. Keine erfundenen Angaben. Alle Felder ausgeben. "
        "BEISPIEL (nicht die tatsächliche Eingabe): 50 Schrauben M8 mal 30, zwei Bosch Akkuschrauber "
        "GSR 18V-55 und eine rote Makita Stichsäge gekauft, alles in Schrank 2 Fach 4. "
        "Korrektes Ergebnis: " + json.dumps(example, ensure_ascii=False) +
        ". ENDE BEISPIEL. Verarbeite ausschließlich die folgende tatsächliche Eingabe. "
        "Antworte nur mit gültigem JSON ohne Markdown oder Erklärungen."}

def norm(value):
    return re.sub(r"\s+", " ", value.strip()).casefold()

def path_parts(value):
    """Normalize spoken numbered levels while preserving labels for new locations."""
    words = {"eins":"1","ein":"1","eine":"1","zwei":"2","drei":"3","vier":"4","fünf":"5","sechs":"6","sieben":"7","acht":"8","neun":"9","zehn":"10"}
    levels = r"schrank|fach|regal|schublade|box|kiste|behälter|container|koffer|lade"
    value = re.sub(r"\s+", " ", value.strip())
    value = re.sub(r"\b("+levels+r")\s+(eins|ein|eine|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn)\b",
                   lambda m: m[1]+" "+words[m[2].casefold()], value, flags=re.IGNORECASE)
    value = re.sub(r"\s+(?=(?:"+levels+r")\s+\d+\b)", ",", value, flags=re.IGNORECASE)
    return tuple(part.strip() for part in re.split(r"[,›>]",value) if part.strip())

def path_norm(value):
    return tuple(norm(part) for part in path_parts(value))

def clean(entry):
    if not isinstance(entry, dict) or set(entry) != set(FIELDS):
        raise ValueError("JSON-Felder fehlen oder sind unbekannt. Bitte erneut verarbeiten.")
    result = {}
    for key, value in entry.items():
        # Shortcuts can serialize JSON null as the literal string "null".
        if isinstance(value, str) and value.strip().casefold() == "null":
            value = None
        if key == "menge":
            if value is not None and (type(value) not in (int, float) or not 0 < value <= 1e9 or not math.isfinite(value)):
                raise ValueError("Ungültige Menge.")
        elif value is not None:
            if not isinstance(value, str) or len(value) > 500:
                raise ValueError("Ungültiges Textfeld.")
            value = value.strip() or None
        result[key] = value
    if result["richtung"] not in (None, "in", "out"):
        raise ValueError("Ungültige Buchungsrichtung.")
    return result

def decode_output(output):
    """Accept JSON text from Shortcuts, but never guess missing article data."""
    for _ in range(2):
        if not isinstance(output, str):
            break
        if len(output) > 32768:
            raise ValueError("KI-Antwort zu lang.")
        output = output.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", output, re.IGNORECASE)
        if fenced:
            output = fenced[1]
        try:
            output = json.loads(output)
        except (ValueError, RecursionError):
            raise ValueError("KI-Antwort enthält keinen gültigen JSON-Text.") from None
    # Shortcuts may unwrap the article array or the model may return it directly.
    # Normalize only a bare array; preview still validates its size and every field.
    if isinstance(output, list):
        output = {"artikel": output}
    if not isinstance(output, dict):
        raise ValueError("KI-Antwort muss ein JSON-Objekt mit artikel enthalten (empfangen: "+type(output).__name__+").")
    if set(output) != {"artikel"}:
        raise ValueError("KI-Antwort muss genau den Schlüssel artikel enthalten.")
    return output

def preview(db_path, transcript, output):
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 4000:
        raise ValueError("Originaltext fehlt oder ist zu lang.")
    output = decode_output(output)
    entries = output["artikel"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 5:
        raise ValueError("Bitte ein bis fünf Artikel erfassen.")
    entries = [clean(e) for e in entries]
    with closing(sqlite3.connect(Path(db_path).as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        makers = list(db.execute("SELECT id,name FROM manufacturers"))
        items = list(db.execute("SELECT id,name,model,unit,manufacturer_id FROM items"))
        locations = {r["id"]: r for r in db.execute("SELECT id,name,parent_id FROM locations")}
    def full_path(lid):
        parts, seen = [], set()
        while lid is not None:
            if lid in seen or lid not in locations:
                return None
            seen.add(lid)
            row = locations[lid]
            parts.append(row["name"])
            lid = row["parent_id"]
        return tuple(part for p in reversed(parts) for part in path_norm(p))
    paths = {lid: full_path(lid) for lid in locations}
    def display_path(lid):
        parts,seen=[],set()
        while lid is not None and lid in locations and lid not in seen:
            seen.add(lid)
            row=locations[lid]
            parts.insert(0,row["name"])
            lid=row["parent_id"]
        return " › ".join(parts)
    result, questions = [], []
    seen_locations = set()
    seen_makers = set()
    warnings = []
    text = norm(transcript)
    incoming = bool(re.search(r"\b(gekauft|erhalten|hinzugefügt)\b", text))
    outgoing = bool(re.search(r"\b(verbraucht|entnommen|weggeworfen)\b", text))
    for i, e in enumerate(entries, 1):
        if e["richtung"] is None and incoming != outgoing and not re.search(r"\b(nicht|kein|keine|keinen|doch nicht)\b", text):
            e["richtung"] = "in" if incoming else "out"
            warnings.append(f"Artikel {i}: Buchungsrichtung aus Originaltext vorgeschlagen; bitte prüfen.")
        if e["hersteller"] and e["modell"] and norm(e["hersteller"]) == norm(e["modell"]):
            e["hersteller"] = None
            warnings.append(f"Artikel {i}: Hersteller entsprach Modellnummer und wurde entfernt. Bitte Hersteller prüfen.")
        missing = [k for k in ("name","menge","einheit","lagerort","richtung") if e[k] is None]
        if missing:
            questions.append(f"Artikel {i}: Bitte ergänzen: "+", ".join(missing))
        maker_matches = [r for r in makers if e["hersteller"] and norm(r["name"]) == norm(e["hersteller"])]
        matches = [r for r in items if e["name"] and norm(r["name"]) == norm(e["name"])]
        if e["modell"]:
            matches = [r for r in matches if norm(r["model"] or "") == norm(e["modell"])]
        if e["hersteller"]:
            matches = [r for r in matches if any(m["id"] == r["manufacturer_id"] for m in maker_matches)]
        wanted = path_norm(e["lagerort"]) if e["lagerort"] else ()
        locs = [lid for lid, p in paths.items() if wanted and p and p[-len(wanted):] == wanted]
        parent_ambiguous=False
        parent_id=None
        parent_path=None
        # A missing leaf under a uniquely identified existing parent may be created
        # below that parent, not as a duplicate top-level cabinet.
        if wanted and not locs:
            for n in range(len(wanted)-1,0,-1):
                prefix=wanted[:n]
                parents=[lid for lid,p in paths.items() if p and p[-n:]==prefix]
                if not parents:
                    continue
                if len(parents)>1:
                    parent_ambiguous=True
                    questions.append(f"Artikel {i}: Übergeordneter Lagerort mehrdeutig. Bitte vollständigen Pfad angeben.")
                else:
                    parent_id=parents[0]
                    parent_path=display_path(parent_id)
                    e["lagerort"]=parent_path+" › "+" › ".join(path_parts(e["lagerort"])[n:])
                    wanted=path_norm(e["lagerort"])
                break
        if e["name"] and len(matches) != 1:
            questions.append(f"Artikel {i}: Artikel eindeutig auswählen oder Neuanlage bestätigen.")
        if e["lagerort"] and len(locs) != 1 and path_norm(e["lagerort"]) not in seen_locations:
            seen_locations.add(path_norm(e["lagerort"]))
            questions.append(f"Lagerort {e['lagerort']}: eindeutig auswählen oder Neuanlage bestätigen.")
        if e["hersteller"] and len(maker_matches) != 1 and norm(e["hersteller"]) not in seen_makers:
            seen_makers.add(norm(e["hersteller"]))
            questions.append(f"Hersteller {e['hersteller']}: auswählen oder Neuanlage bestätigen.")
        if len(matches) == 1 and e["einheit"] and norm(matches[0]["unit"]) != norm(e["einheit"]):
            questions.append(f"Artikel {i}: Einheit stimmt nicht mit dem vorhandenen Artikel überein.")
        result.append({"fields": e, "location_names": [display_path(lid) for lid in locs[:10]], "location_parent_ambiguous":parent_ambiguous, "location_parent_id":parent_id, "location_parent_path":parent_path, "item_candidates": [dict(r) for r in matches[:10]],
                       "location_candidates": locs[:10], "manufacturer_candidates": [dict(r) for r in maker_matches[:10]]})
    for key in ("hersteller", "beschreibung", "modell"):
        repeated = {}
        for i, e in enumerate(entries, 1):
            if e[key]:
                repeated.setdefault(norm(e[key]), []).append(i)
        for value, ids in repeated.items():
            if len(ids) > 1:
                warnings.append(f"Gleiche Angabe ({key}: {value}) bei Artikeln {ids}: Zuordnung mit Originaltext prüfen.")
    return {"articles": result, "questions": questions, "warnings": warnings, "original": transcript,
            "can_commit": False, "status": "preview_only"}

def spoken_preview(value):
    parts = ["Ich habe "+str(len(value["articles"]))+" Artikel erkannt."]
    for article in value["articles"]:
        f = article["fields"]
        direction = {"in":"Zugang", "out":"Entnahme"}.get(f["richtung"], "Buchungsrichtung unklar")
        identity = ", ".join(x for x in (f["name"], f["hersteller"], f["modell"]) if x) or "Unbekannter Artikel"
        parts.append(f"{identity}: {direction}, {f['menge'] if f['menge'] is not None else 'Menge unbekannt'} {f['einheit'] or ''}, {f['lagerort'] or 'Lagerort unbekannt'}.")
        if f["beschreibung"]:
            parts.append(f["beschreibung"]+".")
    parts.extend(value["questions"])
    parts.extend(value["warnings"])
    parts.append("Bitte alle Angaben prüfen. Es wurde nichts gespeichert.")
    return " ".join(parts)

class Sessions:
    """Bounded, process-local preview state. No background worker or storage."""
    def __init__(self, limit=8, ttl=600):
        self.limit, self.ttl = limit, ttl
        self.entries = {}
        self.lock = threading.Lock()

    def prune(self, now):
        for key in list(self.entries):
            if self.entries[key][0] <= now:
                del self.entries[key]

    def put(self, value):
        with self.lock:
            now = time.monotonic()
            self.prune(now)
            if len(self.entries) >= self.limit:
                raise ValueError("Zu viele offene Vorschauen. Bitte eine abbrechen.")
            key = secrets.token_urlsafe(24)
            self.entries[key] = (now+self.ttl, value)
            return key

    def get(self, key):
        with self.lock:
            self.prune(time.monotonic())
            entry = self.entries.get(key)
            return entry[1] if entry else None

    def replace(self, key, value):
        with self.lock:
            now = time.monotonic()
            self.prune(now)
            if key not in self.entries:
                raise ValueError("Sitzung abgelaufen.")
            self.entries[key] = (now+self.ttl, value)

    def cancel(self, key):
        with self.lock:
            self.entries.pop(key, None)
