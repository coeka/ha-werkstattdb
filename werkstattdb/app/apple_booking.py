"""Opt-in Siri booking. No dialog persistence; only inventory transactions."""
import stock_ops
import math
import sqlite3
import uuid
from contextlib import closing
from apple_preview import norm, path_norm, path_parts, clean

def make_plan(value):
    rows = []
    blockers = []
    for i, article in enumerate(value["articles"], 1):
        f = clean(article["fields"])
        if any(f[k] is None for k in ("name", "menge", "einheit", "lagerort", "richtung")):
            blockers.append(f"Artikel {i}: Pflichtangaben fehlen.")
        if f["hersteller"] and f["modell"] and norm(f["hersteller"]) == norm(f["modell"]):
            blockers.append(f"Artikel {i}: Hersteller und Modell sind identisch. Bitte korrigieren.")
        a, b, c = (article[k] for k in ("item_candidates", "location_candidates", "manufacturer_candidates"))
        if any(len(x)>1 for x in (a,b,c)):
            blockers.append(f"Artikel {i}: Mehrdeutige Zuordnung. Bitte präzisieren.")
        if f["richtung"] == "out" and (not a or not b):
            blockers.append(f"Artikel {i}: Entnahme nur aus vorhandenem Artikel und Lagerort möglich.")
        if a and f["einheit"] and norm(a[0]["unit"]) != norm(f["einheit"]):
            blockers.append(f"Artikel {i}: Mengeneinheit korrigieren.")
        if article.get("location_parent_ambiguous"):
            blockers.append(f"Artikel {i}: Übergeordneter Lagerort nicht eindeutig.")
        if not b and f["lagerort"] and len(path_norm(f["lagerort"])) < 2:
            blockers.append(f"Artikel {i}: Für einen neuen Lagerort bitte vollständigen Pfad mit Oberort angeben.")
        rows.append({"fields":f, "item_id":a[0]["id"] if len(a)==1 else None,
                     "location_id":b[0] if len(b)==1 else None,
                     "manufacturer_id":c[0]["id"] if len(c)==1 else None,
                     "location_name":article["location_names"][0] if len(b)==1 else None,
                     "location_parent_id":article.get("location_parent_id"),"location_parent_path":article.get("location_parent_path")})
    return rows, blockers

def plan_speech(rows):
    parts = []
    for row in rows:
        f = row["fields"]
        parts.append(", ".join(str(x) for x in (f["name"], f["hersteller"], f["modell"], f["beschreibung"]) if x)
                     + f": {'Zugang' if f['richtung']=='in' else 'Entnahme'}, {f['menge']:g} {f['einheit']}, Lagerort {row['location_name'] or f['lagerort']}.")
        if not row["item_id"]:
            parts.append("Neuer Artikel "+f["name"]+".")
        if not row["location_id"]:
            parts.append("Neuer Lagerort, vollständiger Pfad "+f["lagerort"]+".")
        if f["hersteller"] and not row["manufacturer_id"]:
            parts.append("Neuer Hersteller "+f["hersteller"]+".")
    return " ".join(parts)+" Wenn alles stimmt, sage exakt: Ja buchen. Sonst korrigieren oder abbrechen."

