"""Warehouse planning, procurement and statistics. All writes are explicit and transactional."""
import math
import hmac
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal, ROUND_CEILING
import stock_ops, catalog_search, workshop

fetch=workshop.fetch
number=workshop.numeric
txt=workshop.txt

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS location_capacity(location_id INTEGER PRIMARY KEY REFERENCES locations(id) ON DELETE CASCADE,
      positions INTEGER NOT NULL CHECK(positions>=0));
    CREATE TABLE IF NOT EXISTS variants(item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE RESTRICT,
      family TEXT NOT NULL, label TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS remnants(item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE RESTRICT,
      source_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,length_mm REAL NOT NULL,width_mm REAL,thickness_mm REAL);
    CREATE TABLE IF NOT EXISTS supplier_offers(id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,
      supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,sku TEXT NOT NULL DEFAULT '',
      pack_qty REAL NOT NULL,pack_price REAL NOT NULL,unit TEXT NOT NULL,changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(item_id,supplier_id));
    CREATE TABLE IF NOT EXISTS price_history(id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,
      supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,pack_qty REAL NOT NULL,pack_price REAL NOT NULL,
      unit TEXT NOT NULL,source TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS purchase_orders(id INTEGER PRIMARY KEY,supplier_id INTEGER REFERENCES suppliers(id) ON DELETE RESTRICT,
      reference TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'Entwurf',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS purchase_lines(id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL REFERENCES purchase_orders(id) ON DELETE RESTRICT,
      item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,quantity REAL NOT NULL,received REAL NOT NULL DEFAULT 0,
      unit TEXT NOT NULL,pack_qty REAL NOT NULL,pack_price REAL NOT NULL,UNIQUE(order_id,item_id));
    CREATE TABLE IF NOT EXISTS purchase_receipts(id INTEGER PRIMARY KEY,line_id INTEGER NOT NULL REFERENCES purchase_lines(id) ON DELETE RESTRICT,
      location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,quantity REAL NOT NULL,operation_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS purchase_documents(id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL REFERENCES purchase_orders(id) ON DELETE RESTRICT,
      name TEXT NOT NULL,stored_name TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS purchase_receipt_line ON purchase_receipts(line_id);
    CREATE INDEX IF NOT EXISTS price_history_item ON price_history(item_id,id);
    CREATE INDEX IF NOT EXISTS movement_date ON stock_movements(created_at);
    """)

def occupancy(db):
    paths=catalog_search.path_map(db)
    rows=fetch(db,"SELECT l.id,l.parent_id,l.name,c.positions capacity FROM locations l LEFT JOIN location_capacity c ON c.location_id=l.id")
    direct=defaultdict(set)
    for iid,lid in db.execute("SELECT item_id,location_id FROM item_locations WHERE quantity>0"):direct[lid].add(iid)
    by={r["id"]:r for r in rows}
    totals=defaultdict(int)
    for lid,items in direct.items():
        seen=set();current=lid
        while current in by and current not in seen:
            seen.add(current);totals[current]+=len(items);current=by[current]["parent_id"]
    for r in rows:
        r.update(full_path=paths[r["id"]],positions=len(direct[r["id"]]),subtree_positions=totals[r["id"]])
    return sorted(rows,key=lambda r:r["full_path"].casefold())

def suggestions(db,iid):
    i=workshop.item(db,iid);locations=occupancy(db)
    scores=defaultdict(int);similar=defaultdict(int)
    existing={r[0] for r in db.execute("SELECT location_id FROM item_locations WHERE item_id=? AND quantity>0",(iid,))}
    family=db.execute("SELECT family FROM variants WHERE item_id=?",(iid,)).fetchone()
    for r in fetch(db,"SELECT i.id,i.name,i.item_type,i.category_id,il.location_id,v.family FROM item_locations il JOIN items i ON i.id=il.item_id LEFT JOIN variants v ON v.item_id=i.id WHERE il.quantity>0"):
        if r["id"]==iid:continue
        points=(6 if family and r["family"]==family[0] else 0)+(3 if i["category_id"] and r["category_id"]==i["category_id"] else 0)+(1 if i["item_type"]==r["item_type"] else 0)
        if points:scores[r["location_id"]]+=points;similar[r["location_id"]]+=1
    result=[]
    for l in locations:
        lid=l["id"];score=scores[lid]+(100 if lid in existing else 0)
        full=l["capacity"] is not None and l["capacity"]>0 and l["positions"]>=l["capacity"]
        if score and (not full or lid in existing):result.append(dict(l,score=score,related=similar[lid],existing=lid in existing))
    return sorted(result,key=lambda r:(-r["score"],r["full_path"]))[:15]

def inventory_rows(db,lid):
    if not db.execute("SELECT 1 FROM locations WHERE id=?",(lid,)).fetchone():raise ValueError("Lagerort nicht gefunden.")
    return fetch(db,"SELECT i.id item_id,i.name,i.unit,il.quantity FROM item_locations il JOIN items i ON i.id=il.item_id WHERE il.location_id=? ORDER BY i.name",(lid,))

def batch_plan(db,d):
    kind=d.get("kind");rows=d.get("rows")
    if kind not in ("transfer","count") or not isinstance(rows,list) or not 1<=len(rows)<=250:raise ValueError("1–250 Positionen erforderlich.")
    src=int(d["location_id"]);dst=int(d["target_id"]) if kind=="transfer" else None
    if not db.execute("SELECT 1 FROM locations WHERE id=?",(src,)).fetchone() or (kind=="transfer" and (src==dst or not db.execute("SELECT 1 FROM locations WHERE id=?",(dst,)).fetchone())):raise ValueError("Lagerorte ungültig.")
    result=[];seen=set()
    for r in rows:
        iid=int(r["item_id"]);i=workshop.item(db,iid)
        if iid in seen:raise ValueError("Artikel doppelt.")
        seen.add(iid);q=number(r["quantity"],kind=="transfer");before=stock_ops.quantity(db,iid,src)
        after=before-q if kind=="transfer" else q
        if after<0 or after<workshop.reserved(db,iid,src):raise ValueError("Unzureichender freier Bestand: "+i["name"])
        row=dict(item_id=iid,name=i["name"],unit=i["unit"],before=before,after=after,quantity=q,latest=db.execute("SELECT COALESCE(MAX(id),0) FROM stock_movements WHERE item_id=? AND location_id=?",(iid,src)).fetchone()[0])
        if kind=="transfer":
            row["target_before"]=stock_ops.quantity(db,iid,dst);row["target_after"]=row["target_before"]+q
            row["target_latest"]=db.execute("SELECT COALESCE(MAX(id),0) FROM stock_movements WHERE item_id=? AND location_id=?",(iid,dst)).fetchone()[0]
            if not math.isfinite(row["target_after"]):raise ValueError("Zielbestand ungültig.")
        result.append(row)
    paths=catalog_search.path_map(db)
    return dict(kind=kind,location_id=src,target_id=dst,source_path=paths[src],target_path=paths.get(dst),rows=result)

def batch(db,d,commit=False):
    if commit:
        if d.get("confirmed") is not True:raise ValueError("Bitte ausdrücklich bestätigen.")
        db.execute("BEGIN IMMEDIATE")
    p=batch_plan(db,d);sig=stock_ops.signature(p)
    if not commit:return dict(p,approval=sig)
    if not isinstance(d.get("approval"),str) or not hmac.compare_digest(sig,d["approval"]):raise ValueError("Bestände geändert, neu prüfen.")
    if not any(r["before"]!=r["after"] for r in p["rows"]):raise ValueError("Keine Bestandsänderung.")
    oid=stock_ops.operation(db,"Sammelumbuchung" if p["kind"]=="transfer" else "Lagerortinventur")
    for r in p["rows"]:
        if r["before"]!=r["after"]:
            stock_ops.set_stock(db,r["item_id"],p["location_id"],r["after"]);stock_ops.record(db,oid,r["item_id"],p["location_id"],r["before"],r["after"],"Lagerverwaltung")
        if p["kind"]=="transfer":
            stock_ops.set_stock(db,r["item_id"],p["target_id"],r["target_after"]);stock_ops.record(db,oid,r["item_id"],p["target_id"],r["target_before"],r["target_after"],"Sammelumbuchung")
    return {"ok":True,"operation_id":oid}

def warehouse_action(db,action,d):
    if d.get("confirmed") is not True:raise ValueError("Aktion bestätigen.")
    db.execute("BEGIN IMMEDIATE")
    if action=="capacity":
        lid=int(d["location_id"]);cap=int(d["positions"])
        if not 0<=cap<=100000:raise ValueError("Kapazität 0–100000 Positionen.")
        db.execute("INSERT INTO location_capacity VALUES(?,?) ON CONFLICT(location_id) DO UPDATE SET positions=excluded.positions",(lid,cap))
    elif action=="variant":
        iid=int(d["item_id"]);workshop.item(db,iid)
        db.execute("INSERT INTO variants VALUES(?,?,?) ON CONFLICT(item_id) DO UPDATE SET family=excluded.family,label=excluded.label",(iid,txt(d["family"],"Artikelfamilie",100),txt(d["label"],"Variante",150)))
    elif action=="remnant":
        iid,lid,dst=int(d["item_id"]),int(d["location_id"]),int(d["target_id"]);i=workshop.item(db,iid)
        if i["item_type"] not in ("Material","Verbrauchsmaterial"):raise ValueError("Nur Material und Verbrauchsmaterial als Reststück.")
        q=number(d["source_quantity"]);length=number(d["length_mm"]);width=number(d["width_mm"]) if d.get("width_mm") else None;thick=number(d["thickness_mm"]) if d.get("thickness_mm") else None
        before=stock_ops.quantity(db,iid,lid)
        scale={"mm":1,"cm":10,"m":1000,"meter":1000}.get(i["unit"].casefold())
        if scale and length>q*scale+1e-8:raise ValueError("Restlänge größer als verbrauchte Ausgangslänge.")
        if q>before-workshop.reserved(db,iid,lid):raise ValueError("Nicht ausreichend frei verfügbar.")
        # Explicit consumption from source prevents duplicate stock; dimensions are measured by user.
        props={"Länge":f"{length:g} mm"}
        if width:props["Breite"]=f"{width:g} mm"
        if thick:props["Dicke"]=f"{thick:g} mm"
        import json
        name=txt(d.get("name") or f"{i['name']} – Reststück {length:g} mm","Reststückname",300)
        rid=db.execute("INSERT INTO items(name,item_type,manufacturer_id,category_id,unit,properties,description) VALUES(?,?,?,?,?,?,?)",(name,i["item_type"],i["manufacturer_id"],i["category_id"],"Stück",json.dumps(props,ensure_ascii=False),"Reststück aus "+i["name"])).lastrowid
        db.execute("INSERT INTO remnants VALUES(?,?,?,?,?)",(rid,iid,length,width,thick))
        oid=stock_ops.operation(db,"Reststück")
        stock_ops.set_stock(db,iid,lid,before-q);stock_ops.record(db,oid,iid,lid,before,before-q,"Reststück erstellt")
        stock_ops.set_stock(db,rid,dst,1);stock_ops.record(db,oid,rid,dst,0,1,"Reststück erstellt")
        db.execute("UPDATE stock_operations SET blocked=1 WHERE id=?",(oid,))
        return {"ok":True,"item_id":rid}
    else:raise ValueError("Unbekannte Lageraktion.")
    return {"ok":True}

def warehouse_view(db):
    return dict(locations=occupancy(db),variants=fetch(db,"SELECT v.*,i.name FROM variants v JOIN items i ON i.id=v.item_id ORDER BY family,label"),remnants=fetch(db,"SELECT r.*,i.name,s.name source_name,COALESCE((SELECT SUM(quantity) FROM item_locations WHERE item_id=i.id),0) stock FROM remnants r JOIN items i ON i.id=r.item_id JOIN items s ON s.id=r.source_id ORDER BY r.length_mm"))

def price(db,item_id,supplier,pack_qty,pack_price,unit,source):
    db.execute("INSERT INTO price_history(item_id,supplier_id,pack_qty,pack_price,unit,source) VALUES(?,?,?,?,?,?)",(item_id,supplier,pack_qty,pack_price,unit,source))

def purchasing(db):
    offers=fetch(db,"SELECT o.*,i.name,s.name supplier FROM supplier_offers o JOIN items i ON i.id=o.item_id JOIN suppliers s ON s.id=o.supplier_id ORDER BY i.name,s.name")
    orders=fetch(db,"SELECT o.*,s.name supplier FROM purchase_orders o LEFT JOIN suppliers s ON s.id=o.supplier_id ORDER BY o.id DESC")
    lines=fetch(db,"SELECT l.*,i.name FROM purchase_lines l JOIN items i ON i.id=l.item_id ORDER BY l.id")
    docs=fetch(db,"SELECT id,order_id,name,created_at FROM purchase_documents ORDER BY id DESC")
    receipts=fetch(db,"SELECT r.*,l.order_id,i.name FROM purchase_receipts r JOIN purchase_lines l ON l.id=r.line_id JOIN items i ON i.id=l.item_id ORDER BY r.id DESC")
    line_groups=defaultdict(list);doc_groups=defaultdict(list);receipt_groups=defaultdict(list);pending_by_item=defaultdict(float)
    for l in lines:line_groups[l["order_id"]].append(l)
    for x in docs:doc_groups[x["order_id"]].append(x)
    for r in receipts:receipt_groups[r["order_id"]].append(r)
    for o in orders:
        o["lines"]=line_groups[o["id"]];o["documents"]=doc_groups[o["id"]];o["receipts"]=receipt_groups[o["id"]]
        if o["status"] in ("Bestellt","Teilweise"):
            for l in o["lines"]:pending_by_item[l["item_id"]]+=l["quantity"]-l["received"]
        o["total"]=round(sum(l["quantity"]/l["pack_qty"]*l["pack_price"] for l in o["lines"]),2)
    shopping=[]
    by=defaultdict(list)
    for o in offers:by[o["item_id"]].append(o)
    for i in stock_ops.shopping(db):
        available=[o for o in by[i["id"]] if o["unit"]==i["unit"]]
        # Pending order quantities reduce procurement need, not stock.
        pending=pending_by_item[i["id"]]
        need=max(0,i["reorder"]-pending)
        if not need:continue
        def packages(o):return int((Decimal(str(need))/Decimal(str(o["pack_qty"]))).to_integral_value(rounding=ROUND_CEILING))
        best=min(available,key=lambda o:packages(o)*o["pack_price"]) if available else None
        shopping.append(dict(item_id=i["id"],name=i["name"],unit=i["unit"],need=need,pending=pending,supplier=best["supplier"] if best else i["supplier"],supplier_id=best["supplier_id"] if best else i["supplier_id"],offer_id=best["id"] if best else None,packages=packages(best) if best else None,order_quantity=packages(best)*best["pack_qty"] if best else need,estimated=round(packages(best)*best["pack_price"],2) if best else None))
    return dict(offers=offers,orders=orders,shopping=shopping,prices=fetch(db,"SELECT p.*,i.name,s.name supplier FROM price_history p JOIN items i ON i.id=p.item_id JOIN suppliers s ON s.id=p.supplier_id ORDER BY p.id DESC LIMIT 300"))

def buy_action(db,action,d):
    if d.get("confirmed") is not True:raise ValueError("Aktion bestätigen.")
    db.execute("BEGIN IMMEDIATE")
    if action=="offer":
        iid,sid=int(d["item_id"]),int(d["supplier_id"]);i=workshop.item(db,iid)
        pq,pp=number(d["pack_qty"]),number(d["pack_price"],False)
        db.execute("INSERT INTO supplier_offers(item_id,supplier_id,sku,pack_qty,pack_price,unit) VALUES(?,?,?,?,?,?) ON CONFLICT(item_id,supplier_id) DO UPDATE SET sku=excluded.sku,pack_qty=excluded.pack_qty,pack_price=excluded.pack_price,unit=excluded.unit,changed_at=CURRENT_TIMESTAMP",(iid,sid,txt(d.get("sku",""),"Artikelnummer",100,False),pq,pp,i["unit"]))
        price(db,iid,sid,pq,pp,i["unit"],"Angebot")
    elif action=="order":
        cur=db.execute("INSERT INTO purchase_orders(supplier_id,reference) VALUES(?,?)",(int(d["supplier_id"]),txt(d.get("reference",""),"Bestellnummer",150,False)));return {"ok":True,"id":cur.lastrowid}
    elif action=="line":
        oid=int(d["order_id"]);o=db.execute("SELECT supplier_id,status FROM purchase_orders WHERE id=?",(oid,)).fetchone()
        if not o or o[1]!="Entwurf":raise ValueError("Entwurfsbestellung erforderlich.")
        offer=fetch(db,"SELECT * FROM supplier_offers WHERE id=? AND supplier_id=?",(int(d["offer_id"]),o[0]))
        if not offer:raise ValueError("Angebot passt nicht zur Bestellung.")
        of=offer[0];packs=int(d["packages"])
        if packs!=d["packages"] or not 1<=packs<=1000000:raise ValueError("Ganze Verpackungseinheiten erforderlich.")
        if workshop.item(db,of["item_id"])["unit"]!=of["unit"]:raise ValueError("Einheit hat sich geändert.")
        qty=number(packs*of["pack_qty"])
        db.execute("INSERT INTO purchase_lines(order_id,item_id,quantity,unit,pack_qty,pack_price) VALUES(?,?,?,?,?,?)",(oid,of["item_id"],qty,of["unit"],of["pack_qty"],of["pack_price"]))
    elif action=="status":
        oid=int(d["order_id"]);r=db.execute("SELECT status FROM purchase_orders WHERE id=?",(oid,)).fetchone();status=d["status"]
        if not r or (r[0],status) not in (("Entwurf","Bestellt"),("Entwurf","Storniert"),("Bestellt","Storniert"),("Teilweise","Storniert")):raise ValueError("Ungültiger Bestellstatus.")
        if status=="Bestellt" and not db.execute("SELECT 1 FROM purchase_lines WHERE order_id=?",(oid,)).fetchone():raise ValueError("Bestellung ohne Positionen.")
        db.execute("UPDATE purchase_orders SET status=? WHERE id=?",(status,oid))
    elif action=="remove-line":
        lid=int(d["line_id"]);r=db.execute("SELECT o.status FROM purchase_lines l JOIN purchase_orders o ON o.id=l.order_id WHERE l.id=?",(lid,)).fetchone()
        if not r or r[0]!="Entwurf":raise ValueError("Nur Entwurfspositionen löschbar.")
        db.execute("DELETE FROM purchase_lines WHERE id=?",(lid,))
    elif action=="receive":
        rows=fetch(db,"SELECT l.*,o.status,o.supplier_id FROM purchase_lines l JOIN purchase_orders o ON o.id=l.order_id WHERE l.id=?",(int(d["line_id"]),))
        if not rows or rows[0]["status"] not in ("Bestellt","Teilweise"):raise ValueError("Bestellung nicht offen.")
        l=rows[0];q=number(d["quantity"]);lid=int(d["location_id"])
        if workshop.item(db,l["item_id"])["unit"]!=l["unit"]:raise ValueError("Einheit geändert.")
        if q>l["quantity"]-l["received"]+1e-8:raise ValueError("Menge überschreitet offenen Wareneingang.")
        if float(d["expected_received"])!=l["received"]:raise ValueError("Wareneingang inzwischen geändert. Neu laden.")
        q=min(q,l["quantity"]-l["received"])
        if q<=0:raise ValueError("Position vollständig erhalten.")
        new=l["received"]+q
        before=stock_ops.quantity(db,l["item_id"],lid);oid=stock_ops.operation(db,"Wareneingang")
        stock_ops.set_stock(db,l["item_id"],lid,before+q);stock_ops.record(db,oid,l["item_id"],lid,before,before+q,"Bestellung #"+str(l["order_id"]))
        db.execute("UPDATE stock_operations SET blocked=1 WHERE id=?",(oid,))
        db.execute("UPDATE purchase_lines SET received=? WHERE id=?",(new,l["id"]))
        db.execute("INSERT INTO purchase_receipts(line_id,location_id,quantity,operation_id) VALUES(?,?,?,?)",(l["id"],lid,q,oid))
        price(db,l["item_id"],l["supplier_id"],l["pack_qty"],l["pack_price"],l["unit"],"Wareneingang")
        pending=db.execute("SELECT 1 FROM purchase_lines WHERE order_id=? AND received<quantity-0.00000001",(l["order_id"],)).fetchone()
        db.execute("UPDATE purchase_orders SET status=? WHERE id=?",("Teilweise" if pending else "Erhalten",l["order_id"]))
    else:raise ValueError("Unbekannte Einkaufsaktion.")
    return {"ok":True}

def receipt_suggestions(db,text):
    if not isinstance(text,str) or len(text)>10000:raise ValueError("Text maximal 10000 Zeichen.")
    norm=catalog_search.norm(text);hits=[]
    for l in fetch(db,"SELECT l.*,i.name,i.part_number,o.reference FROM purchase_lines l JOIN purchase_orders o ON o.id=l.order_id JOIN items i ON i.id=l.item_id WHERE o.status IN ('Bestellt','Teilweise') AND l.received<l.quantity"):
        keys=[catalog_search.norm(x) for x in (l["name"],l["part_number"],l["reference"]) if x]
        if any(len(k)>=3 and k in norm for k in keys):hits.append(l)
    return hits

def statistics(db,days=90):
    if not 1<=days<=3650:raise ValueError("Zeitraum 1 bis 3650 Tage.")
    since=(date.today()-timedelta(days=days)).isoformat()
    items=catalog_search.catalog(db);latest={}
    for p in fetch(db,"SELECT * FROM price_history ORDER BY id DESC"):
        # A recorded purchase price takes priority over an offer; newest of each class.
        key=(p["item_id"],p["source"]=="Wareneingang")
        latest.setdefault(key,p)
    value=0;priced=0;unknown=0;units=defaultdict(float);types=defaultdict(int)
    for i in items:
        types[i["item_type"]]+=1;units[i["unit"]]+=i["stock"]
        if i["stock"]<=0:continue
        p=latest.get((i["id"],True)) or latest.get((i["id"],False))
        if p and p["unit"]==i["unit"] and p["pack_qty"]>0:
            value+=i["stock"]*p["pack_price"]/p["pack_qty"];priced+=1
        else:unknown+=1
    # Net outward movements excluding transfers, corrections, loans, restpieces and reversals;
    # general stock withdrawals need not mean actual material consumption.
    usage=fetch(db,"""SELECT COALESCE(m.unit_snapshot,i.unit) unit,SUM(-m.delta) quantity FROM stock_movements m
        JOIN stock_operations o ON o.id=m.operation_id JOIN items i ON i.id=m.item_id
        WHERE m.created_at>=? AND m.delta<0 AND o.reversed_by IS NULL
          AND o.kind IN ('Bestandsbuchung','Siri-Buchung','Sprachbuchung','Projektverbrauch') GROUP BY 1 ORDER BY 1""",(since,))
    top=fetch(db,"""SELECT i.id,i.name,COUNT(*) movements FROM stock_movements m JOIN items i ON i.id=m.item_id
        JOIN stock_operations o ON o.id=m.operation_id WHERE m.created_at>=? AND m.delta<0 AND o.reversed_by IS NULL AND o.kind IN ('Bestandsbuchung','Siri-Buchung','Sprachbuchung','Projektverbrauch','Ausleihe') GROUP BY i.id ORDER BY movements DESC,i.name LIMIT 15""",(since,))
    unused=fetch(db,"""SELECT i.id,i.name,i.unit,SUM(il.quantity) stock FROM items i JOIN item_locations il ON il.item_id=i.id WHERE il.quantity>0
        AND i.created_at<? AND NOT EXISTS(SELECT 1 FROM stock_movements m WHERE m.item_id=i.id AND m.created_at>=?) GROUP BY i.id ORDER BY i.name LIMIT 200""",(since,since))
    loans=fetch(db,"SELECT i.id,i.name,COUNT(*) loans FROM loans l JOIN items i ON i.id=l.item_id WHERE l.created_at>=? GROUP BY i.id ORDER BY loans DESC,i.name LIMIT 15",(since,))
    expenses=db.execute("SELECT COALESCE(SUM(r.quantity/l.pack_qty*l.pack_price),0) FROM purchase_receipts r JOIN purchase_lines l ON l.id=r.line_id WHERE r.created_at>=?",(since,)).fetchone()[0]
    return dict(days=days,since=since,articles=len(items),stock_value=round(value,2),priced_articles=priced,unpriced_articles=unknown,units=dict(units),types=dict(types),withdrawals=usage,top=top,unused=unused,loans=loans,purchase_cost=round(expenses,2))
