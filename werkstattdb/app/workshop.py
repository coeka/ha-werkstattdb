"""Local tools, loans, maintenance, accessory links and project materials."""
import math
from datetime import date,timedelta
import stock_ops

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS loans(id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,
      location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,quantity REAL NOT NULL,unit TEXT NOT NULL,
      borrower TEXT NOT NULL,due_date TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,returned_at TEXT,return_location_id INTEGER REFERENCES locations(id));
    CREATE TABLE IF NOT EXISTS maintenance(id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,
      task TEXT NOT NULL,interval_days INTEGER NOT NULL,next_date TEXT NOT NULL,last_date TEXT);
    CREATE TABLE IF NOT EXISTS maintenance_log(id INTEGER PRIMARY KEY,maintenance_id INTEGER REFERENCES maintenance(id) ON DELETE RESTRICT,
      completed_date TEXT NOT NULL,notes TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS item_links(item_id INTEGER REFERENCES items(id) ON DELETE RESTRICT,related_id INTEGER REFERENCES items(id) ON DELETE RESTRICT,
      kind TEXT NOT NULL,PRIMARY KEY(item_id,related_id,kind));
    CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,name TEXT NOT NULL,description TEXT DEFAULT '',status TEXT NOT NULL DEFAULT 'offen',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS project_materials(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
      item_id INTEGER REFERENCES items(id) ON DELETE RESTRICT,name TEXT NOT NULL,unit TEXT NOT NULL,required REAL NOT NULL,
      unit_cost REAL NOT NULL DEFAULT 0,actual_cost REAL NOT NULL DEFAULT 0,used REAL NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS reservations(id INTEGER PRIMARY KEY,material_id INTEGER NOT NULL REFERENCES project_materials(id) ON DELETE RESTRICT,
      item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,quantity REAL NOT NULL,
      UNIQUE(material_id,location_id));
    CREATE INDEX IF NOT EXISTS reservation_stock ON reservations(item_id,location_id);
    CREATE TRIGGER IF NOT EXISTS reservation_stock_update BEFORE UPDATE OF quantity ON item_locations
      WHEN NEW.quantity+0.00000001 < COALESCE((SELECT SUM(quantity) FROM reservations WHERE item_id=OLD.item_id AND location_id=OLD.location_id),0)
      BEGIN SELECT RAISE(ABORT,'Bestand ist für ein Projekt reserviert. Reservierung zuerst freigeben.'); END;
    CREATE TRIGGER IF NOT EXISTS reservation_stock_delete BEFORE DELETE ON item_locations
      WHEN EXISTS(SELECT 1 FROM reservations WHERE item_id=OLD.item_id AND location_id=OLD.location_id AND quantity>0)
      BEGIN SELECT RAISE(ABORT,'Bestand ist für ein Projekt reserviert.'); END;
    """)

def txt(value,label,maximum=300,required=True):
    if not isinstance(value,str) or len(value)>maximum or (required and not value.strip()): raise ValueError(label+" ungültig.")
    return value.strip()

def numeric(value,positive=True):
    if type(value) not in (int,float) or not math.isfinite(value) or value<0 or (positive and value==0) or value>1e9: raise ValueError("Ungültige Menge oder Kosten.")
    return float(value)

def day(value):
    if not isinstance(value,str): raise ValueError("Datum erforderlich.")
    return date.fromisoformat(value).isoformat()

def fetch(db,sql,args=()):
    cur=db.execute(sql,args);cols=[x[0] for x in cur.description]
    return [dict(zip(cols,r)) for r in cur]

def item(db,iid):
    rows=fetch(db,"SELECT * FROM items WHERE id=?",(iid,))
    if not rows: raise ValueError("Artikel fehlt.")
    return rows[0]

def reserved(db,iid,lid=None):
    return db.execute("SELECT COALESCE(SUM(quantity),0) FROM reservations WHERE item_id=?"+(" AND location_id=?" if lid is not None else ""),(iid,lid) if lid is not None else (iid,)).fetchone()[0]

def movement(db,iid,lid,new,kind,reason):
    before=stock_ops.quantity(db,iid,lid)
    oid=stock_ops.operation(db,kind)
    stock_ops.set_stock(db,iid,lid,new)
    stock_ops.record(db,oid,iid,lid,before,new,reason)
    db.execute("UPDATE stock_operations SET blocked=1 WHERE id=?",(oid,))

def tool_list(db):
    return {
     "loans":fetch(db,"SELECT l.*,i.name FROM loans l JOIN items i ON i.id=l.item_id ORDER BY l.returned_at IS NOT NULL,l.id DESC LIMIT 300"),
     "maintenance":fetch(db,"SELECT m.*,i.name FROM maintenance m JOIN items i ON i.id=m.item_id ORDER BY m.next_date"),
     "maintenance_log":fetch(db,"SELECT l.*,m.task,i.name FROM maintenance_log l JOIN maintenance m ON m.id=l.maintenance_id JOIN items i ON i.id=m.item_id ORDER BY l.id DESC LIMIT 100"),
     "links":fetch(db,"SELECT k.*,a.name,b.name related_name FROM item_links k JOIN items a ON a.id=k.item_id JOIN items b ON b.id=k.related_id ORDER BY a.name"),
     "conditions":fetch(db,"SELECT id,name,condition FROM items WHERE condition IN ('Defekt','In Reparatur','Fehlt','Ausgemustert') ORDER BY name")
    }

def tool_action(db,action,d):
    if d.get("confirmed") is not True: raise ValueError("Aktion ausdrücklich bestätigen.")
    db.execute("BEGIN IMMEDIATE")
    if action=="lend":
        iid,lid=int(d["item_id"]),int(d["location_id"]);q=numeric(d["quantity"]);i=item(db,iid)
        if i["item_type"] not in ("Werkzeug","Elektrowerkzeug","Maschine"): raise ValueError("Nur Werkzeuge und Maschinen ausleihen.")
        if i["condition"] in ("Defekt","In Reparatur","Fehlt","Ausgemustert"): raise ValueError("Werkzeug nicht ausleihbar.")
        before=stock_ops.quantity(db,iid,lid)
        if before-reserved(db,iid,lid)<q: raise ValueError("Nicht ausreichend verfügbarer Bestand.")
        borrower=txt(d["borrower"],"Ausleiher",120);due=day(d["due_date"]) if d.get("due_date") else None
        movement(db,iid,lid,before-q,"Ausleihe","Ausleihe")
        db.execute("INSERT INTO loans(item_id,location_id,quantity,unit,borrower,due_date) VALUES(?,?,?,?,?,?)",(iid,lid,q,i["unit"],borrower,due))
    elif action=="return":
        loan=fetch(db,"SELECT * FROM loans WHERE id=? AND returned_at IS NULL",(int(d["id"]),))
        if not loan: raise ValueError("Ausleihe bereits beendet oder nicht vorhanden.")
        l=loan[0];i=item(db,l["item_id"]);lid=int(d.get("location_id") or l["location_id"])
        if i["unit"]!=l["unit"]: raise ValueError("Einheit seit Ausleihe verändert.")
        movement(db,l["item_id"],lid,stock_ops.quantity(db,l["item_id"],lid)+l["quantity"],"Rückgabe","Werkzeug-Rückgabe")
        db.execute("UPDATE loans SET returned_at=CURRENT_TIMESTAMP,return_location_id=? WHERE id=?",(lid,l["id"]))
    elif action=="condition":
        condition=d["condition"]
        if condition not in ("Gut","Neu","Gebraucht","Defekt","In Reparatur","Fehlt","Ausgemustert"): raise ValueError("Ungültiger Zustand.")
        item(db,int(d["item_id"]));db.execute("UPDATE items SET condition=? WHERE id=?",(condition,int(d["item_id"])))
    elif action=="maintenance":
        iid=int(d["item_id"]);item(db,iid);interval=int(d["interval_days"])
        if not 1<=interval<=36500: raise ValueError("Intervall 1–36500 Tage.")
        db.execute("INSERT INTO maintenance(item_id,task,interval_days,next_date) VALUES(?,?,?,?)",(iid,txt(d["task"],"Wartung"),interval,day(d["next_date"])))
    elif action=="complete":
        rows=fetch(db,"SELECT * FROM maintenance WHERE id=?",(int(d["id"]),))
        if not rows: raise ValueError("Wartung fehlt.")
        m=rows[0];when=date.fromisoformat(day(d["date"]))
        if when>date.today() or (m["last_date"] and when.isoformat()<=m["last_date"]): raise ValueError("Datum liegt in der Zukunft oder Wartung bereits erfasst.")
        next_due=(when+timedelta(days=m["interval_days"])).isoformat()
        db.execute("UPDATE maintenance SET last_date=?,next_date=? WHERE id=?",(when.isoformat(),next_due,m["id"]))
        db.execute("INSERT INTO maintenance_log(maintenance_id,completed_date,notes) VALUES(?,?,?)",(m["id"],when.isoformat(),txt(d.get("notes",""),"Notizen",500,False)))
    elif action=="link":
        iid,rid=int(d["item_id"]),int(d["related_id"]);kind=d["kind"]
        if iid==rid or kind not in ("Zubehör","Ersatzteil"): raise ValueError("Ungültige Zuordnung.")
        item(db,iid);item(db,rid);db.execute("INSERT OR IGNORE INTO item_links VALUES(?,?,?)",(iid,rid,kind))
    elif action=="unlink":
        db.execute("DELETE FROM item_links WHERE item_id=? AND related_id=? AND kind=?",(int(d["item_id"]),int(d["related_id"]),d["kind"]))
    else: raise ValueError("Unbekannte Werkzeugaktion.")
    return {"ok":True}

def project_list(db):
    projects=fetch(db,"SELECT * FROM projects ORDER BY id DESC")
    materials=fetch(db,"SELECT m.*,i.name current_name,i.unit current_unit FROM project_materials m LEFT JOIN items i ON i.id=m.item_id ORDER BY m.id")
    reservations=fetch(db,"SELECT * FROM reservations ORDER BY id")
    for p in projects:
        p["materials"]=[]
        for m in materials:
            if m["project_id"]!=p["id"]: continue
            m["reservations"]=[r for r in reservations if r["material_id"]==m["id"]]
            m["reserved"]=sum(r["quantity"] for r in m["reservations"])
            m["available"]=max(0,db.execute("SELECT COALESCE(SUM(quantity),0) FROM item_locations WHERE item_id=?",(m["item_id"],)).fetchone()[0]-reserved(db,m["item_id"])) if m["item_id"] else 0
            m["missing"]=max(0,m["required"]-m["used"]-m["reserved"]-m["available"])
            p["materials"].append(m)
        p["estimate"]=round(sum(m["required"]*m["unit_cost"] for m in p["materials"]),2)
        p["actual"]=round(sum(m["actual_cost"] for m in p["materials"]),2)
    return projects

def project_action(db,action,d):
    if d.get("confirmed") is not True: raise ValueError("Aktion ausdrücklich bestätigen.")
    db.execute("BEGIN IMMEDIATE")
    if action=="create":
        db.execute("INSERT INTO projects(name,description) VALUES(?,?)",(txt(d["name"],"Projektname"),txt(d.get("description",""),"Beschreibung",1000,False)))
    elif action=="status":
        pid=int(d["project_id"]);status=d["status"]
        if status not in ("offen","abgeschlossen","archiviert"): raise ValueError("Ungültiger Projektstatus.")
        if not db.execute("SELECT 1 FROM projects WHERE id=?",(pid,)).fetchone(): raise ValueError("Projekt fehlt.")
        if status!="offen" and db.execute("SELECT 1 FROM reservations r JOIN project_materials m ON m.id=r.material_id WHERE m.project_id=?",(pid,)).fetchone(): raise ValueError("Reservierungen zuerst freigeben oder verbrauchen.")
        db.execute("UPDATE projects SET status=? WHERE id=?",(status,pid))
    elif action=="material":
        pid=int(d["project_id"]);i=item(db,int(d["item_id"])) if d.get("item_id") else None
        if not db.execute("SELECT 1 FROM projects WHERE id=? AND status='offen'",(pid,)).fetchone(): raise ValueError("Offenes Projekt erforderlich.")
        if i and db.execute("SELECT 1 FROM project_materials WHERE project_id=? AND item_id=?",(pid,i["id"])).fetchone(): raise ValueError("Artikel bereits auf Materialliste.")
        db.execute("INSERT INTO project_materials(project_id,item_id,name,unit,required,unit_cost) VALUES(?,?,?,?,?,?)",(pid,i["id"] if i else None,i["name"] if i else txt(d["name"],"Materialname"),i["unit"] if i else txt(d["unit"],"Einheit",40),numeric(d["required"]),numeric(d.get("unit_cost",0),False)))
    else:
        rows=fetch(db,"SELECT m.*,p.status FROM project_materials m JOIN projects p ON p.id=m.project_id WHERE m.id=?",(int(d["material_id"]),))
        if not rows or rows[0]["status"]!="offen": raise ValueError("Offene Materialposition erforderlich.")
        m=rows[0];mid=m["id"];iid=m["item_id"]
        if action=="cost":
            db.execute("UPDATE project_materials SET actual_cost=?,unit_cost=? WHERE id=?",(numeric(d["actual_cost"],False),numeric(d.get("unit_cost",m["unit_cost"]),False),mid))
        elif action=="edit":
            required=numeric(d["required"])
            current=db.execute("SELECT COALESCE(SUM(quantity),0) FROM reservations WHERE material_id=?",(mid,)).fetchone()[0]
            if required<m["used"]+current: raise ValueError("Menge kleiner als verbraucht/reserviert.")
            db.execute("UPDATE project_materials SET required=? WHERE id=?",(required,mid))
        elif action=="assign":
            if iid: raise ValueError("Material bereits zugeordnet.")
            i=item(db,int(d["item_id"]))
            if i["unit"]!=m["unit"]: raise ValueError("Einheiten stimmen nicht überein.")
            if db.execute("SELECT 1 FROM project_materials WHERE project_id=? AND item_id=?",(m["project_id"],i["id"])).fetchone(): raise ValueError("Artikel bereits vorhanden.")
            db.execute("UPDATE project_materials SET item_id=? WHERE id=?",(i["id"],mid))
        elif action in ("reserve","release","consume"):
            if not iid or item(db,iid)["unit"]!=m["unit"]: raise ValueError("Passenden Artikel zuordnen.")
            lid=int(d["location_id"]);q=numeric(d["quantity"])
            current=db.execute("SELECT quantity FROM reservations WHERE material_id=? AND location_id=?",(mid,lid)).fetchone()
            held=current[0] if current else 0
            if action=="reserve":
                total=db.execute("SELECT COALESCE(SUM(quantity),0) FROM reservations WHERE material_id=?",(mid,)).fetchone()[0]
                if q>m["required"]-m["used"]-total or q>stock_ops.quantity(db,iid,lid)-reserved(db,iid,lid): raise ValueError("Menge über Bedarf oder frei verfügbarem Bestand.")
                db.execute("INSERT INTO reservations(material_id,item_id,location_id,quantity) VALUES(?,?,?,?) ON CONFLICT(material_id,location_id) DO UPDATE SET quantity=quantity+excluded.quantity",(mid,iid,lid,q))
            else:
                if q>held: raise ValueError("Menge über Reservierung.")
                if q==held: db.execute("DELETE FROM reservations WHERE material_id=? AND location_id=?",(mid,lid))
                else: db.execute("UPDATE reservations SET quantity=quantity-? WHERE material_id=? AND location_id=?",(q,mid,lid))
                if action=="consume":
                    movement(db,iid,lid,stock_ops.quantity(db,iid,lid)-q,"Projektverbrauch","Projektverbrauch #"+str(m["project_id"]))
                    db.execute("UPDATE project_materials SET used=used+? WHERE id=?",(q,mid))
        elif action=="remove":
            if m["used"] or db.execute("SELECT 1 FROM reservations WHERE material_id=?",(mid,)).fetchone(): raise ValueError("Verbrauch oder Reservierungen vorhanden.")
            db.execute("DELETE FROM project_materials WHERE id=?",(mid,))
        else: raise ValueError("Unbekannte Projektaktion.")
    return {"ok":True}
