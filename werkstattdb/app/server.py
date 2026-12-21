#!/usr/bin/env python3
"""WerkstattDB – lokales HA-Backend."""
import base64, json, re, sqlite3, uuid, mimetypes
from io import BytesIO
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
import qrcode
from apple_preview import instructions as apple_instructions, preview as apple_preview
from location_tree import parent_id as parse_parent, validate_parent, move_location
import batch_import
import catalog_search
import stock_ops
import workshop
import ha_status
import photo_review
import inventory_plus
import csv
import backup_ops
import smart_assistant
import enrichment
import sync_exchange
import price_import
import shutil
import math, os
from contextlib import closing
from qrcode.image.svg import SvgPathImage

DATA=Path(os.environ.get('WERKSTATTDB_DATA','/config')); DATA.mkdir(parents=True,exist_ok=True)
DB_PATH=DATA/'werkstattdb.db'; STATIC=Path('/app/static'); UPLOADS=DATA/'uploads'
UPLOADS.mkdir(exist_ok=True)
PURCHASE_DOCS=DATA/'purchase-documents'; PURCHASE_DOCS.mkdir(mode=0o700,exist_ok=True)
VISUAL_REVIEW=None

def connect():
    con=sqlite3.connect(DB_PATH,timeout=20); con.row_factory=sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON'); con.execute('PRAGMA busy_timeout=20000')
    return con

def columns(db, table): return {r['name'] for r in db.execute('PRAGMA table_info('+table+')')}

