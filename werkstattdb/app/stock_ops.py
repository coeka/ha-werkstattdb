"""Transactional stock operations, conservative undo and explicit duplicate merge."""
import json
import math
import uuid
import hashlib
import hmac
import secrets
from catalog_search import catalog, norm, aliases, properties, path_map

KEY=secrets.token_bytes(32)

def init(db):
    have={r[1] for r in db.execute("PRAGMA table_info(stock_movements)")}
    for name,kind in (("operation_id","TEXT"),("before_qty","REAL"),("after_qty","REAL"),("unit_snapshot","TEXT"),("item_name_snapshot","TEXT")):
        if name not in have: db.execute("ALTER TABLE stock_movements ADD COLUMN "+name+" "+kind)
    db.execute("""CREATE TABLE IF NOT EXISTS stock_operations(
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, reversed_by TEXT, blocked INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("""CREATE TABLE IF NOT EXISTS item_merges(
        id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
        snapshot TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("CREATE INDEX IF NOT EXISTS stock_operation_idx ON stock_movements(operation_id)")
    db.execute("CREATE INDEX IF NOT EXISTS stock_pair_idx ON stock_movements(item_id,location_id,id)")

def operation(db,kind):
    oid=uuid.uuid4().hex
    db.execute("INSERT INTO stock_operations(id,kind) VALUES(?,?)",(oid,kind))
    return oid

def record(db,oid,iid,lid,before,after,reason):
    unit,name=db.execute("SELECT unit,name FROM items WHERE id=?",(iid,)).fetchone()
    db.execute("""INSERT INTO stock_movements(item_id,location_id,delta,reason,operation_id,before_qty,after_qty,unit_snapshot,item_name_snapshot)
        VALUES(?,?,?,?,?,?,?,?,?)""",(iid,lid,after-before,reason,oid,before,after,unit,name))

def quantity(db,iid,lid):
    row=db.execute("SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?",(iid,lid)).fetchone()
    return row[0] if row else 0

def set_stock(db,iid,lid,new):
    if not math.isfinite(new) or new<0: raise ValueError("Ungültiger oder negativer Bestand.")
    if not db.execute("SELECT 1 FROM items WHERE id=?",(iid,)).fetchone() or not db.execute("SELECT 1 FROM locations WHERE id=?",(lid,)).fetchone(): raise ValueError("Artikel oder Lagerort fehlt.")
    db.execute("INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity",(iid,lid,new))

def correction(db,data):
    if data.get("confirmed") is not True: raise ValueError("Bestandskorrektur ausdrücklich bestätigen.")
    iid,lid=int(data["item_id"]),int(data["location_id"])
    if type(data["quantity"]) not in (int,float) or type(data["expected"]) not in (int,float): raise ValueError("Gezählte Menge erforderlich.")
    new,expected=data["quantity"],data["expected"]
    if not math.isfinite(new) or not 0<=new<=1e9: raise ValueError("Gezählte Menge zwischen 0 und 1 Milliarde erforderlich.")
    db.execute("BEGIN IMMEDIATE")
    before=quantity(db,iid,lid)
    if before!=expected: raise ValueError("Bestand wurde inzwischen geändert. Neu prüfen.")
    if new==before: raise ValueError("Keine Bestandsänderung.")
    oid=operation(db,"Inventurkorrektur")
    set_stock(db,iid,lid,new)
    record(db,oid,iid,lid,before,new,"Inventurkorrektur: "+str(data.get("reason",""))[:300])
    return {"quantity":new,"operation_id":oid}

def undo_plan(db,oid):
    op=db.execute("SELECT kind,reversed_by,blocked FROM stock_operations WHERE id=?",(oid,)).fetchone()
    if not op or op[1] or op[2] or op[0]=="Storno": raise ValueError("Buchung kann nicht rückgängig gemacht werden.")
    grouped={}
    for mid,iid,lid,before,after,unit in db.execute("SELECT id,item_id,location_id,before_qty,after_qty,unit_snapshot FROM stock_movements WHERE operation_id=? ORDER BY id",(oid,)):
        if before is None or after is None: raise ValueError("Historische Buchung ohne sichere Bestandswerte.")
        key=iid,lid
        if key in grouped and grouped[key]["after"]!=before: raise ValueError("Unvollständige Buchungsgruppe.")
        first=grouped.get(key,{"before":before})
        grouped[key]=dict(first,item_id=iid,location_id=lid,after=after,last=mid,unit=unit)
    if not grouped: raise ValueError("Keine Bestandsbewegungen.")
    for (iid,lid),r in grouped.items():
        last=db.execute("SELECT MAX(id) FROM stock_movements WHERE item_id=? AND location_id=?",(iid,lid)).fetchone()[0]
        item=db.execute("SELECT name,unit FROM items WHERE id=?",(iid,)).fetchone()
        if not item or item[1]!=r["unit"] or last!=r["last"] or quantity(db,iid,lid)!=r["after"]:
            raise ValueError("Spätere Änderung am Artikel oder Lagerort. Bitte Inventurkorrektur verwenden.")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reservations'").fetchone():
            held=db.execute("SELECT COALESCE(SUM(quantity),0) FROM reservations WHERE item_id=? AND location_id=?",(iid,lid)).fetchone()[0]
            if r["before"]<held: raise ValueError("Storno würde reservierten Projektbestand unterschreiten.")
        r["name"]=item[0]
    paths=path_map(db)
    return [dict(r,full_path=paths.get(r["location_id"],"")) for r in grouped.values()]

def undo(db,oid,confirmed):
    if confirmed is not True: raise ValueError("Storno ausdrücklich bestätigen.")
    db.execute("BEGIN IMMEDIATE")
    rows=undo_plan(db,oid)
    reversal=operation(db,"Storno")
    for r in rows:
        set_stock(db,r["item_id"],r["location_id"],r["before"])
        record(db,reversal,r["item_id"],r["location_id"],r["after"],r["before"],"Storno der Buchung "+oid)
    db.execute("UPDATE stock_operations SET reversed_by=? WHERE id=?",(reversal,oid))
    return {"ok":True,"operation_id":reversal,"positions":len(rows)}

def history(db):
    paths=path_map(db)
    cur=db.execute("""SELECT sm.*,i.name item_name,i.unit,l.name location_name,op.kind,op.reversed_by,op.blocked
    FROM stock_movements sm JOIN items i ON i.id=sm.item_id JOIN locations l ON l.id=sm.location_id
    LEFT JOIN stock_operations op ON op.id=sm.operation_id ORDER BY sm.id DESC LIMIT 200""")
    cols=[x[0] for x in cur.description]; result=[]; decisions={}
    for r in cur:
        row=dict(zip(cols,r))
        row["full_path"]=paths.get(row["location_id"],"")
        row["can_undo"]=False
        if row["operation_id"] and not row["reversed_by"] and not row["blocked"] and row["kind"]!="Storno":
            oid=row["operation_id"]
            if oid not in decisions:
                try: undo_plan(db,oid);decisions[oid]=True
                except ValueError: decisions[oid]=False
            row["can_undo"]=decisions[oid]
        result.append(row)
    return result

def shopping(db):
    return [dict(item,reorder=round(item["min_stock"]-item["stock"],8)) for item in catalog(db) if item["min_stock"]>item["stock"]]

def duplicates(db):
    groups={}
    for item in catalog(db):
        for name in {norm(item["name"]),*(norm(x) for x in (item.get("aliases") or "").split(";"))} - {""}:
            groups.setdefault(("name",name),[]).append(item)
        if item.get("part_number"):
            groups.setdefault(("part",norm(item["manufacturer"]),norm(item["part_number"])),[]).append(item)
    pairs={}
    for group in groups.values():
        for i,a in enumerate(group):
            for b in group[i+1:]:
                key=tuple(sorted((a["id"],b["id"])))
                if key not in pairs:
                    pairs[key]=[{"id":x["id"],"name":x["name"],"manufacturer":x["manufacturer"],"model":x["model"],"unit":x["unit"],"stock":x["stock"]} for x in (a,b)]
                if len(pairs)>=100: return list(pairs.values())
    return list(pairs.values())

def merge_plan(db,source,target):
    if source==target: raise ValueError("Zwei unterschiedliche Artikel auswählen.")
    rows={r["id"]:r for r in catalog(db) if r["id"] in (source,target)}
    if len(rows)!=2: raise ValueError("Artikel nicht gefunden.")
    a,b=rows[source],rows[target]
    for table in ("loans","maintenance","project_materials","item_links","supplier_offers","price_history","imported_prices","purchase_lines","variants","remnants","enrichment_evidence"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            sql="SELECT 1 FROM "+table+" WHERE item_id=?"+(" OR related_id=?" if table=="item_links" else " OR source_id=?" if table=="remnants" else "")
            if db.execute(sql,(source,source) if table in ("item_links","remnants") else (source,)).fetchone(): raise ValueError("Quellartikel hat Werkzeug-/Projektverknüpfungen. Ziel auswählen oder Verknüpfung zuerst klären.")
    if norm(a["unit"])!=norm(b["unit"]) or a["item_type"]!=b["item_type"]: raise ValueError("Einheit und Artikeltyp müssen übereinstimmen.")
    for k in ("manufacturer_id","model","part_number","serial_number"):
        if a.get(k) and b.get(k) and norm(a[k])!=norm(b[k]): raise ValueError("Abweichende Identifikationsdaten: "+k+". Erst fachlich klären.")
    props=dict(b["properties"])
    for k,v in a["properties"].items():
        existing=next((x for x in props if norm(x)==norm(k)),None)
        if existing and norm(props[existing])!=norm(v): raise ValueError("Abweichende technische Eigenschaft: "+k)
        if not existing: props[k]=v
    props=properties(props)
    combined=aliases("; ".join(filter(None,[b["aliases"],a["aliases"],a["name"] if norm(a["name"])!=norm(b["name"]) else ""])))
    stock={}
    for item in (a,b):
        for p in item["locations"]:
            stock[p["location_id"]]=stock.get(p["location_id"],0)+p["quantity"]
    if any(not math.isfinite(v) or v<0 for v in stock.values()): raise ValueError("Ungültiger Bestand.")
    doc_ids=[list(r) for r in db.execute("SELECT id,item_id FROM item_documents WHERE item_id IN (?,?) ORDER BY id",(source,target))]
    latest=db.execute("SELECT COALESCE(MAX(id),0) FROM stock_movements WHERE item_id IN (?,?)",(source,target)).fetchone()[0]
    return {"source":a,"target":b,"stock":stock,"aliases":combined,"properties":props,"documents":doc_ids,"latest":latest}

def signature(plan):
    return hmac.new(KEY,json.dumps(plan,sort_keys=True,ensure_ascii=False,allow_nan=False).encode(),hashlib.sha256).hexdigest()

def merge_preview(db,source,target):
    plan=merge_plan(db,source,target)
    return dict(plan,approval=signature(plan))

def merge(db,source,target,approval,confirmed):
    if confirmed is not True: raise ValueError("Zusammenführung ausdrücklich bestätigen.")
    db.execute("BEGIN IMMEDIATE")
    plan=merge_plan(db,source,target)
    if not isinstance(approval,str) or not hmac.compare_digest(approval,signature(plan)): raise ValueError("Daten geändert. Neue Vorschau erforderlich.")
    a,b=plan["source"],plan["target"]
    # Preserve the original source metadata and disable undo of pre-merge groups.
    db.execute("INSERT INTO item_merges(source_id,target_id,snapshot) VALUES(?,?,?)",(source,target,json.dumps(plan,ensure_ascii=False)))
    db.execute("UPDATE stock_operations SET blocked=1 WHERE id IN (SELECT operation_id FROM stock_movements WHERE item_id IN (?,?))",(source,target))
    for lid,new in plan["stock"].items(): set_stock(db,target,lid,new)
    db.execute("DELETE FROM item_locations WHERE item_id=?",(source,))
    db.execute("UPDATE stock_movements SET item_name_snapshot=COALESCE(item_name_snapshot,?),item_id=? WHERE item_id=?",(a["name"],target,source))
    db.execute("UPDATE item_documents SET item_id=? WHERE item_id=?",(target,source))
    values=[b.get(k) or a.get(k) for k in ("manufacturer_id","supplier_id","category_id","model","part_number","serial_number","photo")]
    desc="\n".join(dict.fromkeys(filter(None,[b["description"],a["description"]])))
    db.execute("""UPDATE items SET manufacturer_id=?,supplier_id=?,category_id=?,model=?,part_number=?,serial_number=?,photo=?,
        description=?,min_stock=?,aliases=?,properties=? WHERE id=?""",(*values,desc,max(a["min_stock"],b["min_stock"]),plan["aliases"],json.dumps(plan["properties"],ensure_ascii=False),target))
    db.execute("DELETE FROM items WHERE id=?",(source,))
    return {"ok":True,"target_id":target,"stock":sum(plan["stock"].values())}
