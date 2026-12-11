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
    "lagerort": "Vollständiger hierarchischer Lagerort",
    "richtung": "in für Zugang, out für Entnahme; sonst null",
    "beschreibung": "Weitere ausdrücklich genannte Eigenschaften"
}

def instructions():
    return {"version": 1, "fields": FIELDS, "prompt":
        "Extrahiere maximal fünf Artikel. Antworte nur mit JSON. "
        "Behalte Abmessungen und Modellnummern exakt bei. Löse gemeinsame "
        "Lagerorte und Korrekturen auf. Fehlende Angaben sind null. "
        "Erfinde nichts. Benutze diese Struktur: " +
        json.dumps({"artikel": [{k: None for k in FIELDS}]}, ensure_ascii=False) +
        ". Feldbeschreibung: " + json.dumps(FIELDS, ensure_ascii=False)}

def norm(value):
    return re.sub(r"\s+", " ", value.strip()).casefold()

def path_norm(value):
    return tuple(norm(part) for part in re.split(r"[,›>]", value) if part.strip())

def clean(entry):
    if not isinstance(entry, dict) or set(entry) != set(FIELDS):
        raise ValueError("JSON-Felder fehlen oder sind unbekannt. Bitte erneut verarbeiten.")
    result = {}
    for key, value in entry.items():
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

def preview(db_path, transcript, output):
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 4000:
        raise ValueError("Originaltext fehlt oder ist zu lang.")
    if not isinstance(output, dict) or set(output) != {"artikel"}:
        raise ValueError("Ungültige JSON-Struktur.")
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
        return tuple(norm(p) for p in reversed(parts))
    result, questions = [], []
    for i, e in enumerate(entries, 1):
        missing = [k for k in ("name","menge","einheit","lagerort","richtung") if e[k] is None]
        if missing:
            questions.append(f"Artikel {i}: Bitte ergänzen: "+", ".join(missing))
        maker_matches = [r for r in makers if e["hersteller"] and norm(r["name"]) == norm(e["hersteller"])]
        matches = [r for r in items if e["name"] and norm(r["name"]) == norm(e["name"])]
        if e["modell"]:
            matches = [r for r in matches if norm(r["model"] or "") == norm(e["modell"])]
        if e["hersteller"]:
            matches = [r for r in matches if any(m["id"] == r["manufacturer_id"] for m in maker_matches)]
        locs = [lid for lid, r in locations.items() if e["lagerort"] and
                (full_path(lid) == path_norm(e["lagerort"]) or
                 (len(path_norm(e["lagerort"])) == 1 and norm(r["name"]) == norm(e["lagerort"])))]
        if e["name"] and len(matches) != 1:
            questions.append(f"Artikel {i}: Artikel eindeutig auswählen oder Neuanlage bestätigen.")
        if e["lagerort"] and len(locs) != 1:
            questions.append(f"Artikel {i}: Lagerort eindeutig auswählen oder Neuanlage bestätigen.")
        if e["hersteller"] and len(maker_matches) != 1:
            questions.append(f"Artikel {i}: Hersteller auswählen oder Neuanlage bestätigen.")
        if len(matches) == 1 and e["einheit"] and norm(matches[0]["unit"]) != norm(e["einheit"]):
            questions.append(f"Artikel {i}: Einheit stimmt nicht mit dem vorhandenen Artikel überein.")
        result.append({"fields": e, "item_candidates": [dict(r) for r in matches[:10]],
                       "location_candidates": locs[:10], "manufacturer_candidates": [dict(r) for r in maker_matches[:10]]})
    return {"articles": result, "questions": questions, "original": transcript,
            "can_commit": False, "status": "preview_only"}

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

    def cancel(self, key):
        with self.lock:
            self.entries.pop(key, None)
