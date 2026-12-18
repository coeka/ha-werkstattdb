"""Reference catalog and reviewed, fill-only enrichment. No outbound traffic."""
import csv, io, json, hashlib, hmac, re
from urllib.parse import urlparse
import catalog_search as cs
import stock_ops as so
import workshop as w

FIELDS=('manufacturer','model','part_number','description','aliases','category','gtin')
def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS enrichment_reference(id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, source TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS enrichment_evidence(id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
      field TEXT NOT NULL, value TEXT NOT NULL, source TEXT NOT NULL, confidence TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS enrichment_item ON enrichment_evidence(item_id);
    """)

def gtin(s):
    if not isinstance(s,str) or not re.fullmatch(r'\d{8}|\d{12,14}',s):raise ValueError('GTIN/EAN muss 8, 12, 13 oder 14 Ziffern enthalten.')
    if (sum(int(c)*(3 if n%2==0 else 1) for n,c in enumerate(reversed(s[:-1])))+int(s[-1]))%10:raise ValueError('GTIN-Prüfziffer falsch.')
    return s

def clean(raw,reference=False):
    if not isinstance(raw,dict):raise ValueError('Objekt je Artikel erforderlich.')
    result={}
    for k in FIELDS+('name',):
        v=raw.get(k)
        if v is None or v=='':continue
        if not isinstance(v,str) or len(v)> (4000 if k=='description' else 1000 if k=='aliases' else 250):raise ValueError('Ungültiges Feld: '+k)
        if v.strip():result[k]=gtin(v.strip()) if k=='gtin' else cs.aliases(v) if k=='aliases' else v.strip()
    if raw.get('properties') is not None:result['properties']=cs.properties(raw['properties'])
    if reference and not result.get('name'):raise ValueError('Referenzartikel benötigen einen Namen.')
    return result

def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def from_item(i):
    p=i.get('properties',{});p=json.loads(p or '{}') if isinstance(p,str) else p
    code=next((v for k,v in p.items() if cs.norm(k) in ('gtin','ean','barcode')), '')
    result={k:i.get(k) or '' for k in FIELDS+('name',)};result['gtin']=code;result['properties']={k:v for k,v in p.items() if cs.norm(k) not in ('gtin','ean','barcode')}
    return result

def identity(i):
    x=from_item(i);return digest([i['id'],x['name'],x['manufacturer'],x['model'],x['part_number'],x['gtin']])

def references(db,text,source,confirmed):
    if confirmed is not True:raise ValueError('Referenzimport bestätigen.')
    if not isinstance(text,str) or len(text)>12_000_000:raise ValueError('Referenzdatei zu groß.')
    source=w.txt(source,'Quelle',250)
    if text.lstrip().startswith(('[','{')):
        rows=json.loads(text)
        if isinstance(rows,dict):
            rows=rows.get('articles',rows.get('parts',rows.get('items')))
    else:
        sample=text[:4096];dialect=csv.Sniffer().sniff(sample,delimiters=',;\t')
        rows=list(csv.DictReader(io.StringIO(text.lstrip('\ufeff')),dialect=dialect))
    if not isinstance(rows,list) or not 1<=len(rows)<=30000:raise ValueError('1–30.000 Referenzartikel als JSON-Liste oder CSV erforderlich.')
    aliases={'bezeichnung':'name','artikelname':'name','hersteller':'manufacturer','manufacturer_name':'manufacturer','mpn':'part_number','manufacturer_part_number':'part_number','artikelnummer':'part_number','modell':'model','beschreibung':'description','kategorie':'category','category_name':'category','ean':'gtin','barcode':'gtin'}
    db.execute('BEGIN IMMEDIATE');added=0
    for raw in rows:
        if not isinstance(raw,dict):raise ValueError('Ungültiger Referenzartikel.')
        mapped={aliases.get(str(k).strip().lower(),str(k).strip().lower()):v for k,v in raw.items()}
        if isinstance(mapped.get('properties'),str):mapped['properties']=json.loads(mapped['properties']) if mapped['properties'].strip() else {}
        data=clean(mapped,True)
        added+=db.execute('INSERT OR IGNORE INTO enrichment_reference(digest,payload,source) VALUES(?,?,?)',(digest([data,source]),json.dumps(data,ensure_ascii=False),source)).rowcount
    return dict(added=added,total=db.execute('SELECT COUNT(*) FROM enrichment_reference').fetchone()[0])

def match(a,b):
    if a.get('gtin') and b.get('gtin'):return ('hoch','GTIN') if a['gtin']==b['gtin'] else None
    maker=cs.norm(a.get('manufacturer'));bm=cs.norm(b.get('manufacturer'))
    if maker and bm and maker!=bm:return None
    for k in ('part_number','model'):
        av,bv=cs.norm(a.get(k)),cs.norm(b.get(k))
        if av and bv and av!=bv:return None
    if maker and maker==bm and any(cs.norm(a.get(k)) and cs.norm(a.get(k))==cs.norm(b.get(k)) for k in ('part_number','model')):return ('hoch','Hersteller und Modell/Artikelnummer')
    if cs.norm(a.get('name')) and cs.norm(a.get('name'))==cs.norm(b.get('name')):return ('niedrig','Gleicher Name – Identität prüfen')
    return None

def candidates(db,iid,barcode=None,all_items=None,reference_rows=None):
    all_items=cs.catalog(db) if all_items is None else all_items;i=next((i for i in all_items if i['id']==iid),None)
    if not i:raise ValueError('Artikel fehlt.')
    a=from_item(i);out=[]
    if barcode:a['gtin']=gtin(barcode)
    for row in all_items:
        if row['id']==iid:continue
        b=from_item(row);m=match(a,b)
        if m and (not barcode or m[1]=='GTIN'):out.append(dict(data={k:v for k,v in b.items() if v},source='WerkstattDB #'+str(row['id']),confidence=m[0],reason=m[1]))
    for b,source in ([(json.loads(payload),source) for payload,source in db.execute('SELECT payload,source FROM enrichment_reference')] if reference_rows is None else reference_rows):
        m=match(a,b)
        if m and (not barcode or m[1]=='GTIN'):out.append(dict(data=b,source=source,confidence=m[0],reason=m[1]))
    out.sort(key=lambda c:(c['confidence']!='hoch',c['source']))
    return dict(item=a,identity=identity(i),candidates=out[:30],evidence=w.fetch(db,'SELECT * FROM enrichment_evidence WHERE item_id=? ORDER BY id DESC',(iid,)))

def local_batch(db,offset=0):
    result=[];all_items=cs.catalog(db);reference_rows=[(json.loads(payload),source) for payload,source in db.execute('SELECT payload,source FROM enrichment_reference')]
    batch=tasks(db,limit=20,offset=offset)['articles']
    for t in batch:
        d=candidates(db,t['item_id'],all_items=all_items,reference_rows=reference_rows)
        high=[c for c in d['candidates'] if c['confidence']=='hoch']
        if len(high)==1:result.append(dict(item_id=t['item_id'],identity=d['identity'],data=high[0]['data'],source=high[0]['source'],confidence=high[0]['confidence']))
    return dict(articles=result,processed=len(batch),offset=offset)

def tasks(db,ids=None,limit=100,offset=0):
    if type(offset) is not int or not 0<=offset<=1000000:raise ValueError('Ungültiger Startindex.')
    rows=cs.catalog(db)
    if ids is not None:
        if not isinstance(ids,list) or not 1<=len(ids)<=200:raise ValueError('1–200 Artikel pro Rechercheauftrag.')
        ids={int(i) for i in ids}
    result=[];skipped=0
    for i in rows:
        if ids is not None and i['id'] not in ids:continue
        a=from_item(i);missing=[k for k in FIELDS if not a[k]]
        if ids is None and not missing and a['properties']:continue
        if skipped<offset:skipped+=1;continue
        result.append(dict(item_id=i['id'],identity=identity(i),name=i['name'],known={k:v for k,v in a.items() if v},missing=missing+([] if a['properties'] else ['properties'])))
        if len(result)>=limit:break
    return dict(format='werkstattdb-research-v1',articles=result,instructions='Recherchiere nur eindeutig identifizierbare Produkte. Keine Mengen, Preise, Seriennummern, Lagerorte oder erfundenen Angaben. Gib JSON mit format werkstattdb-enrichment-v1 und articles als Liste aus. Je Artikel item_id, identity unverändert, data (manufacturer, model, part_number, description, aliases, category, gtin, properties), source (URL oder belegbare Quelle), confidence (hoch/mittel/niedrig). Bei mehreren Quellen separate Einträge. Nur belegte Felder. Keine unklaren Produkte ergänzen.')

def plan(db,rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=200:raise ValueError('1–200 Anreicherungspositionen erforderlich.')
    current={i['id']:i for i in cs.catalog(db)};result=[];seen=set()
    for r in rows:
        iid=int(r['item_id']);i=current.get(iid)
        if not i or r.get('identity')!=identity(i):raise ValueError('Artikel geändert oder unbekannt: '+str(iid))
        data=clean(r['data']);source=w.txt(r.get('source'),'Quelle',500);conf=r.get('confidence')
        if conf not in ('hoch','mittel','niedrig'):raise ValueError('Vertrauen hoch/mittel/niedrig erforderlich.')
        a=from_item(i);fields=[]
        for k,v in data.items():
            if k=='name':continue
            entries=[('properties.'+p,val,next((old for key,old in a['properties'].items() if cs.norm(key)==cs.norm(p)),'')) for p,val in v.items()] if k=='properties' else [(k,v,a.get(k,'') or '')]
            for key,val,old in entries:
                if key=='properties.GTIN' or (key.startswith('properties.') and cs.norm(key.split('.',1)[1]) in ('gtin','ean','barcode')):raise ValueError('GTIN im eigenen Feld übergeben.')
                if cs.norm(old)==cs.norm(val):continue
                token=(iid,cs.norm(key))
                if token in seen:raise ValueError('Mehrere Vorschläge für dasselbe Feld. Eine Quelle wählen.')
                seen.add(token)
                fields.append(dict(field=key,value=val,old=old,allowed=not bool(old),source=source,confidence=conf))
        if fields:result.append(dict(item_id=iid,name=i['name'],identity=identity(i),fields=fields))
    return result

def review(db,rows,commit=False,approval=None,confirmed=False):
    if commit:
        if confirmed is not True:raise ValueError('Übernahme bestätigen.')
        db.execute('BEGIN IMMEDIATE')
    p=plan(db,rows);sig=so.signature(p)
    if not commit:return dict(articles=p,approval=sig)
    if not isinstance(approval,str) or not hmac.compare_digest(approval,sig):raise ValueError('Vorschau veraltet. Neu prüfen.')
    count=0
    for row in p:
        iid=row['item_id'];props=json.loads(w.item(db,iid)['properties'] or '{}')
        for f in row['fields']:
            if not f['allowed']:continue
            k,v=f['field'],f['value']
            if k.startswith('properties.'):props[k.split('.',1)[1]]=v
            elif k=='gtin':props['GTIN']=v
            elif k in ('manufacturer','category'):
                table='manufacturers' if k=='manufacturer' else 'categories'
                db.execute('INSERT OR IGNORE INTO '+table+'(name) VALUES(?)',(v,))
                pk=db.execute('SELECT id FROM '+table+' WHERE name=?',(v,)).fetchone()[0]
                db.execute('UPDATE items SET '+k+'_id=? WHERE id=?',(pk,iid))
            elif k in ('model','part_number','description','aliases'):db.execute('UPDATE items SET '+k+'=? WHERE id=?',(v,iid))
            else:raise ValueError('Feld nicht freigegeben.')
            db.execute('INSERT INTO enrichment_evidence(item_id,field,value,source,confidence) VALUES(?,?,?,?,?)',(iid,k,v,f['source'],f['confidence']));count+=1
        db.execute('UPDATE items SET properties=? WHERE id=?',(json.dumps(cs.properties(props),ensure_ascii=False),iid))
    if not count:raise ValueError('Keine freien Felder zur Übernahme.')
    return dict(ok=True,fields=count)

def public_product(payload,code):
    """Treat third-party catalog data as unverified, never as an update."""
    if not isinstance(payload,dict) or payload.get('status')!=1:return None
    product=payload.get('product')
    if not isinstance(product,dict) or str(product.get('code'))!=code:return None
    props={}
    for key,label in (('product_name','Produktname laut Open Products Facts'),('brands','Marke laut Open Products Facts'),('categories','Kategorie laut Open Products Facts'),('quantity','Packungsangabe laut Open Products Facts')):
        value=product.get(key)
        if isinstance(value,str) and value.strip():props[label]=value.strip()[:200]
    # The source data is not authoritative manufacturer information.
    image=product.get('image_front_url')
    if isinstance(image,str) and len(image)<=200:
        parsed=urlparse(image)
        if parsed.scheme=='https' and parsed.hostname=='images.openproductsfacts.org' and not parsed.username and not parsed.password:
            props['Produktbild URL']=image
    if not props:return None
    return dict(data={'gtin':code,'properties':props},source='https://world.openproductsfacts.org/product/'+code,confidence='mittel')

def online(db,iid,code,confirmed):
    if confirmed is not True:raise ValueError('GTIN-Abfrage ausdrücklich bestätigen.')
    from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler,Request
    from urllib.error import URLError
    code=gtin(code)
    i=next((x for x in cs.catalog(db) if x['id']==iid),None)
    if i is None:raise ValueError('Artikel fehlt.')
    current=from_item(i).get('gtin')
    if current and current!=code:raise ValueError('Artikel hat eine andere GTIN. Kennung zuerst prüfen.')
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    url='https://world.openproductsfacts.org/api/v2/product/'+code+'?fields=code,product_name,brands,categories,quantity,image_front_url'
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(Request(url,headers={'User-Agent':'WerkstattDB/1.2.0 (https://github.com/coeka/ha-werkstattdb)','Accept':'application/json'}),timeout=10) as response:
            raw=response.read(256001)
            if len(raw)>256000:raise ValueError('Online-Antwort zu groß.')
        result=public_product(json.loads(raw),code)
    except URLError as exc:raise ValueError('Öffentliche Produktdatenbank nicht erreichbar oder kein Treffer. Lokale Quellen/Rechercheauftrag nutzen.') from exc
    except (TimeoutError,UnicodeError,json.JSONDecodeError) as exc:raise ValueError('Ungültige oder verspätete Online-Antwort.') from exc
    return dict(articles=[dict(result,item_id=iid,identity=identity(i))] if result else [])
