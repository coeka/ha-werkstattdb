"""Reviewed historical purchase/estimate import, independent of stock movements."""
import hashlib
import hmac
import json
import math
import uuid
from datetime import date
import catalog_search as cs
import stock_ops as so

PRICE_FIELDS={'preise','preis','einkaufspreis','schaetzwert','lieferant','kaufdatum'}
KINDS={'einkauf','schaetzung','angebot'}
FORMAT='werkstattdb-preise-v1'

def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS imported_prices(
      id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE RESTRICT,
      kind TEXT NOT NULL CHECK(kind IN ('einkauf','schaetzung','angebot')),
      unit TEXT NOT NULL,pack_qty REAL NOT NULL CHECK(pack_qty>0),pack_price REAL NOT NULL CHECK(pack_price>=0),
      supplier TEXT NOT NULL DEFAULT '',price_date TEXT,source TEXT NOT NULL,
      fingerprint TEXT UNIQUE NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS imported_prices_item ON imported_prices(item_id,id);
    CREATE TABLE IF NOT EXISTS price_imports(import_id TEXT PRIMARY KEY,fingerprint TEXT UNIQUE NOT NULL,
        records INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)

def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def txt(v,label,n=250):
    if not isinstance(v,str) or len(v)>n:raise ValueError(label+' ungültig.')
    return v.strip()

def numeric(v,label,positive=False):
    if type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1e9 or (positive and v==0):raise ValueError(label+' ungültig.')
    return float(v)

def price_date(v):
    if v in (None,''):return None
    if not isinstance(v,str) or len(v)!=10:raise ValueError('Datum als JJJJ-MM-TT erforderlich.')
    try:return date.fromisoformat(v).isoformat()
    except ValueError:raise ValueError('Ungültiges Kauf-/Preisdatum.')

def normalize_price(p):
    if not isinstance(p,dict) or not {'art','packungspreis','packungsmenge'}<=set(p) or not set(p)<={'art','packungspreis','packungsmenge','lieferant','datum','quelle','waehrung'}:
        raise ValueError('Preis: art, packungspreis und packungsmenge erforderlich.')
    if p['art'] not in KINDS:raise ValueError('Preisart: einkauf, schaetzung oder angebot.')
    if p.get('waehrung','EUR')!='EUR':raise ValueError('Nur EUR importieren; keine automatische Währungsumrechnung.')
    q=numeric(p['packungsmenge'],'Packungsmenge',True);v=numeric(p['packungspreis'],'Packungspreis')
    if q<1e-9 or v/q>1e9:raise ValueError('Ungültiger Preis pro Artikeleinheit.')
    return dict(kind=p['art'],pack_qty=q,pack_price=v,supplier=txt(p.get('lieferant') or '','Lieferant'),price_date=price_date(p.get('datum')),source=txt(p.get('quelle') or 'Preisimport','Quelle',500) or 'Preisimport')

def normalize_article(a):
    # Old generic "preis" has unknown provenance. Never treat it as a paid purchase.
    if 'preise' in a:
        if set(a)&(PRICE_FIELDS-{'preise'}):raise ValueError('Entweder preise-Liste oder einfache Preisfelder angeben.')
        raw=a['preise']
        if not isinstance(raw,list) or not 1<=len(raw)<=30:raise ValueError('1–30 Preise je Artikel erforderlich.')
    else:
        raw=[]
        if a.get('kaufdatum') and a.get('einkaufspreis') is None:raise ValueError('Kaufdatum nur bei ausdrücklich angegebenem Einkaufspreis.')
        for k,kind in (('preis','schaetzung'),('einkaufspreis','einkauf'),('schaetzwert','schaetzung')):
            if k in a and a[k] is not None:
                raw.append(dict(art=kind,packungspreis=a[k],packungsmenge=1,lieferant=a.get('lieferant') or '',datum=a.get('kaufdatum') if kind=='einkauf' else None))
        if not raw and (a.get('lieferant') or a.get('kaufdatum')):raise ValueError('Lieferant/Kaufdatum nur zusammen mit einem Preis angeben.')
    unique={}
    for p in raw:
        v=normalize_price(p);unique[digest(v)]=v
    return list(unique.values())

def fingerprint(iid,unit,p):
    return digest([iid,unit,p])

def price_rows(db,articles):
    # Repeated article at multiple locations must not produce repeated prices.
    rows=[];seen=set()
    for iid,name,unit,prices in articles:
        for p in prices:
            fp=fingerprint(iid,unit,p)
            if fp in seen:continue
            seen.add(fp)
            existing=False;latest=None
            if type(iid) is int:
                existing=db.execute('SELECT 1 FROM imported_prices WHERE fingerprint=?',(fp,)).fetchone() is not None
                latest=db.execute('SELECT MAX(id) FROM imported_prices WHERE item_id=?',(iid,)).fetchone()[0]
            rows.append(dict(item_id=iid,name=name,unit=unit,price=p,already_exists=existing,last_price_id=latest))
    if len(rows)>1500:raise ValueError('Maximal 1500 unterschiedliche Preisangaben pro Datei.')
    return rows

def save_rows(db,rows,resolve=lambda x:x):
    count=0
    for r in rows:
        iid=resolve(r['item_id']);p=r['price']
        fp=fingerprint(iid,r['unit'],p)
        count+=db.execute('''INSERT INTO imported_prices(item_id,kind,unit,pack_qty,pack_price,supplier,price_date,source,fingerprint)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING''',(iid,p['kind'],r['unit'],p['pack_qty'],p['pack_price'],p['supplier'],p['price_date'],p['source'],fp)).rowcount
    return count

def plan(db,data):
    if not isinstance(data,dict) or set(data)!={'format','import_id','artikel'} or data['format']!=FORMAT:raise ValueError('Format werkstattdb-preise-v1 erforderlich.')
    try:bid=str(uuid.UUID(data['import_id']))
    except (ValueError,TypeError,AttributeError):raise ValueError('Import-ID muss UUID sein.')
    articles=data['artikel']
    if not isinstance(articles,list) or not 1<=len(articles)<=250:raise ValueError('1–250 Artikel erforderlich.')
    if len(json.dumps(data,ensure_ascii=False).encode())>1_000_000:raise ValueError('Preisdatei maximal 1 MB.')
    items=cs.catalog(db);rows=[]
    identities={'name':'name','hersteller':'manufacturer','modell':'model','artikelnummer':'part_number','seriennummer':'serial_number','einheit':'unit'}
    # sync tables exist in WerkstattDB >=1.2.1
    keys={r[0]:r[1] for r in db.execute('SELECT item_key,item_id FROM sync_items')} if db.execute("SELECT 1 FROM sqlite_master WHERE name='sync_items'").fetchone() else {}
    for a in articles:
        if not isinstance(a,dict) or not set(a)<=set(identities)|PRICE_FIELDS|{'item_key'} or not {'name','einheit'}<=set(a):raise ValueError('Artikelname und Einheit sind erforderlich; keine Bestandsfelder erlaubt.')
        match=[]
        for k in identities:
            if k in a:txt(a[k] or '',k,500)
        if not cs.norm(a['name']) or not cs.norm(a['einheit']):raise ValueError('Artikelname und Einheit fehlen.')
        if 'item_key' in a:
            if not isinstance(a['item_key'],str) or a['item_key'] not in keys:raise ValueError('Artikelkennung fehlt.')
            match=[i for i in items if i['id']==keys[a['item_key']]]
        else:match=items
        match=[i for i in match if all(not a.get(k) or cs.norm(a[k])==cs.norm(i.get(v)) for k,v in identities.items())]
        if len(match)!=1:raise ValueError('Kein eindeutiger Artikel: '+a['name']+'. Artikelkennung/Identifikation prüfen.')
        i=match[0];prices=normalize_article(a)
        if not prices:raise ValueError('Preis fehlt: '+a['name'])
        rows.append((i['id'],i['name'],i['unit'],prices))
    result=price_rows(db,rows)
    fp=digest(sorted([fingerprint(r['item_id'],r['unit'],r['price']) for r in result]))
    if db.execute('SELECT 1 FROM price_imports WHERE import_id=? OR fingerprint=?',(bid,fp)).fetchone():raise ValueError('Preisdatei bereits importiert.')
    if all(r['already_exists'] for r in result):raise ValueError('Alle Preisangaben sind bereits vorhanden.')
    return dict(import_id=bid,fingerprint=fp,rows=result)

def review(db,data,commit=False,approval=None,confirmed=False):
    if commit:
        if confirmed is not True:raise ValueError('Preisimport ausdrücklich bestätigen.')
        db.execute('BEGIN IMMEDIATE')
    p=plan(db,data);sig=so.signature(p)
    if not commit:return dict(p,approval=sig)
    if not isinstance(approval,str) or not hmac.compare_digest(sig,approval):raise ValueError('Preisvorschau veraltet, neu prüfen.')
    count=save_rows(db,p['rows'])
    db.execute('INSERT INTO price_imports(import_id,fingerprint,records) VALUES(?,?,?)',(p['import_id'],p['fingerprint'],count))
    return dict(ok=True,records=count,skipped=len(p['rows'])-count)

def history(db,iid=None,limit=None):
    sql='SELECT p.*,i.name FROM imported_prices p JOIN items i ON i.id=p.item_id';args=[]
    if iid is not None:sql+=' WHERE p.item_id=?';args.append(iid)
    sql+=' ORDER BY p.id DESC'
    if limit is not None:sql+=' LIMIT ?';args.append(limit)
    cur=db.execute(sql,args)
    return [dict(zip([c[0] for c in cur.description],r)) for r in cur]

def valuation(items,legacy,imported):
    # A dated actual purchase takes precedence over an undated one. No fabricated purchase date.
    by={}
    for p in legacy:
        kind='einkauf' if p['source']=='Wareneingang' else 'angebot'
        date_str=p['created_at'][:10]
        by.setdefault(p['item_id'],[]).append((kind,date_str,1,p))
    for p in imported:by.setdefault(p['item_id'],[]).append((p['kind'],p['price_date'] or '',0,p))
    sums={'einkauf':0.0,'schaetzung':0.0,'angebot':0.0};counts={k:0 for k in sums};unknown=0
    for i in items:
        if i['stock']<=0:continue
        valid=[x for x in by.get(i['id'],[]) if x[3]['unit']==i['unit'] and x[3]['pack_qty']>0]
        if not valid:unknown+=1;continue
        rank={'einkauf':3,'schaetzung':2,'angebot':1}
        kind,_,_,p=max(valid,key=lambda x:(rank[x[0]],x[1],x[2],x[3]['id']))
        sums[kind]+=i['stock']*p['pack_price']/p['pack_qty'];counts[kind]+=1
    return dict(stock_value=round(sum(sums.values()),2),priced_articles=sum(counts.values()),unpriced_articles=unknown,
        purchase_basis_value=round(sums['einkauf'],2),estimate_basis_value=round(sums['schaetzung'],2),offer_basis_value=round(sums['angebot'],2),
        purchase_basis_articles=counts['einkauf'],estimate_basis_articles=counts['schaetzung'],offer_basis_articles=counts['angebot'])