def book(db_path, rows):
    """Only invoked for immutable, confirmed RAM plan. Recheck all targets in transaction."""
    with closing(sqlite3.connect(db_path, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            db.execute("BEGIN IMMEDIATE")
            oid=stock_ops.operation(db,"Siri-Buchung")
            booked = []
            created_items, created_locations, created_makers = {}, {}, {}
            def maker_id(row):
                f = row["fields"]
                if not f["hersteller"]:
                    return None
                key = norm(f["hersteller"])
                matches = [r for r in db.execute("SELECT id,name FROM manufacturers") if norm(r["name"])==key]
                expected = row["manufacturer_id"]
                if expected is not None:
                    if len(matches)!=1 or matches[0]["id"]!=expected:
                        raise ValueError("Hersteller geändert. Neue Vorschau erforderlich.")
                    return expected
                if key in created_makers:
                    return created_makers[key]
                if matches:
                    raise ValueError("Hersteller inzwischen vorhanden. Neue Vorschau erforderlich.")
                result = db.execute("INSERT INTO manufacturers(name) VALUES(?)",(f["hersteller"],)).lastrowid
                created_makers[key] = result
                return result
            def all_paths():
                locs = {r["id"]:r for r in db.execute("SELECT id,name,parent_id FROM locations")}
                result = {}
                for lid in locs:
                    parts,seen,current = [],set(),lid
                    while current is not None and current in locs and current not in seen:
                        seen.add(current)
                        parts.insert(0,path_norm(locs[current]["name"]))
                        current=locs[current]["parent_id"]
                    if current is None:
                        result[lid]=tuple(p for part in parts for p in part)
                return result
            def location_id(row):
                f=row["fields"]
                wanted=path_norm(f["lagerort"])
                paths=all_paths()
                matches=[lid for lid,p in paths.items() if wanted and p[-len(wanted):]==wanted]
                expected=row["location_id"]
                if expected is not None:
                    if matches!=[expected] or paths[expected]!=path_norm(row["location_name"]):
                        raise ValueError("Lagerort geändert. Neue Vorschau erforderlich.")
                    return expected
                if wanted in created_locations:
                    return created_locations[wanted]
                if matches:
                    raise ValueError("Lagerort inzwischen vorhanden. Neue Vorschau erforderlich.")
                # Full paths only; never guess an existing partial parent.
                parent=None
                for part,label in zip(wanted,path_parts(f["lagerort"])):
                    candidates=[r for r in db.execute("SELECT id,name FROM locations WHERE parent_id IS ?",(parent,)) if path_norm(r["name"])==(part,)]
                    if len(candidates)>1:
                        raise ValueError("Lagerort-Hierarchie mehrdeutig.")
                    parent=candidates[0]["id"] if candidates else db.execute("INSERT INTO locations(name,parent_id,qr_token) VALUES(?,?,?)",(label,parent,"WDB-LOC-"+uuid.uuid4().hex)).lastrowid
                created_locations[wanted]=parent
                return parent
            # Validate existing ancestors before any batch write; a moved cabinet
            # must not silently be recreated at its old path.
            paths=all_paths()
            for row in rows:
                parent=row.get("location_parent_id")
                if parent is not None and paths.get(parent)!=path_norm(row["location_parent_path"]):
                    raise ValueError("Übergeordneter Lagerort wurde verschoben. Neue Vorschau erforderlich.")
            for row in rows:
                f=clean(row["fields"])
                mid=maker_id(row)
                lid=location_id(row)
                candidates=[r for r in db.execute("SELECT id,name,model,unit,manufacturer_id FROM items") if norm(r["name"])==norm(f["name"]) and (not f["modell"] or norm(r["model"] or "")==norm(f["modell"])) and (not mid or r["manufacturer_id"]==mid)]
                iid=row["item_id"]
                key=(norm(f["name"]),norm(f["modell"] or ""),mid)
                if iid is not None:
                    if len(candidates)!=1 or candidates[0]["id"]!=iid or norm(candidates[0]["unit"])!=norm(f["einheit"]):
                        raise ValueError("Artikel geändert. Neue Vorschau erforderlich.")
                elif key in created_items:
                    iid,unit=created_items[key]
                    if norm(unit)!=norm(f["einheit"]):
                        raise ValueError("Widersprüchliche Einheiten.")
                else:
                    if f["richtung"]!="in" or candidates:
                        raise ValueError("Artikel inzwischen vorhanden oder Entnahme nicht möglich.")
                    # No inferred classification; default inventory type remains visible.
                    iid=db.execute("INSERT INTO items(name,manufacturer_id,model,unit,description) VALUES(?,?,?,?,?)",(f["name"],mid,f["modell"] or "",f["einheit"],f["beschreibung"] or "")).lastrowid
                    created_items[key]=(iid,f["einheit"])
                old=db.execute("SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?",(iid,lid)).fetchone()
                delta=f["menge"] if f["richtung"]=="in" else -f["menge"]
                new=(old["quantity"] if old else 0)+delta
                if not math.isfinite(new) or new<0:
                    raise ValueError("Bestand reicht nicht aus oder Menge ungültig.")
                db.execute("INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity",(iid,lid,new))
                stock_ops.record(db,oid,iid,lid,old["quantity"] if old else 0,new,"Siri – ausdrücklich bestätigt")
                booked.append({"item_id":iid,"location_id":lid,"delta":delta,"quantity":new})
        return {"ok":True,"status":"booked","booked":booked,"speech":f"{len(booked)} Bestandsbewegungen erfolgreich gebucht."}
