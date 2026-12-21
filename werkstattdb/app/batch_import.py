"""Local inventory snapshot import. No model, network, or raw file persistence."""
import hashlib
import hmac
import json
import math
import secrets
import sqlite3
import uuid
from contextlib import closing
from apple_preview import norm
import stock_ops
import catalog_search
import price_import

MAX_ARTICLES=250
MAX_LOCATIONS=250
MAX_BYTES=1_000_000
KEY=secrets.token_bytes(32)
FIELDS={"name","hersteller","modell","artikelnummer","seriennummer","beschreibung","einheit","menge","lagerort","typ","synonyme","eigenschaften"}
FIELDS |= price_import.PRICE_FIELDS
REQUIRED={"name","einheit","menge","lagerort"}

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

def init(db):
    stock_ops.init(db)
    catalog_search.init(db)
    price_import.init(db)
    db.execute("""CREATE TABLE IF NOT EXISTS inventory_imports(
        import_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE,
        article_count INTEGER NOT NULL, movement_count INTEGER NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")

def text_field(value,label,required=False):
    if value is None and not required: return ""
    if not isinstance(value,str) or len(value)>500 or (required and not value.strip()):
        raise ValueError(f"{label}: gültiger Text erforderlich (max. 500 Zeichen).")
    return value.strip()

def path_field(value,label):
    if not isinstance(value,list) or not 1<=len(value)<=12:
        raise ValueError(f"{label}: vollständiger Lagerort als Liste von 1–12 Ebenen erforderlich.")
    result=[text_field(p,label,True) for p in value]
    if any(len(p)>150 or any(c in p for c in ("›",">",",")) for p in result):
        raise ValueError(f"{label}: jede Ebene einzeln angeben, ohne Trennzeichen.")
    return result

def normalize(data):
    if not isinstance(data,dict) or set(data)!={"format","import_id","lagerorte","artikel"} or data["format"]!="werkstattdb-inventur-v1":
        raise ValueError("Format werkstattdb-inventur-v1 mit import_id, lagerorte und artikel erforderlich.")
    try: iid=str(uuid.UUID(data["import_id"]))
    except (ValueError,TypeError,AttributeError): raise ValueError("import_id muss eine UUID sein.") from None
    locs,items=data["lagerorte"],data["artikel"]
    if not isinstance(locs,list) or len(locs)>MAX_LOCATIONS or not isinstance(items,list) or len(items)>MAX_ARTICLES or not (locs or items):
        raise ValueError("1–250 Artikel und/oder bis zu 250 Lagerortpfade erforderlich.")
    locations=[path_field(p,f"Lagerort {i}") for i,p in enumerate(locs,1)]
    articles=[]
    for i,a in enumerate(items,1):
        if not isinstance(a,dict) or not REQUIRED<=set(a)<=FIELDS:
            raise ValueError(f"Artikel {i}: Pflichtfelder name, einheit, menge, lagerort; unbekannte Felder sind nicht erlaubt.")
        q=a["menge"]
        if type(q) not in (int,float) or not 0<=q<=1e9 or not math.isfinite(q):
            raise ValueError(f"Artikel {i}: Menge muss eine bekannte Zahl zwischen 0 und 1 Milliarde sein.")
        row={k:text_field(a.get(k),f"Artikel {i} / {k}",k in ("name","einheit")) for k in FIELDS-{"menge","lagerort","synonyme","eigenschaften"}-price_import.PRICE_FIELDS}
        # Preserve fingerprints of v1 files that do not contain the new optional fields.
        alt=catalog_search.aliases(a.get("synonyme"))
        props=catalog_search.properties(a.get("eigenschaften"))
        if alt: row["synonyme"]=alt
        if props: row["eigenschaften"]=props
        prices=price_import.normalize_article(a)
        if prices:row["preise"]=prices
        row["menge"]=float(q)
        row["lagerort"]=path_field(a["lagerort"],f"Artikel {i}")
        if row["typ"] and row["typ"] not in ("Werkzeug","Elektrowerkzeug","Verbrauchsmaterial","Material","Maschine","Sonstiges"):
            raise ValueError(f"Artikel {i}: unbekannter Artikeltyp.")
        articles.append(row)
    paths={tuple(norm(p) for p in path[:n]) for path in locations+[a["lagerort"] for a in articles] for n in range(1,len(path)+1)}
    if len(paths)>1000: raise ValueError("Maximal 1000 Hierarchieebenen pro Datei.")
    return {"format":data["format"],"import_id":iid,"lagerorte":locations,"artikel":articles}

def plan(db,data):
    data=normalize(data)
    fingerprint=digest({"format":data["format"],"lagerorte":sorted(data["lagerorte"],key=canonical),"artikel":sorted([{k:v for k,v in a.items() if k!="preise"} for a in data["artikel"]],key=canonical)})
    # A previous committed import must never reapply a snapshot after stock changes.
    prior=db.execute("SELECT import_id,fingerprint FROM inventory_imports WHERE import_id=? OR fingerprint=?",(data["import_id"],fingerprint)).fetchone()
    if prior:
        raise ValueError("Diese Import-ID oder dieser identische Inhalt wurde bereits importiert.")
    db.row_factory=sqlite3.Row
    locations=[dict(r) for r in db.execute("SELECT id,name,parent_id FROM locations ORDER BY id")]
    makers=[dict(r) for r in db.execute("SELECT id,name FROM manufacturers ORDER BY id")]
    items=[dict(r) for r in db.execute("SELECT id,name,manufacturer_id,model,part_number,serial_number,unit,item_type,description,aliases,properties FROM items ORDER BY id")]
    new_locations=[]; new_makers=[]; new_items=[]; rows=[]; warnings=[]; seen=set(); prices=[]
    def resolve_path(parts):
        parent=None
        actual=[]
        for part in parts:
            matches=[r for r in locations if r["parent_id"]==parent and norm(r["name"])==norm(part)]
            if len(matches)>1: raise ValueError("Mehrdeutiger Lagerort: "+" › ".join(parts))
            if matches: loc=matches[0]
            else:
                loc={"id":"L"+str(len(new_locations)+1),"name":part,"parent_id":parent,"path":actual+[part]}
                new_locations.append(loc)
                locations.append(loc)
            parent=loc["id"];actual.append(loc["name"])
        return parent,actual
    def resolve_maker(name):
        if not name: return None
        found=[m for m in makers if norm(m["name"])==norm(name)]
        if len(found)>1: raise ValueError("Mehrdeutiger Hersteller: "+name)
        if found: return found[0]["id"]
        m={"id":"M"+str(len(new_makers)+1),"name":name}
        makers.append(m);new_makers.append(m)
        return m["id"]
    for path in data["lagerorte"]: resolve_path(path)
    for i,a in enumerate(data["artikel"],1):
        lid,path=resolve_path(a["lagerort"])
        mid=resolve_maker(a["hersteller"])
        matches=[r for r in items if norm(r["name"])==norm(a["name"]) and (mid is None or mid==r["manufacturer_id"]) and all(not a[k] or norm(r[col] or "")==norm(a[k]) for k,col in (("modell","model"),("artikelnummer","part_number"),("seriennummer","serial_number")))]
        if len(matches)>1: raise ValueError(f"Artikel {i}: mehrere Treffer für {a['name']}. Hersteller/Modell/Artikelnummer/Seriennummer präzisieren.")
        if matches:
            item=matches[0]
            if type(item["id"]) is str and ((a.get("synonyme") and a["synonyme"]!=item["aliases"]) or (a.get("eigenschaften") and a["eigenschaften"]!=json.loads(item["properties"]))):
                raise ValueError(f"Artikel {i}: widersprüchliche Eigenschaften bei Neuanlage.")
            if norm(item["unit"])!=norm(a["einheit"]): raise ValueError(f"Artikel {i}: Einheit stimmt nicht mit vorhandenem Artikel überein ({item['unit']}).")
            if type(item["id"]) is int and (any(a[k] and a[k]!=item[col] for k,col in (("beschreibung","description"),("typ","item_type"))) or (a.get("synonyme") and a["synonyme"]!=item["aliases"]) or (a.get("eigenschaften") and a["eigenschaften"]!=json.loads(item["properties"]))):
                warnings.append(f"Artikel {i}: vorhandene Stammdaten bleiben unverändert.")
        else:
            if a["seriennummer"] and any(norm(r["serial_number"] or "")==norm(a["seriennummer"]) and r["manufacturer_id"]==mid for r in items):
                raise ValueError(f"Artikel {i}: Seriennummer existiert bereits unter anderem Artikelnamen.")
            if any(norm(r["name"])==norm(a["name"]) for r in items):
                warnings.append(f"Artikel {i}: ähnlicher Artikel vorhanden, separate Neuanlage prüfen.")
            item={"id":"I"+str(len(new_items)+1),"name":a["name"],"manufacturer_id":mid,"model":a["modell"],"part_number":a["artikelnummer"],"serial_number":a["seriennummer"],"unit":a["einheit"],"item_type":a["typ"] or "Werkzeug","description":a["beschreibung"],"aliases":a.get("synonyme",""),"properties":json.dumps(a.get("eigenschaften",{}),ensure_ascii=False,sort_keys=True)}
            items.append(item);new_items.append(item)
        if a.get("preise"):prices.append((item["id"],item["name"],item["unit"],a["preise"]))
        key=(item["id"],lid)
        if key in seen: raise ValueError(f"Artikel {i}: gleicher Artikel am selben Lagerort doppelt enthalten; Mengen zusammenfassen.")
        seen.add(key)
        old=None
        if type(item["id"]) is int and type(lid) is int:
            found=db.execute("SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?",key).fetchone()
            if found: old=found[0]
        before=old if old is not None else 0
        if not math.isfinite(before): raise ValueError("Ungültiger vorhandener Bestand.")
        rows.append({"article":a,"item_id":item["id"],"location_id":lid,"path":path,"before":before,"after":a["menge"],"delta":a["menge"]-before,"existing_stock":old is not None,"existing_item":type(item["id"]) is int,"matched_item":item,"matched_maker":next((m["name"] for m in makers if m["id"]==item["manufacturer_id"]),"")})
    return {"import_id":data["import_id"],"fingerprint":fingerprint,"rows":rows,"new_locations":new_locations,"new_makers":new_makers,"new_items":new_items,"warnings":warnings,"price_rows":price_import.price_rows(db,prices),
            "changes_existing":any(r["existing_stock"] and r["delta"]!=0 for r in rows),
            "has_new":bool(new_locations or new_makers or new_items)}

def signature(p):
    return hmac.new(KEY,canonical(p),hashlib.sha256).hexdigest()

def preview(db,data):
    p=plan(db,data)
    return dict(p,approval=signature(p),status="preview_only")

def commit(db,data,approval,confirmed,confirm_new,confirm_existing):
    """Caller supplies connection; all writes, ledger and checks share one transaction."""
    if confirmed is not True: raise ValueError("Ausdrückliche Importfreigabe fehlt.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        p=plan(db,data)
        if not isinstance(approval,str) or not hmac.compare_digest(approval,signature(p)):
            raise ValueError("Vorschau nicht mehr aktuell. Datei erneut prüfen.")
        if p["has_new"] and confirm_new is not True: raise ValueError("Neuanlagen bestätigen.")
        if p["changes_existing"] and confirm_existing is not True: raise ValueError("Änderung vorhandener Bestände bestätigen.")
        ids={}
        def real(i): return ids[i] if isinstance(i,str) else i
        for m in p["new_makers"]:
            ids[m["id"]]=db.execute("INSERT INTO manufacturers(name) VALUES(?)",(m["name"],)).lastrowid
        for l in p["new_locations"]:
            ids[l["id"]]=db.execute("INSERT INTO locations(name,parent_id,qr_token) VALUES(?,?,?)",(l["name"],real(l["parent_id"]),"WDB-LOC-"+uuid.uuid4().hex)).lastrowid
        for a in p["new_items"]:
            ids[a["id"]]=db.execute("INSERT INTO items(name,manufacturer_id,model,part_number,serial_number,unit,item_type,description,aliases,properties) VALUES(?,?,?,?,?,?,?,?,?,?)",(a["name"],real(a["manufacturer_id"]),a["model"],a["part_number"],a["serial_number"],a["unit"],a["item_type"],a["description"],a["aliases"],a["properties"])).lastrowid
        movements=0
        oid=stock_ops.operation(db,"Batch-Erstinventur") if any(r["delta"]!=0 for r in p["rows"]) else None
        for r in p["rows"]:
            iid,lid=real(r["item_id"]),real(r["location_id"])
            if r["delta"]!=0 or not r["existing_stock"]:
                db.execute("INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity",(iid,lid,r["after"]))
            if r["delta"]!=0:
                stock_ops.record(db,oid,iid,lid,r["before"],r["after"],"Batch-Erstinventur "+p["import_id"])
                movements+=1
        imported_prices=price_import.save_rows(db,p["price_rows"],real)
        db.execute("INSERT INTO inventory_imports(import_id,fingerprint,article_count,movement_count) VALUES(?,?,?,?)",(p["import_id"],p["fingerprint"],len(p["rows"]),movements))
    return {"status":"imported","articles":len(p["rows"]),"movements":movements,"new_locations":len(p["new_locations"]),"new_items":len(p["new_items"]),"new_makers":len(p["new_makers"]),"prices":imported_prices}
