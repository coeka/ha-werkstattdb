"""Versioned, offline file exchange. Preview rolls back all simulated writes."""
import hashlib
import hmac
import json
import math
import re
import uuid
from datetime import datetime,timezone
import catalog_search as cs
import stock_ops as so
import workshop as w
import location_tree as lt

FORMAT='werkstattdb-changes-v1'
ITEM_KEY=re.compile(r'WDB-ITEM-[0-9a-f]{32}')
LOC_KEY=re.compile(r'WDB-LOC-[0-9a-f]{32}')
TYPES={'Werkzeug','Elektrowerkzeug','Verbrauchsmaterial','Material','Maschine','Sonstiges'}
FIELDS={'name','item_type','manufacturer','supplier','category','model','part_number','serial_number','description','aliases','properties','min_stock','condition'}
CREATE_FIELDS=FIELDS|{'unit'}

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sync_identity(singleton INTEGER PRIMARY KEY CHECK(singleton=1), dataset_id TEXT NOT NULL);
    INSERT OR IGNORE INTO sync_identity VALUES(1,lower(hex(randomblob(16))));
    CREATE TABLE IF NOT EXISTS sync_items(item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
        item_key TEXT UNIQUE NOT NULL, revision INTEGER NOT NULL DEFAULT 0);
    INSERT OR IGNORE INTO sync_items(item_id,item_key) SELECT id,'WDB-ITEM-'||lower(hex(randomblob(16))) FROM items;
    CREATE TABLE IF NOT EXISTS sync_locations(location_id INTEGER PRIMARY KEY REFERENCES locations(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL DEFAULT 0);
    INSERT OR IGNORE INTO sync_locations(location_id) SELECT id FROM locations;
    CREATE TABLE IF NOT EXISTS sync_used_keys(key TEXT PRIMARY KEY);
    INSERT OR IGNORE INTO sync_used_keys SELECT item_key FROM sync_items;
    INSERT OR IGNORE INTO sync_used_keys SELECT qr_token FROM locations WHERE qr_token IS NOT NULL AND qr_token<>'';
    CREATE TRIGGER IF NOT EXISTS sync_remember_item_key AFTER INSERT ON sync_items BEGIN
        INSERT INTO sync_used_keys VALUES(NEW.item_key); END;
    CREATE TRIGGER IF NOT EXISTS sync_remember_changed_item_key AFTER UPDATE OF item_key ON sync_items WHEN NEW.item_key<>OLD.item_key BEGIN
        INSERT INTO sync_used_keys VALUES(NEW.item_key); END;
    CREATE TRIGGER IF NOT EXISTS sync_remember_location_key AFTER INSERT ON locations WHEN NEW.qr_token IS NOT NULL AND NEW.qr_token<>'' BEGIN
        INSERT INTO sync_used_keys VALUES(NEW.qr_token); END;
    CREATE TRIGGER IF NOT EXISTS sync_remember_changed_location_key AFTER UPDATE OF qr_token ON locations WHEN NEW.qr_token IS NOT OLD.qr_token AND NEW.qr_token IS NOT NULL AND NEW.qr_token<>'' BEGIN
        INSERT INTO sync_used_keys VALUES(NEW.qr_token); END;
    CREATE TRIGGER IF NOT EXISTS sync_maker_update AFTER UPDATE OF name ON manufacturers BEGIN
        UPDATE sync_items SET revision=revision+1 WHERE item_id IN (SELECT id FROM items WHERE manufacturer_id=NEW.id); END;
    CREATE TRIGGER IF NOT EXISTS sync_supplier_update AFTER UPDATE OF name ON suppliers BEGIN
        UPDATE sync_items SET revision=revision+1 WHERE item_id IN (SELECT id FROM items WHERE supplier_id=NEW.id); END;
    CREATE TRIGGER IF NOT EXISTS sync_category_update AFTER UPDATE OF name ON categories BEGIN
        UPDATE sync_items SET revision=revision+1 WHERE item_id IN (SELECT id FROM items WHERE category_id=NEW.id); END;
    CREATE TRIGGER IF NOT EXISTS sync_item_insert AFTER INSERT ON items BEGIN
        INSERT INTO sync_items(item_id,item_key) VALUES(NEW.id,'WDB-ITEM-'||lower(hex(randomblob(16)))); END;
    CREATE TRIGGER IF NOT EXISTS sync_item_update AFTER UPDATE ON items BEGIN
        UPDATE sync_items SET revision=revision+1 WHERE item_id=NEW.id; END;
    CREATE TRIGGER IF NOT EXISTS sync_location_insert AFTER INSERT ON locations BEGIN
        INSERT INTO sync_locations(location_id) VALUES(NEW.id); END;
    CREATE TRIGGER IF NOT EXISTS sync_location_update AFTER UPDATE ON locations BEGIN
        UPDATE sync_locations SET revision=revision+1 WHERE location_id=NEW.id; END;
    CREATE TABLE IF NOT EXISTS sync_batches(batch_id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL,
        event_count INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS sync_events(event_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES sync_batches(batch_id),
        digest TEXT NOT NULL, kind TEXT NOT NULL, operation_id TEXT, occurred_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS sync_events_batch ON sync_events(batch_id);
    """)

def sha(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()

def dataset(db):return db.execute('SELECT dataset_id FROM sync_identity WHERE singleton=1').fetchone()[0]

def history(db):
    return w.fetch(db,'SELECT batch_id,event_count,created_at FROM sync_batches ORDER BY rowid DESC LIMIT 100')

def export(db):
    keys={r[0]:(r[1],r[2]) for r in db.execute('SELECT item_id,item_key,revision FROM sync_items')}
    locs={r['id']:r for r in w.fetch(db,'SELECT l.id,l.name,l.parent_id,l.qr_token,s.revision FROM locations l JOIN sync_locations s ON l.id=s.location_id')}
    paths=cs.path_map(db)
    articles=[]
    for i in cs.catalog(db):
        key,revision=keys[i['id']]
        articles.append(dict(item_key=key,revision=revision,unit=i['unit'],**{k:i.get(k) for k in sorted(FIELDS)}))
    locations=[dict(location_key=l['qr_token'],name=l['name'],parent_key=locs[l['parent_id']]['qr_token'] if l['parent_id'] else None,revision=l['revision'],path=paths[l['id']]) for l in locs.values()]
    stocks=[]
    for row in w.fetch(db,"""WITH pairs AS (SELECT item_id,location_id FROM item_locations UNION SELECT item_id,location_id FROM stock_movements),
        latest AS (SELECT item_id,location_id,MAX(id) revision FROM stock_movements GROUP BY item_id,location_id),
        holds AS (SELECT item_id,location_id,SUM(quantity) reserved FROM reservations GROUP BY item_id,location_id)
        SELECT p.item_id,p.location_id,COALESCE(il.quantity,0) quantity,COALESCE(m.revision,0) revision,COALESCE(h.reserved,0) reserved
        FROM pairs p LEFT JOIN item_locations il USING(item_id,location_id) LEFT JOIN latest m USING(item_id,location_id) LEFT JOIN holds h USING(item_id,location_id)"""):
        if row['item_id'] in keys and row['location_id'] in locs:
            stocks.append(dict(item_key=keys[row['item_id']][0],location_key=locs[row['location_id']]['qr_token'],quantity=row['quantity'],revision=row['revision'],reserved=row['reserved']))
    price_rows=w.fetch(db,'''SELECT item_id,kind,unit,pack_qty,pack_price,supplier,price_date,source FROM imported_prices ORDER BY id''') if db.execute("SELECT 1 FROM sqlite_master WHERE name='imported_prices'").fetchone() else []
    price_records=[dict({k:v for k,v in r.items() if k!='item_id'},item_key=keys[r['item_id']][0]) for r in price_rows if r['item_id'] in keys]
    last=history(db)
    if last:last[0]['event_ids']=[r[0] for r in db.execute('SELECT event_id FROM sync_events WHERE batch_id=? ORDER BY rowid',(last[0]['batch_id'],))]
    return dict(format='werkstattdb-sync-snapshot-v1',dataset_id=dataset(db),exported_at=datetime.now(timezone.utc).isoformat(),
        last_import=last[0] if last else None,articles=articles,locations=locations,stocks=stocks,price_records=price_records,
        change_schema={
            'file':{'format':FORMAT,'dataset_id':'aus diesem Export','batch_id':'neue UUID v4','events':'Liste in zeitlicher Reihenfolge'},
            'all_events':{'event_id':'dauerhafte UUID v4 je realem Ereignis','kind':'einer der folgenden Typen','occurred_at':'optional: tatsächlicher Zeitpunkt ISO 8601 mit Zeitzone, z. B. 2026-12-21T14:30:00+01:00'},
            'stock':{'item_key':'Artikelkennung','location_key':'Lagerortkennung','expected_quantity':'Menge unmittelbar vor Bewegung','expected_revision':'Revision aus Export','delta':'positiv Zugang, negativ Entnahme','unit':'Artikeleinheit','reason':'optional'},
            'transfer':{'item_key':'Artikelkennung','from_key':'Quelllagerortkennung','to_key':'Ziellagerortkennung','from_expected_quantity':'Menge vorher','from_expected_revision':'Revision aus Export','to_expected_quantity':'Menge vorher','to_expected_revision':'Revision aus Export','quantity':'positive Menge','unit':'Artikeleinheit','reason':'optional'},
            'location_create':{'location_key':'WDB-LOC- plus neue 32 kleine UUID-Hexzeichen','name':'Name','parent_key':'Schlüssel Oberort oder null'},
            'location_update':{'location_key':'vorhandener Schlüssel','expected_revision':'Revision aus Export oder nach vorherigem Update +1','name':'neuer oder bisheriger Name','parent_key':'neuer oder bisheriger Oberort, null falls Wurzel'},
            'item_create':{'item_key':'WDB-ITEM- plus neue 32 kleine UUID-Hexzeichen','data':{'name':'Name','unit':'Einheit','item_type':'Artikeltyp'}},
            'item_update':{'item_key':'vorhandener Schlüssel','expected_revision':'Revision aus Export oder nach vorherigem Update +1','data':'nur ausdrücklich geänderte Felder: '+', '.join(sorted(FIELDS))}
        },
        instructions='Änderungen ausschließlich als werkstattdb-changes-v1 importieren. Stabile item_key/location_key unverändert nutzen. Keine absoluten Erstinventurbestände als neue Zugänge interpretieren. Jedes reale Ereignis erhält eine UUID v4, die bei erneuter Dateierstellung/Korrektur erhalten bleibt. Keine bereits importierten Ereignisse erneut senden. Neue Artikel/Lagerorte zuerst als create erfassen (Revision 0), danach Bewegungen. Stock-Revision ist der letzte Bewegungsdatensatz. Fehlende Paarung bedeutet Menge 0, Revision 0. Bei mehreren Bewegungen am selben Paar innerhalb einer Datei dieselbe Ausgangsrevision und jeweils fortgeschriebene erwartete Menge verwenden. Neue Schlüssel: WDB-ITEM- bzw. WDB-LOC- plus 32 kleine UUID-Hexzeichen. Formatbeschreibung in docs/SYNC-EXCHANGE.md.')

def require_keys(obj,required,optional=()):
    if 'event_id' in required:optional=tuple(optional)+('occurred_at',)
    if not isinstance(obj,dict) or not set(required)<=set(obj) or not set(obj)<=set(required)|set(optional):raise ValueError('Unbekannte oder fehlende Felder: '+str(sorted(set(obj) if isinstance(obj,dict) else []))[:200])

def uid(v):
    if not isinstance(v,str):raise ValueError('UUID erforderlich.')
    try:x=uuid.UUID(v)
    except ValueError:raise ValueError('Ungültige UUID.')
    if str(x)!=v or x.version!=4:raise ValueError('UUID v4 in kanonischer Form erforderlich.')
    return v

def occurred(value):
    if value is None:return None
    if not isinstance(value,str) or len(value)>40:raise ValueError('Zeitpunkt als ISO-8601 mit Zeitzone erforderlich.')
    try:d=datetime.fromisoformat(value)
    except ValueError:raise ValueError('Ungültiger Ereigniszeitpunkt.')
    if d.tzinfo is None or d.utcoffset() is None:raise ValueError('Zeitpunkt muss Zeitzone enthalten.')
    return d.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')

def key(v,pattern):
    if not isinstance(v,str) or not pattern.fullmatch(v):raise ValueError('Ungültiger stabiler Schlüssel.')
    return v

def item(db,k):
    key(k,ITEM_KEY)
    r=db.execute('SELECT i.id,s.revision,i.name,i.unit FROM sync_items s JOIN items i ON i.id=s.item_id WHERE s.item_key=?',(k,)).fetchone()
    if not r:raise ValueError('Artikel-Schlüssel fehlt: '+k)
    return dict(zip(('id','revision','name','unit'),r))

def location(db,k):
    if not isinstance(k,str) or not k or len(k)>150:raise ValueError('Lagerortkennung erforderlich.')
    r=db.execute('SELECT l.id,s.revision,l.name,p.qr_token FROM locations l JOIN sync_locations s ON s.location_id=l.id LEFT JOIN locations p ON p.id=l.parent_id WHERE l.qr_token=?',(k,)).fetchone()
    if not r:raise ValueError('Lagerort-Schlüssel fehlt: '+k)
    return dict(zip(('id','revision','name','parent_key'),r))

def parent(db,k):return None if k is None else location(db,k)['id']

def revision(actual,expected):
    if type(expected) is not int or expected<0 or actual!=expected:raise ValueError('Revision geändert. Aktuellen Stand exportieren und Konflikt prüfen.')

def fields(raw,create=False):
    if not isinstance(raw,dict) or not raw or not set(raw)<= (CREATE_FIELDS if create else FIELDS):raise ValueError('Ungültige Artikel-Stammdaten.')
    out={}
    for k,v in raw.items():
        if k=='properties':out[k]=cs.properties(v)
        elif k=='aliases':out[k]=cs.aliases(v)
        elif k=='min_stock':out[k]=w.numeric(v,False)
        elif k=='item_type':
            if v not in TYPES:raise ValueError('Unbekannter Artikeltyp.')
            out[k]=v
        else:out[k]=w.txt(v,k,4000 if k=='description' else 250,k in ('name','unit','condition'))
    if create and not {'name','unit','item_type'}<=set(out):raise ValueError('Name, Einheit und Artikeltyp erforderlich.')
    return out

def catalogue_id(db,table,name):
    if not name:return None
    existing=[r[0] for r in db.execute('SELECT id,name FROM '+table) if cs.norm(r[1])==cs.norm(name)]
    if len(existing)>1:raise ValueError('Mehrdeutige Stammdaten: '+name)
    if existing:return existing[0]
    return db.execute('INSERT INTO '+table+'(name) VALUES(?)',(name,)).lastrowid

def db_fields(db,values):
    result={}
    for k,v in values.items():
        if k in ('manufacturer','supplier','category'):
            result[k+'_id']=catalogue_id(db,{'manufacturer':'manufacturers','supplier':'suppliers','category':'categories'}[k],v)
        elif k=='properties':result[k]=json.dumps(v,ensure_ascii=False)
        else:result[k]=v
    return result

def pair(db,i,l,expected,expected_rev,baselines):
    pair=(i['id'],l['id'])
    if pair not in baselines:
        baselines[pair]=db.execute('SELECT COALESCE(MAX(id),0) FROM stock_movements WHERE item_id=? AND location_id=?',pair).fetchone()[0]
    revision(baselines[pair],expected_rev)
    if type(expected) not in (int,float) or not math.isfinite(expected) or expected<0:raise ValueError('Erwarteter Bestand ungültig.')
    before=so.quantity(db,*pair)
    if not math.isclose(before,expected,rel_tol=0,abs_tol=1e-8):raise ValueError('Bestandskonflikt: '+i['name']+' / '+l['name']+'; erwartet '+str(expected)+', aktuell '+str(before))
    return before

def adjust(db,i,l,before,after,oid,reason):
    if after==before or not math.isfinite(after) or not 0<=after<=1e9 or after<w.reserved(db,i['id'],l['id']):raise ValueError('Bestand oder freier Bestand reicht nicht: '+i['name'])
    so.set_stock(db,i['id'],l['id'],after)
    so.record(db,oid,i['id'],l['id'],before,after,reason)

def execute(db,data):
    require_keys(data,('format','dataset_id','batch_id','events'))
    if data['format']!=FORMAT or data['dataset_id']!=dataset(db):raise ValueError('Falsches Dateiformat oder andere WerkstattDB.')
    batch=uid(data['batch_id']);events=data['events']
    if not isinstance(events,list) or not 1<=len(events)<=250:raise ValueError('1–250 Ereignisse erforderlich.')
    if len(json.dumps(data,ensure_ascii=False).encode())>1_000_000:raise ValueError('Änderungsdatei maximal 1 MB.')
    digest=sha([{k:v for k,v in e.items() if k!='event_id'} if isinstance(e,dict) else e for e in events])
    if db.execute('SELECT 1 FROM sync_batches WHERE batch_id=? OR digest=?',(batch,digest)).fetchone():raise ValueError('Diese Änderungsdatei wurde bereits importiert.')
    db.execute('INSERT INTO sync_batches(batch_id,digest,event_count) VALUES(?,?,?)',(batch,digest,len(events)))
    rows=[];baselines={}
    for ev in events:
        if not isinstance(ev,dict):raise ValueError('Ereignis muss ein Objekt sein.')
        event_id=uid(ev['event_id']);kind=ev['kind']
        if db.execute('SELECT 1 FROM sync_events WHERE event_id=?',(event_id,)).fetchone():raise ValueError('Ereignis bereits importiert: '+event_id)
        oid=None;at=occurred(ev.get('occurred_at'));row=dict(event_id=event_id,kind=kind,occurred_at=at)
        base=('event_id','kind')
        if kind=='location_create':
            require_keys(ev,base+('location_key','name','parent_key'))
            k=key(ev['location_key'],LOC_KEY);name=w.txt(ev['name'],'Lagerort',150);pid=parent(db,ev['parent_key'])
            if db.execute('SELECT 1 FROM locations WHERE qr_token=?',(k,)).fetchone():raise ValueError('Lagerortkennung existiert bereits.')
            lt.validate_parent(db,-1,pid,name)
            lid=db.execute('INSERT INTO locations(name,parent_id,qr_token) VALUES(?,?,?)',(name,pid,k)).lastrowid
            row.update(location_key=k,path=cs.path_map(db)[lid],name=name)
        elif kind=='location_update':
            require_keys(ev,base+('location_key','expected_revision','name','parent_key'))
            l=location(db,ev['location_key']);revision(l['revision'],ev['expected_revision']);name=w.txt(ev['name'],'Lagerort',150);pid=parent(db,ev['parent_key'])
            old=cs.path_map(db)[l['id']]
            if name==l['name'] and ev['parent_key']==l['parent_key']:raise ValueError('Keine Lagerortänderung.')
            lt.validate_parent(db,l['id'],pid,name);db.execute('UPDATE locations SET name=?,parent_id=? WHERE id=?',(name,pid,l['id']))
            row.update(location_key=ev['location_key'],before=old,after=cs.path_map(db)[l['id']])
        elif kind=='item_create':
            require_keys(ev,base+('item_key','data'))
            k=key(ev['item_key'],ITEM_KEY);values=fields(ev['data'],True)
            if db.execute('SELECT 1 FROM sync_items WHERE item_key=?',(k,)).fetchone():raise ValueError('Artikelkennung existiert bereits.')
            # Conservatively require explicit matching instead of silently creating another same-name article.
            if any(cs.norm(r[0])==cs.norm(values['name']) for r in db.execute('SELECT name FROM items')):raise ValueError('Gleichnamiger Artikel vorhanden. Existierenden Schlüssel verwenden.')
            d=db_fields(db,values);cols=list(d);iid=db.execute('INSERT INTO items('+','.join(cols)+') VALUES('+','.join('?' for _ in cols)+')',tuple(d.values())).lastrowid
            db.execute('UPDATE sync_items SET item_key=? WHERE item_id=?',(k,iid));row.update(item_key=k,after=values)
        elif kind=='item_update':
            require_keys(ev,base+('item_key','expected_revision','data'))
            i=item(db,ev['item_key']);revision(i['revision'],ev['expected_revision']);values=fields(ev['data']);old=next(x for x in cs.catalog(db) if x['id']==i['id'])
            before={k:old.get(k) for k in values}
            if all(before[k]==v for k,v in values.items()):raise ValueError('Keine Stammdatenänderung.')
            d=db_fields(db,values);db.execute('UPDATE items SET '+','.join(k+'=?' for k in d)+' WHERE id=?',(*d.values(),i['id']))
            row.update(item_key=ev['item_key'],name=i['name'],before=before,after=values)
        elif kind in ('stock','transfer'):
            if kind=='stock':require_keys(ev,base+('item_key','location_key','expected_quantity','expected_revision','delta','unit'),('reason',))
            else:require_keys(ev,base+('item_key','from_key','to_key','from_expected_quantity','from_expected_revision','to_expected_quantity','to_expected_revision','quantity','unit'),('reason',))
            i=item(db,ev['item_key'])
            if ev['unit']!=i['unit']:raise ValueError('Artikeleinheit geändert oder unklar.')
            reason=w.txt(ev.get('reason','ChatGPT-Änderungsimport'),'Grund',300,False)
            paths=cs.path_map(db)
            if kind=='stock':
                l=location(db,ev['location_key']);delta=ev['delta']
                if type(delta) not in (int,float) or not math.isfinite(delta) or delta==0 or abs(delta)>1e9:raise ValueError('Ungültige Bestandsbewegung.')
                before=pair(db,i,l,ev['expected_quantity'],ev['expected_revision'],baselines);after=before+delta
                oid=so.operation(db,'Bestandsbuchung');adjust(db,i,l,before,after,oid,reason)
                row.update(name=i['name'],unit=i['unit'],path=paths[l['id']],before=before,after=after,delta=delta)
            else:
                src=location(db,ev['from_key']);dst=location(db,ev['to_key']);q=w.numeric(ev['quantity'])
                if src['id']==dst['id']:raise ValueError('Ziel und Quelle sind gleich.')
                a=pair(db,i,src,ev['from_expected_quantity'],ev['from_expected_revision'],baselines)
                b=pair(db,i,dst,ev['to_expected_quantity'],ev['to_expected_revision'],baselines)
                oid=so.operation(db,'Umbuchung');adjust(db,i,src,a,a-q,oid,reason);adjust(db,i,dst,b,b+q,oid,reason)
                row.update(name=i['name'],unit=i['unit'],source=paths[src['id']],target=paths[dst['id']],before=[a,b],after=[a-q,b+q],quantity=q)
        else:raise ValueError('Unbekannter Ereignistyp: '+str(kind))
        if oid and at:db.execute('UPDATE stock_movements SET created_at=? WHERE operation_id=?',(at,oid))
        db.execute('INSERT INTO sync_events(event_id,batch_id,digest,kind,operation_id,occurred_at) VALUES(?,?,?,?,?,?)',(event_id,batch,sha(ev),kind,oid,at))
        rows.append(row)
    return dict(batch_id=batch,dataset_id=dataset(db),digest=digest,events=rows)

def review(db,data,commit=False,approval=None,confirmed=False):
    if commit and confirmed is not True:raise ValueError('Änderungsimport ausdrücklich bestätigen.')
    db.execute('BEGIN IMMEDIATE')
    try:
        p=execute(db,data);sig=so.signature(p)
        if not commit:
            db.rollback()
            return dict(p,approval=sig)
        if not isinstance(approval,str) or not hmac.compare_digest(sig,approval):raise ValueError('Vorschau veraltet. Erneut prüfen.')
        db.commit()
        return dict(ok=True,batch_id=p['batch_id'],count=len(p['events']))
    except BaseException:
        db.rollback()
        raise