def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS manufacturers(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,website TEXT DEFAULT '',notes TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,website TEXT DEFAULT '',email TEXT DEFAULT '',phone TEXT DEFAULT '',notes TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE);
        CREATE TABLE IF NOT EXISTS locations(id INTEGER PRIMARY KEY,name TEXT NOT NULL,parent_id INTEGER REFERENCES locations(id) ON DELETE SET NULL,description TEXT DEFAULT '',notes TEXT DEFAULT '',qr_token TEXT UNIQUE,nfc_uid TEXT DEFAULT '',photo TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,name TEXT NOT NULL,item_type TEXT NOT NULL DEFAULT 'Werkzeug',manufacturer_id INTEGER REFERENCES manufacturers(id) ON DELETE SET NULL,supplier_id INTEGER REFERENCES suppliers(id) ON DELETE SET NULL,category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,model TEXT DEFAULT '',serial_number TEXT DEFAULT '',part_number TEXT DEFAULT '',unit TEXT NOT NULL DEFAULT 'Stück',description TEXT DEFAULT '',condition TEXT DEFAULT 'Gut',min_stock REAL NOT NULL DEFAULT 0,photo TEXT DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS item_locations(item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,quantity REAL NOT NULL DEFAULT 0,PRIMARY KEY(item_id,location_id));
        CREATE TABLE IF NOT EXISTS stock_movements(id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,delta REAL NOT NULL,reason TEXT DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS item_documents(id INTEGER PRIMARY KEY,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,name TEXT NOT NULL,doc_type TEXT DEFAULT 'Sonstiges',webdav_path TEXT NOT NULL,content_type TEXT DEFAULT '',size INTEGER DEFAULT 0,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        """)
        batch_import.init(db)
        workshop.init(db)
        inventory_plus.init(db)
        enrichment.init(db)
        migrations={
          'locations':{'qr_token':"TEXT",'nfc_uid':"TEXT DEFAULT ''",'photo':"TEXT DEFAULT ''"},
          'items':{'supplier_id':"INTEGER REFERENCES suppliers(id) ON DELETE SET NULL",'category_id':"INTEGER REFERENCES categories(id) ON DELETE SET NULL",'photo':"TEXT DEFAULT ''"}
        }
        for table, defs in migrations.items():
            have=columns(db,table)
            for name,decl in defs.items():
                if name not in have: db.execute('ALTER TABLE '+table+' ADD COLUMN '+name+' '+decl)
        for row in db.execute("SELECT id FROM locations WHERE qr_token IS NULL OR qr_token=''").fetchall():
            db.execute('UPDATE locations SET qr_token=? WHERE id=?',('WDB-LOC-'+uuid.uuid4().hex,row['id']))
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_location_qr_token ON locations(qr_token)")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_location_nfc_uid ON locations(nfc_uid) WHERE nfc_uid IS NOT NULL AND nfc_uid<>''")
        sync_exchange.init(db)

def body(h):
    n=int(h.headers.get('Content-Length','0'))
    if not 0<=n<=18_000_000: raise ValueError('Anfrage ist zu groß (maximal 18 MB).')
    raw=h.rfile.read(n) if n else b'{}'
    ct=h.headers.get('Content-Type','')
    if 'application/json' in ct: return json.loads(raw or b'{}')
    return {'_raw':raw}

def minimum(value):
    n=float(value)
    if not math.isfinite(n) or not 0<=n<=1e9: raise ValueError('Mindestbestand zwischen 0 und 1 Milliarde erforderlich.')
    return n

def loc_rows(db):
    rows=[dict(r) for r in db.execute('SELECT * FROM locations')]; by={r['id']:r for r in rows}
    def path(r,seen=None):
        seen=set() if seen is None else seen
        if r['id'] in seen: return r['name']
        seen.add(r['id']); p=by.get(r['parent_id'])
        return path(p,seen)+' › '+r['name'] if p else r['name']
    for r in rows: r['full_path']=path(r)
    return sorted(rows,key=lambda x:x['full_path'].casefold())

def location_contents(db,lid):
    paths=catalog_search.path_map(db)
    rows=db.execute("""WITH RECURSIVE descendants(id) AS (
        SELECT ? UNION SELECT l.id FROM locations l JOIN descendants d ON l.parent_id=d.id
    ) SELECT i.id,i.name,i.item_type,i.unit,il.quantity,il.location_id
      FROM item_locations il JOIN items i ON i.id=il.item_id JOIN descendants d ON d.id=il.location_id
      WHERE il.quantity<>0 ORDER BY i.name,il.location_id""",(lid,))
    return [dict(r,full_path=paths.get(r['location_id'],'')) for r in rows]

def dav_request(method, path='', data=None, content_type='application/octet-stream'):
    with connect() as db:
        cfg={r['key']:r['value'] for r in db.execute('SELECT * FROM app_settings')}
    base=cfg.get('nextcloud_url','').rstrip('/'); user=cfg.get('nextcloud_user',''); password=cfg.get('nextcloud_password','')
    root=cfg.get('nextcloud_folder','WerkstattDB').strip('/')
    if not base or not user or not password: raise ValueError('Nextcloud ist noch nicht vollständig eingerichtet.')
    url=base+'/remote.php/dav/files/'+quote(user,safe='')+'/'+quote(root,safe='/')+('/'+quote(path.strip('/'),safe='/') if path else '')
    headers={'Authorization':'Basic '+base64.b64encode((user+':'+password).encode()).decode(),'Content-Type':content_type}
    req=Request(url,data=data,headers=headers,method=method)
    try:
        with urlopen(req,timeout=25) as res: return res.status,res.read()
    except HTTPError as e:
        if e.code==405 and method=='MKCOL': return e.code,b''
        raise ValueError('Nextcloud WebDAV: HTTP '+str(e.code))
    except URLError as e: raise ValueError('Nextcloud nicht erreichbar: '+str(e.reason))

def ensure_dav_folder(path):
    parts=path.strip('/').split('/'); current=''
    for part in parts:
        current=(current+'/' if current else '')+part
        try: dav_request('MKCOL',current)
        except ValueError as e:
            if 'HTTP 405' not in str(e) and 'HTTP 409' not in str(e): raise


VOICE_MODEL=DATA/'ggml-tiny.bin'
WHISPER_BIN=Path('/usr/local/bin/whisper-cli')

def get_voice_model():
    if not WHISPER_BIN.exists():
        raise ValueError('Die lokale Sprachengine fehlt im Add-on-Image. Bitte das Add-on neu bauen bzw. aktualisieren.')
    if not VOICE_MODEL.exists():
        url='https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.bin?download=true'
        print('WerkstattDB: Lade deutsches Offline-Sprachmodell einmalig herunter (ca. 75 MB) …',flush=True)
        try:
            req=Request(url,headers={'User-Agent':'WerkstattDB/0.3.2'})
            with urlopen(req,timeout=240) as response, open(VOICE_MODEL,'wb') as target:
                while True:
                    chunk=response.read(1024*1024)
                    if not chunk: break
                    target.write(chunk)
        except Exception:
            VOICE_MODEL.unlink(missing_ok=True)
            raise ValueError('Das Offline-Sprachmodell konnte nicht geladen werden. Prüfe die Internetverbindung und versuche es erneut.')
    if VOICE_MODEL.stat().st_size<50_000_000:
        VOICE_MODEL.unlink(missing_ok=True)
        raise ValueError('Das Offline-Sprachmodell ist unvollständig. Bitte erneut versuchen.')
    return VOICE_MODEL

def transcribe_wav(raw):
    import wave, tempfile, subprocess
    if len(raw)>8_000_000: raise ValueError('Die Sprachaufnahme ist zu groß (maximal 8 MB).')
    try:
        with wave.open(BytesIO(raw),'rb') as wav:
            if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or wav.getframerate()!=16000 or wav.getcomptype()!='NONE':
                raise ValueError('Audioformat ungültig. Bitte Aufnahme erneut starten.')
            if wav.getnframes()>16000*120: raise ValueError('Die Aufnahme darf höchstens zwei Minuten lang sein.')
    except (wave.Error,EOFError) as e:
        raise ValueError('Die Audioaufnahme konnte nicht gelesen werden.') from e
    model=get_voice_model()
    temp_path=None
    try:
        with tempfile.NamedTemporaryFile(dir='/dev/shm',suffix='.wav',delete=False) as temp:
            temp.write(raw); temp_path=temp.name
        result=subprocess.run([str(WHISPER_BIN),'-m',str(model),'-f',temp_path,'-l','de','-nt','-np','-t','3'],capture_output=True,text=True,timeout=240)
        if result.returncode!=0: raise ValueError('Die lokale Spracherkennung ist fehlgeschlagen: '+(result.stderr[-500:] or 'unbekannter Fehler'))
        return result.stdout.strip()
    except subprocess.TimeoutExpired as e:
        raise ValueError('Die Spracherkennung hat zu lange gedauert. Bitte kürzer sprechen und erneut versuchen.') from e
    finally:
        if temp_path: Path(temp_path).unlink(missing_ok=True)

def voice_preview(db, transcript):
    locations=loc_rows(db)
    items=[dict(x) for x in db.execute('SELECT id,name,unit FROM items ORDER BY name')]
    manufacturers=[dict(x) for x in db.execute('SELECT id,name FROM manufacturers ORDER BY name')]
    segments=[x.strip(' ,') for x in re.split(r'[;!?]+|(?<=\.)\s+|(?=\bartikel\s+(?:eins|zwei|drei|vier|fünf|1|2|3|4|5)\b)',transcript,flags=re.I) if x.strip(' ,') and not is_voice_admin_command(x)]
    if len(segments)>5: raise ValueError('Bitte höchstens fünf Artikel pro Aufnahme sprechen. Erkannt wurden '+str(len(segments))+'.')
    if not segments: return []
    words={'ein':1,'eine':1,'einen':1,'zwei':2,'drei':3,'vier':4,'fünf':5,'sechs':6,'sieben':7,'acht':8,'neun':9,'zehn':10}
    out=[]
    for segment in segments:
        segment=re.sub(r'^artikel\s+(?:eins|zwei|drei|vier|fünf|1|2|3|4|5)\s*[:,-]?\s*','',segment,flags=re.I)
        low=segment.casefold()
        qty_match=re.search(r'(?<![\w])([0-9]+(?:[,.][0-9]+)?|ein|eine|einen|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn)\s*(?:stück|stk|packungen?|pakete?|rollen?|meter|m|liter|l|kg|gramm|g|paar|sätze?)(?![\w])',low)
        if not qty_match: qty_match=re.search(r'(?<![\w])([0-9]+(?:[,.][0-9]+)?|ein|eine|einen|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn)(?![\w])',low)
        quantity=None
        if qty_match:
            token=qty_match.group(1); quantity=float(token.replace(',','.')) if token[0].isdigit() else float(words[token])
        unit_match=re.search(r'\b(stück|stk|packungen?|pakete?|rollen?|meter|m|liter|l|kg|gramm|g|paar|sätze?)\b',low)
        unit=(unit_match.group(1) if unit_match else 'Stück')
        unit={'stk':'Stück','stück':'Stück','packung':'Packung','packungen':'Packung','paket':'Paket','pakete':'Paket','rollen':'Rolle','rolle':'Rolle','meter':'m','m':'m','liter':'l','l':'l','kg':'kg','gramm':'g','g':'g','paar':'Paar','satz':'Satz','sätze':'Satz'}.get(unit,unit)
        direction='out' if re.search(r'\b(entnahme|entnehmen|verbrauch|raus|ausbuchen)\b',low) else ('in' if re.search(r'\b(zugang|zugangsbuchung|einlagern|auffüllen|auffuellen|rein|buchen)\b',low) else '')
        location=next((x for x in sorted(locations,key=lambda a:len(a['full_path']),reverse=True) if x['full_path'].casefold() in low or x['name'].casefold() in low),None)
        matched=next((x for x in sorted(items,key=lambda a:len(a['name']),reverse=True) if x['name'].casefold() in low),None)
        maker=next((x for x in sorted(manufacturers,key=lambda a:len(a['name']),reverse=True) if x['name'].casefold() in low),None)
        cleaned=segment
        if qty_match: cleaned=cleaned[:qty_match.start()]+' '+cleaned[qty_match.end():]
        cleaned=re.sub(r'\b(stück|stk|packungen?|pakete?|rollen?|meter|liter|kg|gramm|paar|sätze?|zugang|zugangsbuchung|einlagern|auffüllen|auffuellen|entnahme|entnehmen|verbrauch|raus|ausbuchen|rein|buchen|im|in|am|aus|von|für|fuer|artikel|nummer|eins|zwei|drei|vier|fünf|1|2|3|4|5)\b',' ',cleaned,flags=re.I)
        if location: cleaned=re.sub(re.escape(location['full_path']), ' ', cleaned, flags=re.I); cleaned=re.sub(re.escape(location['name']), ' ', cleaned, flags=re.I)
        if maker: cleaned=re.sub(re.escape(maker['name']), ' ', cleaned, flags=re.I)
        cleaned=re.sub(r'\s+',' ',cleaned).strip(' ,.-')
        name=matched['name'] if matched else cleaned
        out.append({'source':segment,'item_id':matched['id'] if matched else None,'item_name':name,'new_item':not bool(matched),'quantity':quantity,'unit':matched['unit'] if matched else unit,'manufacturer_id':maker['id'] if maker and not matched else None,'manufacturer_name':maker['name'] if maker and not matched else '', 'direction':direction,'location_id':location['id'] if location else None,'location_name':location['full_path'] if location else '', 'needs_review':not (name and quantity and direction and location)})
    return out


def voice_admin_preview(db, transcript):
    """Erkennt ausdrücklich formulierte Hersteller- und Lagerort-Neuanlagen."""
    manufacturers=[dict(r) for r in db.execute('SELECT id,name FROM manufacturers ORDER BY name')]
    existing_locations=loc_rows(db)
    maker_names={x['name'].casefold():x for x in manufacturers}
    maker_proposals=[]
    location_proposals=[]
    command_re=re.compile(r'(?:lege|erstelle|erzeuge|füge\s+hinzu)\s+(?:(?:einen?|den|die|das)\s+)?(hersteller|lagerort)\s+(.+?)(?:\s+(?:neu\s+)?an\b|\s+ab\b|$)',re.I)
    commands=re.split(r'[;!?]+|(?<=\.)\s+|(?=\s+(?:und\s+)?(?:lege|erstelle|erzeuge|füge\s+hinzu)\s+(?:(?:einen?|den|die|das)\s+)?(?:hersteller|lagerort)\b)',transcript,flags=re.I)
    for command in commands:
        m=command_re.search(command.strip())
        if not m: continue
        kind,value=m.group(1).casefold(),m.group(2).strip(' ,.')
        if kind=='hersteller':
            name=re.sub(r'\s+',' ',value).strip()
            if name and name.casefold() not in maker_names and not any(x['name'].casefold()==name.casefold() for x in maker_proposals):
                maker_proposals.append({'name':name,'existing':False})
            continue
        if re.search(r'\s+unter\s+',value,re.I):
            parts=[x.strip(' ,.') for x in re.split(r'\s+unter\s+',value,flags=re.I)][::-1]
        else:
            parts=[x.strip(' ,.') for x in re.split(r'\s*(?:›|>|/|,\s*(?:dann\s*)?)\s*',value) if x.strip(' ,.')]
        if not parts or len(parts)>8: continue
        parent_id=None; parent_key=None; parent_path=''
        for part in parts:
            full=(parent_path+' › ' if parent_path else '')+part
            found=next((x for x in existing_locations if x['full_path'].casefold()==full.casefold()),None)
            if found:
                parent_id=found['id']; parent_key=None; parent_path=found['full_path']; continue
            proposal=next((x for x in location_proposals if x['full_path'].casefold()==full.casefold()),None)
            if proposal:
                parent_id=None; parent_key=proposal['key']; parent_path=proposal['full_path']; continue
            found=next((x for x in existing_locations if x['name'].casefold()==part.casefold() and x['parent_id']==parent_id),None)
            if found:
                parent_id=found['id']; parent_key=None; parent_path=found['full_path']; continue
            key='voice-location-'+str(len(location_proposals)+1)
            location_proposals.append({'key':key,'name':part,'parent_id':parent_id,'parent_key':parent_key,'parent_path':parent_path,'full_path':full,'existing':False})
            parent_id=None; parent_key=key; parent_path=full
    return {'manufacturers':maker_proposals,'locations':location_proposals}


def is_voice_admin_command(segment):
    return bool(re.search(r'\b(?:lege|erstelle|erzeuge|füge\s+hinzu)\s+(?:(?:einen?|den|die|das)\s+)?(?:hersteller|lagerort)\b',segment,re.I))


class Handler(BaseHTTPRequestHandler):
    def send_json(self,data,status=200):
        raw=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def send_bytes(self,raw,typ,status=200):
        self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def download_file(self,file,name):
        self.send_response(200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Disposition','attachment; filename="'+name+'"');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(file.stat().st_size));self.end_headers()
        with open(file,'rb') as f: shutil.copyfileobj(f,self.wfile,1024*1024)
    def do_GET(self):
        path=urlparse(self.path).path
        static={'/styles.css':('styles.css','text/css; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8'),'/qr-print.js':('qr-print.js','application/javascript; charset=utf-8'),'/sw.js':('sw.js','application/javascript; charset=utf-8'),'/html5-qrcode.min.js':('html5-qrcode.min.js','application/javascript; charset=utf-8')}
        if path in ('/','/index.html'): return self.send_bytes((STATIC/'index.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/manifest.webmanifest': return self.send_bytes((STATIC/'manifest.webmanifest').read_bytes(),'application/manifest+json')
        if path=='/icon.svg': return self.send_bytes((STATIC/'icon.svg').read_bytes(),'image/svg+xml')
        if path in static:
            f,t=static[path]; return self.send_bytes((STATIC/f).read_bytes(),t)
        if path.startswith('/media/'):
            name=Path(path).name
            if not re.fullmatch(r'[a-f0-9]{32}\.[a-z0-9]{1,8}',name): return self.send_json({'error':'Ungültige Datei'},404)
            f=UPLOADS/name
            if not f.exists(): return self.send_json({'error':'Datei nicht gefunden'},404)
            return self.send_bytes(f.read_bytes(),mimetypes.guess_type(name)[0] or 'application/octet-stream')
        if path=='/apple-test':
            return self.send_bytes((STATIC/'apple-test.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/apple-test.js':
            return self.send_bytes((STATIC/'apple-test.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/api/apple/visual':
            if self.client_address[0]!='172.30.32.2' or VISUAL_REVIEW is None: return self.send_json({'error':'Sprachvorschau nicht verfügbar.'},403)
            return self.send_json(VISUAL_REVIEW.inbox())
        if path=='/batch-import.js':
            return self.send_bytes((STATIC/'batch-import.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/price-import.js': return self.send_bytes((STATIC/'price-import.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/sync.js': return self.send_bytes((STATIC/'sync.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/smart.js': return self.send_bytes((STATIC/'smart.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/inventory-plus.js': return self.send_bytes((STATIC/'inventory-plus.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/workshop.js': return self.send_bytes((STATIC/'workshop.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/management.js':
            return self.send_bytes((STATIC/'management.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/visual-review.js':
            return self.send_bytes((STATIC/'visual-review.js').read_bytes(),'application/javascript; charset=utf-8')
        if path=='/api/apple/instructions':
            return self.send_json(apple_instructions())
        if path.startswith('/api/admin/'):
            if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Sicherungen nur über Home Assistant Ingress.'},403)
            try:
                if path=='/api/admin/backups':return self.send_json({'files':backup_ops.files(DATA),'pending':(DATA/'restore.pending.sqlite').exists()})
                if path=='/api/admin/check': return self.send_json(backup_ops.check(DB_PATH))
                if path=='/api/admin/export':
                    with closing(connect()) as db:
                        db.execute('BEGIN')
                        raw=json.dumps(backup_ops.export_data(db),ensure_ascii=False,allow_nan=False).encode()
                        return self.send_bytes(raw,'application/json; charset=utf-8')
                if path=='/api/admin/download':
                    name=parse_qs(urlparse(self.path).query).get('name',[''])[0]
                    return self.download_file(backup_ops.locate(DATA,name),name)
            except (ValueError,OSError,sqlite3.Error) as e:return self.send_json({'error':str(e)},400)
        if path=='/api/health': return self.send_json({'ok':True})
        if re.fullmatch(r'/api/documents/(\d+)',path):
            with connect() as db: doc=db.execute('SELECT webdav_path,content_type,name FROM item_documents WHERE id=?',(int(path.rsplit('/',1)[1]),)).fetchone()
            if not doc: return self.send_json({'error':'Dokument nicht gefunden'},404)
            try:
                _,raw=dav_request('GET',doc['webdav_path'])
                return self.send_bytes(raw,doc['content_type'] or mimetypes.guess_type(doc['name'])[0] or 'application/octet-stream')
            except ValueError as e: return self.send_json({'error':str(e)},502)
        with connect() as db:
            db.execute('BEGIN')
            if path=='/api/search':
                try: return self.send_json(catalog_search.search(db,parse_qs(urlparse(self.path).query).get('q',[''])[0]))
                except ValueError as e: return self.send_json({'error':str(e)},400)
            if path=='/api/ha/status': return self.send_json(ha_status.summary(db))
            if path.startswith('/api/sync/'):
                if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Datenaustausch nur über Home Assistant Ingress.'},403)
                try:
                    if path=='/api/sync/export':return self.send_json(sync_exchange.export(db))
                    if path=='/api/sync/history':return self.send_json(sync_exchange.history(db))
                except (ValueError,TypeError,sqlite3.Error) as e:return self.send_json({'error':str(e)},400)
            if path.startswith('/api/enrichment/'):
                if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Artikelanreicherung nur über Home Assistant Ingress.'},403)
                try:
                    query=parse_qs(urlparse(self.path).query)
                    if path=='/api/enrichment/candidates':return self.send_json(enrichment.candidates(db,int(query.get('item_id',['0'])[0]),query.get('gtin',[None])[0]))
                    if path=='/api/enrichment/local-batch':return self.send_json(enrichment.local_batch(db,int(query.get('offset',['0'])[0])))
                    if path=='/api/enrichment/tasks':return self.send_json(enrichment.tasks(db,offset=int(query.get('offset',['0'])[0])))
                    if path=='/api/enrichment/status':return self.send_json({'references':db.execute('SELECT COUNT(*) FROM enrichment_reference').fetchone()[0]})
                except (ValueError,TypeError,KeyError) as e:return self.send_json({'error':str(e)},400)
            if path=='/api/warehouse':return self.send_json(inventory_plus.warehouse_view(db))
            if path in ('/api/warehouse/suggestions','/api/warehouse/count'):
                try:
                    query=parse_qs(urlparse(self.path).query)
                    if path.endswith('suggestions'):return self.send_json(inventory_plus.suggestions(db,int(query.get('item_id',['0'])[0])))
                    return self.send_json(inventory_plus.inventory_rows(db,int(query.get('location_id',['0'])[0])))
                except (ValueError,TypeError) as e:return self.send_json({'error':str(e)},400)
            if path=='/api/purchasing':return self.send_json(inventory_plus.purchasing(db))
            if path=='/api/statistics':
                try:return self.send_json(inventory_plus.statistics(db,int(parse_qs(urlparse(self.path).query).get('days',['90'])[0])))
                except ValueError as e:return self.send_json({'error':str(e)},400)
            if re.fullmatch(r'/api/purchasing/document/\d+',path):
                if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Dokumente nur über Home Assistant Ingress.'},403)
                doc=db.execute('SELECT stored_name FROM purchase_documents WHERE id=?',(int(path.rsplit('/',1)[1]),)).fetchone()
                if not doc or not re.fullmatch(r'[a-f0-9]{32}\.(pdf|jpg|png)',doc['stored_name']):return self.send_json({'error':'Beleg fehlt.'},404)
                file=PURCHASE_DOCS/doc['stored_name']
                if not file.is_file():return self.send_json({'error':'Beleg fehlt.'},404)
                return self.download_file(file,doc['stored_name'])
            if path=='/api/tools': return self.send_json(workshop.tool_list(db))
            if path=='/api/projects': return self.send_json(workshop.project_list(db))
            if path=='/api/items':
                rows=db.execute("""SELECT i.*,m.name manufacturer,s.name supplier,c.name category,COALESCE((SELECT SUM(quantity) FROM item_locations il WHERE il.item_id=i.id),0) stock FROM items i LEFT JOIN manufacturers m ON m.id=i.manufacturer_id LEFT JOIN suppliers s ON s.id=i.supplier_id LEFT JOIN categories c ON c.id=i.category_id ORDER BY i.name""").fetchall()
                return self.send_json([dict(r) for r in rows])
            if path=='/api/locations': return self.send_json(loc_rows(db))
            if path=='/api/manufacturers': return self.send_json([dict(r) for r in db.execute('SELECT * FROM manufacturers ORDER BY name')])
            if path=='/api/suppliers': return self.send_json([dict(r) for r in db.execute('SELECT * FROM suppliers ORDER BY name')])
            if path=='/api/categories': return self.send_json([dict(r) for r in db.execute('SELECT * FROM categories ORDER BY name')])
            if path=='/api/stock':
                return self.send_json(stock_ops.history(db))
            if path=='/api/stock/shopping': return self.send_json(stock_ops.shopping(db))
            if path=='/api/items/duplicates': return self.send_json(stock_ops.duplicates(db))
            if path=='/api/items/merges':
                return self.send_json([dict(id=r['id'],source_id=r['source_id'],target_id=r['target_id'],created_at=r['created_at'],source=json.loads(r['snapshot'])['source']['name'],target=json.loads(r['snapshot'])['target']['name']) for r in db.execute('SELECT * FROM item_merges ORDER BY id DESC LIMIT 50')])
            if path=='/api/stock/undo-preview':
                try: return self.send_json(stock_ops.undo_plan(db,parse_qs(urlparse(self.path).query).get('id',[''])[0]))
                except ValueError as e: return self.send_json({'error':str(e)},400)
            if path=='/api/settings':
                cfg={r['key']:r['value'] for r in db.execute('SELECT * FROM app_settings')}; cfg.pop('nextcloud_password',None)
                return self.send_json(cfg)
            m=re.fullmatch(r'/api/items/(\d+)',path)
            if m:
                iid=int(m.group(1)); item=db.execute('SELECT i.*,m.name manufacturer,s.name supplier,c.name category FROM items i LEFT JOIN manufacturers m ON m.id=i.manufacturer_id LEFT JOIN suppliers s ON s.id=i.supplier_id LEFT JOIN categories c ON c.id=i.category_id WHERE i.id=?',(iid,)).fetchone()
                if not item: return self.send_json({'error':'Artikel nicht gefunden'},404)
                locs=db.execute('SELECT il.*,l.name location_name,l.qr_token FROM item_locations il JOIN locations l ON l.id=il.location_id WHERE il.item_id=? ORDER BY l.name',(iid,)).fetchall()
                paths=catalog_search.path_map(db)
                docs=db.execute('SELECT * FROM item_documents WHERE item_id=? ORDER BY created_at DESC',(iid,)).fetchall()
                moves=db.execute('SELECT sm.*,l.name location_name FROM stock_movements sm JOIN locations l ON l.id=sm.location_id WHERE item_id=? ORDER BY id DESC LIMIT 50',(iid,)).fetchall()
                prices=price_import.history(db,iid,100)
                return self.send_json({'prices':prices,'item':dict(item),'locations':[dict(x,full_path=paths.get(x['location_id'],'')) for x in locs],'documents':[dict(x) for x in docs],'movements':[dict(x) for x in moves]})
            m=re.fullmatch(r'/api/locations/(\d+)/qr\.svg',path)
            if m:
                loc=db.execute('SELECT qr_token FROM locations WHERE id=?',(int(m.group(1)),)).fetchone()
                if not loc: return self.send_json({'error':'Lagerort nicht gefunden'},404)
                out=BytesIO(); qrcode.make(loc['qr_token'],image_factory=SvgPathImage,box_size=8,border=4).save(out)
                return self.send_bytes(out.getvalue(),'image/svg+xml; charset=utf-8')
            m=re.fullmatch(r'/api/locations/(\d+)',path)
            if m:
                lid=int(m.group(1)); loc=next((x for x in loc_rows(db) if x['id']==lid),None)
                if not loc: return self.send_json({'error':'Lagerort nicht gefunden'},404)
                items=location_contents(db,lid)
                return self.send_json({'location':loc,'items':[dict(x) for x in items]})
            if path=='/api/locations/resolve':
                token=parse_qs(urlparse(self.path).query).get('token',[''])[0].strip()
                if not token: return self.send_json({'error':'Kennung fehlt.'},400)
                loc=db.execute('SELECT id FROM locations WHERE qr_token=? OR nfc_uid=?',(token,token)).fetchone()
                if not loc: return self.send_json({'error':'Kennung ist keinem Lagerort zugeordnet'},404)
                lid=loc['id']; full=next(x for x in loc_rows(db) if x['id']==lid)
                items=location_contents(db,lid)
                return self.send_json({'location':full,'items':[dict(x) for x in items]})
        return self.send_json({'error':'Nicht gefunden'},404)
    def do_POST(self):
        path=urlparse(self.path).path
        try:
            if path.startswith('/api/admin/'):
                if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Sicherungen nur über Home Assistant Ingress.'},403)
                try:
                    if path=='/api/admin/upload':return self.send_json(backup_ops.accept_upload(DB_PATH,DATA,self.rfile,int(self.headers.get('Content-Length','0'))))
                    d=body(self)
                    if not isinstance(d,dict) or d.get('confirmed') is not True:raise ValueError('Aktion bestätigen.')
                    if path=='/api/admin/snapshot':return self.send_json({'name':backup_ops.snapshot(DB_PATH,DATA).name})
                    if path=='/api/admin/restore':return self.send_json(backup_ops.stage(DB_PATH,DATA,d['name']))
                    if path=='/api/admin/cancel':backup_ops.cancel(DATA);return self.send_json({'ok':True})
                    return self.send_json({'error':'Nicht gefunden'},404)
                except (ValueError,OSError,sqlite3.Error,KeyError) as e:return self.send_json({'error':str(e)},400)
            if path in ('/api/import/preview','/api/import/commit'):
                if self.client_address[0]!='172.30.32.2': return self.send_json({'error':'Import nur über Home Assistant Ingress.'},403)
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=batch_import.MAX_BYTES or 'application/json' not in self.headers.get('Content-Type',''): raise ValueError('JSON-Anfrage erforderlich (maximal 1 MB).')
                try: data=json.loads(self.rfile.read(n))
                except (ValueError,RecursionError): raise ValueError('Ungültige JSON-Datei.') from None
                if not isinstance(data,dict): raise ValueError('JSON-Objekt erforderlich.')
                with closing(connect()) as db:
                    if path.endswith('/preview'):
                        db.execute('BEGIN')
                        result=batch_import.preview(db,data)
                    else:
                        result=batch_import.commit(db,data.get('data'),data.get('approval'),data.get('confirmed'),data.get('confirm_new'),data.get('confirm_existing'))
                    return self.send_json(result)
            if path=='/api/apple/visual':
                if self.client_address[0]!='172.30.32.2' or VISUAL_REVIEW is None: return self.send_json({'error':'Sprachvorschau nicht verfügbar.'},403)
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=32768 or 'application/json' not in self.headers.get('Content-Type',''): raise ValueError('JSON-Anfrage erforderlich.')
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict): raise ValueError('JSON-Objekt erforderlich.')
                return self.send_json(VISUAL_REVIEW.action(data))
            if path=='/api/apple/preview':
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=32768: raise ValueError('Anfrage leer oder zu groß.')
                if 'application/json' not in self.headers.get('Content-Type',''): raise ValueError('JSON erforderlich.')
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict): raise ValueError('JSON-Objekt erforderlich.')
                return self.send_json(apple_preview(DB_PATH,data.get('original'),data.get('output')))
            data=body(self)
            if not isinstance(data,dict): raise ValueError('JSON-Objekt erforderlich.')
            with connect() as db:
                if path.startswith('/api/prices/'):
                    if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Preisimport nur über Home Assistant Ingress.'},403)
                    if path=='/api/prices/preview':
                        db.execute('BEGIN')
                        return self.send_json(price_import.review(db,data['data']))
                    if path=='/api/prices/commit':
                        r=price_import.review(db,data['data'],True,data.get('approval'),data.get('confirmed'));db.commit();return self.send_json(r)
                    raise ValueError('Unbekannte Preisimportaktion.')
                if path.startswith('/api/sync/'):
                    if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Datenaustausch nur über Home Assistant Ingress.'},403)
                    if path=='/api/sync/preview':return self.send_json(sync_exchange.review(db,data['changes']))
                    if path=='/api/sync/commit':return self.send_json(sync_exchange.review(db,data['changes'],True,data.get('approval'),data.get('confirmed')))
                    raise ValueError('Unbekannte Datenaustauschaktion.')
                if path.startswith('/api/smart/') or path.startswith('/api/enrichment/'):
                    if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Assistent und Anreicherung nur über Home Assistant Ingress.'},403)
                    action=path.rsplit('/',1)[1]
                    if path.startswith('/api/smart/'):
                        if action=='transcribe':return self.send_json({'transcript':transcribe_wav(base64.b64decode(data['audio'],validate=True))[:2000]})
                        if action=='query':
                            transcript=data.get('text','')
                            db.execute('BEGIN')
                            return self.send_json(dict(smart_assistant.query(db,transcript),transcript=transcript))
                        if action in ('preview','commit'):
                            if action=='preview':db.execute('BEGIN')
                            result=smart_assistant.booking(db,data,action=='commit')
                            db.commit();return self.send_json(result)
                    else:
                        if action=='reference':
                            try:result=enrichment.references(db,data['text'],data['source'],data.get('confirmed'))
                            except (csv.Error, json.JSONDecodeError) as e:raise ValueError('Referenzdatei ungültig.') from e
                        elif action=='tasks':return self.send_json(enrichment.tasks(db,data['ids'],200))
                        elif action in ('preview','commit'):
                            if action=='preview':db.execute('BEGIN')
                            result=enrichment.review(db,data['articles'],action=='commit',data.get('approval'),data.get('confirmed'))
                        elif action=='online':return self.send_json(enrichment.online(db,int(data['item_id']),data['gtin'],data.get('confirmed')))
                        elif action=='ocr':return self.send_json(photo_review.suggestions(db,photo_review.ocr(data['image'])))
                        else:raise ValueError('Unbekannte Anreicherungsaktion.')
                        db.commit();return self.send_json(result)
                    raise ValueError('Unbekannte Assistentenaktion.')
                if path.startswith('/api/warehouse/'):
                    action=path.rsplit('/',1)[1]
                    if action in ('preview','commit'):
                        if action=='preview':db.execute('BEGIN')
                        result=inventory_plus.batch(db,data,action=='commit')
                    else:result=inventory_plus.warehouse_action(db,action,data)
                    db.commit();return self.send_json(result)
                if path.startswith('/api/purchasing/'):
                    action=path.rsplit('/',1)[1]
                    if action=='receipt-preview':
                        if data.get('image') and self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Fotoanalyse nur über Home Assistant Ingress.'},403)
                        text=photo_review.ocr(data['image']) if data.get('image') else data.get('text','')
                        return self.send_json({'text':text,'lines':inventory_plus.receipt_suggestions(db,text)})
                    if action=='document':
                        if self.client_address[0]!='172.30.32.2':return self.send_json({'error':'Belege nur über Home Assistant Ingress.'},403)
                        if data.get('confirmed') is not True:raise ValueError('Upload bestätigen.')
                        raw=base64.b64decode(data['data'],validate=True)
                        if not 0<len(raw)<=8_000_000:raise ValueError('Beleg maximal 8 MB.')
                        if raw.startswith(b'%PDF-'):ext='pdf'
                        elif raw.startswith(b'\xff\xd8\xff'):ext='jpg'
                        elif raw.startswith(b'\x89PNG\r\n\x1a\n'):ext='png'
                        else:raise ValueError('Nur PDF, JPEG oder PNG.')
                        name=uuid.uuid4().hex+'.'+ext;file=PURCHASE_DOCS/name
                        try:
                            file.write_bytes(raw)
                            db.execute('INSERT INTO purchase_documents(order_id,name,stored_name) VALUES(?,?,?)',(int(data['order_id']),workshop.txt(data['name'],'Belegname',200),name))
                            db.commit()
                        except BaseException:file.unlink(missing_ok=True);raise
                        return self.send_json({'ok':True})
                    result=inventory_plus.buy_action(db,action,data);db.commit();return self.send_json(result)
                if path=='/api/photo/local-vision':
                    if self.client_address[0]!='172.30.32.2': return self.send_json({'error':'Bildanalyse nur über Home Assistant Ingress.'},403)
                    try: options=json.loads(Path('/data/options.json').read_text())
                    except OSError: options={}
                    return self.send_json(photo_review.visual_review(db,photo_review.local_vision(data.get('image'),options)))
                if path=='/api/photo/visual':
                    if self.client_address[0]!='172.30.32.2': return self.send_json({'error':'Bildanalyse nur über Home Assistant Ingress.'},403)
                    return self.send_json(photo_review.visual_review(db,data.get('output')))
                if path=='/api/photo/review':
                    if self.client_address[0]!='172.30.32.2': return self.send_json({'error':'Fotoanalyse nur über Home Assistant Ingress.'},403)
                    text=photo_review.ocr(data['image']) if data.get('image') else data.get('text','')
                    return self.send_json(photo_review.suggestions(db,text))
                if path.startswith('/api/tools/') or path.startswith('/api/projects/'):
                    action=path.rsplit('/',1)[1]
                    result=(workshop.tool_action if path.startswith('/api/tools/') else workshop.project_action)(db,action,data)
                    db.commit();return self.send_json(result)
                if path=='/api/stock/correct':
                    result=stock_ops.correction(db,data); db.commit()
                    return self.send_json(result)
                if path=='/api/stock/undo':
                    result=stock_ops.undo(db,data.get('operation_id'),data.get('confirmed')); db.commit()
                    return self.send_json(result)
                if path in ('/api/items/merge-preview','/api/items/merge'):
                    if self.client_address[0]!='172.30.32.2': return self.send_json({'error':'Zusammenführung nur über Home Assistant Ingress.'},403)
                    source,target=int(data['source_id']),int(data['target_id'])
                    if path.endswith('preview'):
                        db.execute('BEGIN')
                        return self.send_json(stock_ops.merge_preview(db,source,target))
                    result=stock_ops.merge(db,source,target,data.get('approval'),data.get('confirmed')); db.commit()
                    return self.send_json(result)
                if path=='/api/items':
                    if not str(data.get('name','')).strip(): raise ValueError('Artikelname fehlt.')
                    cur=db.execute("""INSERT INTO items(name,item_type,manufacturer_id,supplier_id,category_id,model,serial_number,part_number,unit,description,condition,min_stock,photo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (data['name'].strip(),data.get('item_type','Werkzeug'),data.get('manufacturer_id') or None,data.get('supplier_id') or None,data.get('category_id') or None,data.get('model',''),data.get('serial_number',''),data.get('part_number',''),data.get('unit','Stück'),data.get('description',''),data.get('condition','Gut'),minimum(data.get('min_stock',0)),data.get('photo','')))
                    db.execute('UPDATE items SET aliases=?,properties=? WHERE id=?',(catalog_search.aliases(data.get('aliases')),json.dumps(catalog_search.properties(data.get('properties')),ensure_ascii=False),cur.lastrowid))
                    db.commit()
                    return self.send_json({'id':cur.lastrowid},201)
                if path=='/api/locations':
                    name=str(data.get('name','')).strip(); parent=parse_parent(data.get('parent_id'))
                    db.execute('BEGIN IMMEDIATE')
                    validate_parent(db,None,parent,name)
                    token='WDB-LOC-'+uuid.uuid4().hex
                    cur=db.execute('INSERT INTO locations(name,parent_id,description,notes,qr_token,nfc_uid,photo) VALUES(?,?,?,?,?,?,?)',(name,parent,data.get('description',''),data.get('notes',''),token,data.get('nfc_uid','').strip(),data.get('photo','')))
                    db.commit()
                    return self.send_json({'id':cur.lastrowid,'qr_token':token},201)
                if path in ('/api/manufacturers','/api/suppliers','/api/categories'):
                    if not str(data.get('name','')).strip(): raise ValueError('Name fehlt.')
                    if path.endswith('manufacturers'): cur=db.execute('INSERT INTO manufacturers(name,website,notes) VALUES(?,?,?)',(data['name'].strip(),data.get('website',''),data.get('notes','')))
                    elif path.endswith('suppliers'): cur=db.execute('INSERT INTO suppliers(name,website,email,phone,notes) VALUES(?,?,?,?,?)',(data['name'].strip(),data.get('website',''),data.get('email',''),data.get('phone',''),data.get('notes','')))
                    else: cur=db.execute('INSERT INTO categories(name) VALUES(?)',(data['name'].strip(),))
                    return self.send_json({'id':cur.lastrowid},201)
                if path=='/api/stock':
                    iid,lid,delta=int(data['item_id']),int(data['location_id']),float(data['delta'])
                    if not math.isfinite(delta) or delta==0: raise ValueError('Gültige Menge ungleich 0 erforderlich.')
                    db.execute('BEGIN IMMEDIATE')
                    if not db.execute('SELECT 1 FROM items WHERE id=?',(iid,)).fetchone() or not db.execute('SELECT 1 FROM locations WHERE id=?',(lid,)).fetchone(): raise ValueError('Artikel oder Lagerort nicht gefunden.')
                    old=db.execute('SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?',(iid,lid)).fetchone(); new=(old['quantity'] if old else 0)+delta
                    if not math.isfinite(new) or new < 0: raise ValueError('Bestand am gewählten Lagerort reicht nicht aus oder Menge ungültig.')
                    db.execute('INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity',(iid,lid,max(0,new)))
                    stock_ops.record(db,stock_ops.operation(db,'Bestandsbuchung'),iid,lid,old['quantity'] if old else 0,new,str(data.get('reason',''))[:300])
                    db.commit()
                    return self.send_json({'quantity':max(0,new)},201)
                if path=='/api/stock/transfer':
                    iid=int(data['item_id']); src=int(data['from_location_id']); dst=int(data['to_location_id']); amount=float(data['quantity'])
                    db.execute('BEGIN IMMEDIATE')
                    if src==dst or not math.isfinite(amount) or amount<=0: raise ValueError('Bitte unterschiedliche Lagerorte und eine Menge größer 0 wählen.')
                    a=db.execute('SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?',(iid,src)).fetchone()
                    if not a or a['quantity']<amount: raise ValueError('Am Ausgangslagerort ist nicht genug Bestand vorhanden.')
                    b=db.execute('SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?',(iid,dst)).fetchone()
                    if not math.isfinite((b['quantity'] if b else 0)+amount): raise ValueError('Ungültiger Zielbestand.')
                    db.execute('UPDATE item_locations SET quantity=? WHERE item_id=? AND location_id=?',(a['quantity']-amount,iid,src))
                    db.execute('INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity',(iid,dst,(b['quantity'] if b else 0)+amount))
                    reason='Umbuchung: '+str(data.get('reason','')).strip()
                    oid=stock_ops.operation(db,'Umbuchung')
                    stock_ops.record(db,oid,iid,src,a['quantity'],a['quantity']-amount,reason+' → '+str(dst))
                    stock_ops.record(db,oid,iid,dst,b['quantity'] if b else 0,(b['quantity'] if b else 0)+amount,reason+' ← '+str(src))
                    db.commit()
                    return self.send_json({'ok':True},201)
                if path=='/api/search/voice':
                    transcript=transcribe_wav(base64.b64decode(data.get('audio',''),validate=True))
                    if not transcript: raise ValueError('Keine Sprache erkannt.')
                    return self.send_json({'transcript':transcript})
                if path=='/api/voice/preview':
                    audio=base64.b64decode(data.get('audio',''),validate=True)
                    transcript=transcribe_wav(audio)
                    if not transcript: raise ValueError('Keine Sprache erkannt. Bitte deutlicher sprechen und erneut versuchen.')
                    admin=voice_admin_preview(db,transcript)
                    return self.send_json({'transcript':transcript,'items':voice_preview(db,transcript),'manufacturers':admin['manufacturers'],'locations':admin['locations']})
                if path=='/api/voice/commit':
                    entries=data.get('items',[])
                    makers=data.get('manufacturers',[]); locations=data.get('locations',[])
                    if not isinstance(entries,list) or len(entries)>5 or not isinstance(makers,list) or not isinstance(locations,list) or len(makers)>10 or len(locations)>20 or not (entries or makers or locations): raise ValueError('Bitte mindestens eine gültige Sprachaktion prüfen und bestätigen.')
                    db.execute('BEGIN IMMEDIATE')
                    oid=stock_ops.operation(db,'Sprachbuchung') if entries else None
                    results=[]
                    created_makers=[]; created_locations=[]; location_ids={}
                    for maker in makers:
                        name=str(maker.get('name','')).strip()
                        if not name: raise ValueError('Herstellername fehlt.')
                        existing=db.execute('SELECT id FROM manufacturers WHERE lower(name)=lower(?)',(name,)).fetchone()
                        if existing: raise ValueError('Der Hersteller „'+name+'“ existiert bereits. Bitte aus der Liste auswählen oder die Neuanlage entfernen.')
                        cur=db.execute('INSERT INTO manufacturers(name,website,notes) VALUES(?,?,?)',(name,'','Über Spracheingabe angelegt.'))
                        created_makers.append({'id':cur.lastrowid,'name':name})
                    for loc in locations:
                        name=str(loc.get('name','')).strip(); key=str(loc.get('key','')).strip()
                        if not name or not key or key in location_ids: raise ValueError('Ungültiger neuer Lagerort.')
                        parent_id=int(loc.get('parent_id') or 0) or None
                        parent_key=str(loc.get('parent_key') or '')
                        if parent_key:
                            if parent_key not in location_ids: raise ValueError('Die Lagerort-Hierarchie ist fehlerhaft: übergeordneter neuer Lagerort fehlt.')
                            parent_id=location_ids[parent_key]
                        if parent_id and not db.execute('SELECT 1 FROM locations WHERE id=?',(parent_id,)).fetchone() and parent_id not in location_ids.values(): raise ValueError('Übergeordneter Lagerort existiert nicht.')
                        duplicate=db.execute('SELECT 1 FROM locations WHERE lower(name)=lower(?) AND parent_id IS ?',(name,parent_id)).fetchone()
                        if duplicate: raise ValueError('Der Lagerort „'+name+'“ existiert unter diesem übergeordneten Lagerort bereits.')
                        token='WDB-LOC-'+uuid.uuid4().hex
                        cur=db.execute('INSERT INTO locations(name,parent_id,description,notes,qr_token,nfc_uid,photo) VALUES(?,?,?,?,?,?,?)',(name,parent_id,'','Über Spracheingabe angelegt.',token,'',''))
                        location_ids[key]=cur.lastrowid
                        created_locations.append({'id':cur.lastrowid,'name':name,'parent_id':parent_id,'qr_token':token})
                    for entry in entries:
                        name=str(entry.get('name','')).strip()
                        quantity=float(entry.get('quantity') or 0)
                        direction=entry.get('direction')
                        location_id=int(entry.get('location_id') or 0)
                        if not math.isfinite(quantity) or quantity<=0 or direction not in ('in','out') or not db.execute('SELECT 1 FROM locations WHERE id=?',(location_id,)).fetchone():
                            raise ValueError('Bei jedem Artikel müssen Name, Menge, Zugang/Entnahme und Lagerort angegeben sein.')
                        item_id=int(entry.get('item_id') or 0)
                        if item_id:
                            item=db.execute('SELECT id,unit FROM items WHERE id=?',(item_id,)).fetchone()
                            if not item: raise ValueError('Ein ausgewählter Artikel existiert nicht mehr.')
                        else:
                            if entry.get('create_new') is not True: raise ValueError('Unbekannter Artikel: Bitte die Neuanlage ausdrücklich auswählen.')
                            if not name: raise ValueError('Name für einen neuen Artikel fehlt.')
                            if db.execute('SELECT 1 FROM items WHERE lower(name)=lower(?)',(name,)).fetchone(): raise ValueError('Der Artikel „'+name+'“ existiert bereits. Bitte den vorhandenen Artikel auswählen.')
                            manufacturer_id=int(entry.get('manufacturer_id') or 0) or None
                            if manufacturer_id and not db.execute('SELECT 1 FROM manufacturers WHERE id=?',(manufacturer_id,)).fetchone(): raise ValueError('Der ausgewählte Hersteller existiert nicht mehr.')
                            cur=db.execute("INSERT INTO items(name,item_type,manufacturer_id,unit,description) VALUES(?,?,?,?,?)",(name,'Verbrauchsmaterial',manufacturer_id,str(entry.get('unit') or 'Stück'),'Über Spracheingabe angelegt.'))
                            item_id=cur.lastrowid
                            item={'id':item_id,'unit':str(entry.get('unit') or 'Stück')}
                        delta=quantity if direction=='in' else -quantity
                        old=db.execute('SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?',(item_id,location_id)).fetchone()
                        new=(old['quantity'] if old else 0)+delta
                        if not math.isfinite(new) or new < 0: raise ValueError('Entnahme für „'+name+'“ überschreitet den Bestand am gewählten Lagerort.')
                        db.execute('INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity',(item_id,location_id,max(0,new)))
                        stock_ops.record(db,oid,item_id,location_id,old['quantity'] if old else 0,new,'Sprachbuchung: '+str(data.get('transcript',''))[:240])
                        results.append({'item_id':item_id,'name':name or db.execute('SELECT name FROM items WHERE id=?',(item_id,)).fetchone()['name'],'quantity':quantity,'direction':direction})
                    db.commit()
                    return self.send_json({'ok':True,'booked':results,'manufacturers':created_makers,'locations':created_locations},201)
                if path=='/api/nextcloud/test':
                    dav_request('MKCOL','')
                    return self.send_json({'ok':True,'message':'Nextcloud WebDAV erreichbar.'})
                if path=='/api/settings':
                    for key in ('nextcloud_url','nextcloud_user','nextcloud_password','nextcloud_folder'):
                        if key in data: db.execute('INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(data[key]).strip()))
                    return self.send_json({'ok':True})
                if path=='/api/nextcloud/document':
                    iid=int(data['item_id']); item=db.execute('SELECT name,manufacturer_id FROM items WHERE id=?',(iid,)).fetchone()
                    if not item: raise ValueError('Artikel nicht gefunden.')
                    raw=base64.b64decode(data['data'],validate=True)
                    if len(raw)>12_000_000: raise ValueError('Dokument ist größer als 12 MB.')
                    maker=db.execute('SELECT name FROM manufacturers WHERE id=?',(item['manufacturer_id'],)).fetchone() if item['manufacturer_id'] else None
                    safe_segment=lambda value: re.sub(r'[^A-Za-z0-9._ -]','_',str(value)).replace('..','_').strip(' .')[:80] or 'Unbenannt'
                    folder='Hersteller/'+safe_segment(maker['name'] if maker else 'Ohne Hersteller')+'/'+safe_segment(item['name'])
                    ensure_dav_folder(folder)
                    fname=re.sub(r'[^A-Za-z0-9._ -]','_',Path(data.get('name','Dokument')).name)[:120] or 'Dokument'
                    davpath=folder+'/'+uuid.uuid4().hex[:8]+'_'+fname
                    dav_request('PUT',davpath,raw,data.get('content_type','application/octet-stream'))
                    cur=db.execute('INSERT INTO item_documents(item_id,name,doc_type,webdav_path,content_type,size) VALUES(?,?,?,?,?,?)',(iid,fname,data.get('doc_type','Sonstiges'),davpath,data.get('content_type',''),len(raw)))
                    return self.send_json({'id':cur.lastrowid,'name':fname,'webdav_path':davpath},201)
                if path=='/api/media':
                    raw=base64.b64decode(data['data'],validate=True)
                    if len(raw)>8_000_000: raise ValueError('Bild ist größer als 8 MB.')
                    ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp','image/gif':'gif'}.get(data.get('content_type'),'jpg')
                    name=uuid.uuid4().hex+'.'+ext; (UPLOADS/name).write_bytes(raw)
                    return self.send_json({'url':'media/'+name},201)
        except (KeyError,ValueError,TypeError,OverflowError,sqlite3.IntegrityError) as e: return self.send_json({'error':str(e)},400)
        return self.send_json({'error':'Nicht gefunden'},404)
    def do_PUT(self):
        path=urlparse(self.path).path
        try:
            d=body(self)
            if not isinstance(d,dict): raise ValueError('JSON-Objekt erforderlich.')
            with connect() as db:
                m=re.fullmatch(r'/api/items/(\d+)',path)
                if m:
                    iid=int(m.group(1)); db.execute('BEGIN IMMEDIATE')
                    old=db.execute('SELECT unit FROM items WHERE id=?',(iid,)).fetchone()
                    if old and old['unit']!=d.get('unit','Stück') and (db.execute('SELECT 1 FROM loans WHERE item_id=? AND returned_at IS NULL',(iid,)).fetchone() or db.execute('SELECT 1 FROM project_materials WHERE item_id=?',(iid,)).fetchone() or db.execute('SELECT 1 FROM purchase_lines WHERE item_id=?',(iid,)).fetchone() or db.execute('SELECT 1 FROM supplier_offers WHERE item_id=?',(iid,)).fetchone()): raise ValueError('Einheit wird durch Ausleihe oder Projekt verwendet.')
                    cur=db.execute("""UPDATE items SET name=?,item_type=?,manufacturer_id=?,supplier_id=?,category_id=?,model=?,serial_number=?,part_number=?,unit=?,description=?,condition=?,min_stock=?,photo=? WHERE id=?""",
                      (d['name'].strip(),d.get('item_type','Werkzeug'),d.get('manufacturer_id') or None,d.get('supplier_id') or None,d.get('category_id') or None,d.get('model',''),d.get('serial_number',''),d.get('part_number',''),d.get('unit','Stück'),d.get('description',''),d.get('condition','Gut'),minimum(d.get('min_stock',0)),d.get('photo',''),iid))
                    if not cur.rowcount: return self.send_json({'error':'Artikel nicht gefunden'},404)
                    if 'aliases' in d: db.execute('UPDATE items SET aliases=? WHERE id=?',(catalog_search.aliases(d['aliases']),iid))
                    if 'properties' in d: db.execute('UPDATE items SET properties=? WHERE id=?',(json.dumps(catalog_search.properties(d['properties']),ensure_ascii=False),iid))
                    db.commit()
                    return self.send_json({'ok':True})
                m=re.fullmatch(r'/api/locations/(\d+)',path)
                if m:
                    lid=int(m.group(1))
                    db.execute('BEGIN IMMEDIATE')
                    old=db.execute('SELECT * FROM locations WHERE id=?',(lid,)).fetchone()
                    if not old: return self.send_json({'error':'Lagerort nicht gefunden'},404)
                    parent=parse_parent(d.get('parent_id',old['parent_id']))
                    name=d.get('name',old['name']).strip()
                    validate_parent(db,lid,parent,name)
                    uid=d.get('nfc_uid',old['nfc_uid']).strip()
                    db.execute('UPDATE locations SET name=?,parent_id=?,description=?,notes=?,nfc_uid=?,photo=? WHERE id=?',(name,parent,d.get('description',old['description']),d.get('notes',old['notes']),uid,d.get('photo',old['photo']),lid))
                    db.commit()
                    return self.send_json({'ok':True})
                m=re.fullmatch(r'/api/locations/(\d+)/move',path)
                if m:
                    if 'parent_id' not in d or 'expected_parent_id' not in d: raise ValueError('Ziel und bisheriger Oberort erforderlich.')
                    db.execute('BEGIN IMMEDIATE')
                    result=move_location(db,int(m.group(1)),d['parent_id'],d['expected_parent_id'])
                    db.commit()
                    return self.send_json(result)
                m=re.fullmatch(r'/api/manufacturers/(\d+)',path)
                if m:
                    cur=db.execute('UPDATE manufacturers SET name=?,website=?,notes=? WHERE id=?',(d['name'].strip(),d.get('website',''),d.get('notes',''),int(m.group(1))))
                    if not cur.rowcount: return self.send_json({'error':'Hersteller nicht gefunden'},404)
                    return self.send_json({'ok':True})
                m=re.fullmatch(r'/api/suppliers/(\d+)',path)
                if m:
                    cur=db.execute('UPDATE suppliers SET name=?,website=?,email=?,phone=?,notes=? WHERE id=?',(d['name'].strip(),d.get('website',''),d.get('email',''),d.get('phone',''),d.get('notes',''),int(m.group(1))))
                    if not cur.rowcount: return self.send_json({'error':'Lieferant nicht gefunden'},404)
                    return self.send_json({'ok':True})
        except (KeyError,ValueError,TypeError,OverflowError,sqlite3.IntegrityError) as e: return self.send_json({'error':str(e)},400)
        return self.send_json({'error':'Nicht gefunden'},404)
    def do_DELETE(self):
        path=urlparse(self.path).path
        try:
            with connect() as db:
                db.execute('BEGIN IMMEDIATE')
                m=re.fullmatch(r'/api/items/(\d+)',path)
                if m:
                    iid=int(m.group(1))
                    if db.execute('SELECT COALESCE(SUM(quantity),0) FROM item_locations WHERE item_id=?',(iid,)).fetchone()[0]!=0: return self.send_json({'error':'Artikel hat noch Bestand. Bestand zuerst ausbuchen.'},409)
                    if db.execute('SELECT 1 FROM stock_movements WHERE item_id=?',(iid,)).fetchone(): return self.send_json({'error':'Artikel besitzt Buchungshistorie; Zusammenführung statt Löschen verwenden.'},409)
                    db.execute('DELETE FROM items WHERE id=?',(iid,)); return self.send_json({'ok':True})
                m=re.fullmatch(r'/api/locations/(\d+)',path)
                if m:
                    lid=int(m.group(1))
                    if db.execute('SELECT 1 FROM locations WHERE parent_id=?',(lid,)).fetchone(): return self.send_json({'error':'Lagerort hat Unterlagerorte. Erst diese verschieben oder löschen.'},409)
                    if db.execute('SELECT 1 FROM item_locations WHERE location_id=? AND quantity<>0',(lid,)).fetchone(): return self.send_json({'error':'Lagerort enthält noch Bestand.'},409)
                    if db.execute('SELECT 1 FROM stock_movements WHERE location_id=?',(lid,)).fetchone(): return self.send_json({'error':'Lagerort besitzt Buchungshistorie und kann nicht gelöscht werden.'},409)
                    db.execute('DELETE FROM locations WHERE id=?',(lid,)); return self.send_json({'ok':True})
                m=re.fullmatch(r'/api/items/(\d+)/documents/(\d+)',path)
                if m:
                    # Dokumentmetadaten löschen, Datei in Nextcloud bleibt bewusst erhalten.
                    db.execute('DELETE FROM item_documents WHERE item_id=? AND id=?',(int(m.group(1)),int(m.group(2)))); return self.send_json({'ok':True})
        except sqlite3.IntegrityError as e: return self.send_json({'error':str(e)},400)
        return self.send_json({'error':'Nicht gefunden'},404)
    def log_message(self,fmt,*args): print('WerkstattDB:',fmt%args,flush=True)

if __name__=='__main__':
    try:
        if backup_ops.apply_pending(DB_PATH,DATA):print('WerkstattDB: Sicherung wiederhergestellt.',flush=True)
    except (ValueError,sqlite3.Error,OSError) as exc:print('WerkstattDB: Wiederherstellung nicht angewendet:',exc,flush=True)
    init_db()
    backup_ops.start_daily(DB_PATH,DATA)
    from assist_readonly import start_assist
    try:
        from visual_review import VisualReview
        options=json.loads(Path('/data/options.json').read_text())
        if options.get('apple_preview_enabled') and options.get('assist_enabled'):
            VISUAL_REVIEW=VisualReview(DB_PATH,options.get('apple_booking_enabled',False))
        start_assist(DB_PATH,options=options,visual_review=VISUAL_REVIEW)
        ha_status.start(DB_PATH,options)
    except (OSError, ValueError) as exc:
        print('Assist konnte nicht gestartet werden:', type(exc).__name__, flush=True)
    ThreadingHTTPServer(('0.0.0.0',8099),Handler).serve_forever()
