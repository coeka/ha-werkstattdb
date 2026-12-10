#!/usr/bin/env python3
"""Lokales Backend für HA WerkstattDB."""
import json
import re
import sqlite3
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

DATA = Path('/config')
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / 'werkstattdb.db'
STATIC = Path('/app/static')


def connect():
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA busy_timeout=15000')
    return con


def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS manufacturers (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, website TEXT DEFAULT '', notes TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS locations (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent_id INTEGER REFERENCES locations(id) ON DELETE SET NULL,
          description TEXT DEFAULT '', notes TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS items (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, item_type TEXT NOT NULL DEFAULT 'Werkzeug',
          manufacturer_id INTEGER REFERENCES manufacturers(id) ON DELETE SET NULL,
          model TEXT DEFAULT '', serial_number TEXT DEFAULT '', part_number TEXT DEFAULT '',
          unit TEXT NOT NULL DEFAULT 'Stück', description TEXT DEFAULT '', condition TEXT DEFAULT 'Gut',
          min_stock REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS item_locations (
          item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
          location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
          quantity REAL NOT NULL DEFAULT 0, PRIMARY KEY(item_id, location_id)
        );
        CREATE TABLE IF NOT EXISTS stock_movements (
          id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
          location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
          delta REAL NOT NULL, reason TEXT DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)


def body(handler):
    length = int(handler.headers.get('Content-Length', '0'))
    if length > 1_000_000:
        raise ValueError('Anfrage zu groß')
    return json.loads(handler.rfile.read(length) or b'{}')


def location_rows(db):
    rows = [dict(r) for r in db.execute('SELECT * FROM locations')]
    by_id = {r['id']: r for r in rows}
    def path_for(row, seen=None):
        seen = set() if seen is None else seen
        if row['id'] in seen:
            return row['name']
        seen.add(row['id'])
        parent = by_id.get(row['parent_id'])
        return path_for(parent, seen) + ' › ' + row['name'] if parent else row['name']
    for row in rows:
        row['full_path'] = path_for(row)
    return sorted(rows, key=lambda x: x['full_path'].casefold())


class Handler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ('/', '/index.html'):
            raw = (STATIC / 'index.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == '/manifest.webmanifest':
            raw = (STATIC / 'manifest.webmanifest').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'application/manifest+json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == '/icon.svg':
            raw = (STATIC / 'icon.svg').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'image/svg+xml')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        static_files = {
            '/styles.css': ('styles.css', 'text/css; charset=utf-8'),
            '/app.js': ('app.js', 'application/javascript; charset=utf-8'),
            '/sw.js': ('sw.js', 'application/javascript; charset=utf-8'),
        }
        if path in static_files:
            filename, content_type = static_files[path]
            raw = (STATIC / filename).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            if path == '/sw.js':
                self.send_header('Service-Worker-Allowed', './')
                self.send_header('Cache-Control', 'no-cache')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == '/api/health':
            self.send_json({'ok': True})
            return
        with connect() as db:
            if path == '/api/items':
                rows = db.execute("""SELECT i.*, m.name manufacturer,
                  COALESCE((SELECT SUM(quantity) FROM item_locations il WHERE il.item_id=i.id),0) stock
                  FROM items i LEFT JOIN manufacturers m ON m.id=i.manufacturer_id ORDER BY i.name""").fetchall()
                self.send_json([dict(r) for r in rows]); return
            if path == '/api/locations':
                self.send_json(location_rows(db)); return
            if path == '/api/manufacturers':
                rows = db.execute('SELECT * FROM manufacturers ORDER BY name').fetchall()
                self.send_json([dict(r) for r in rows]); return
            if path == '/api/stock':
                rows = db.execute("""SELECT sm.*, i.name item_name, l.name location_name
                    FROM stock_movements sm JOIN items i ON i.id=sm.item_id
                    JOIN locations l ON l.id=sm.location_id ORDER BY sm.id DESC LIMIT 100""").fetchall()
                self.send_json([dict(r) for r in rows]); return
        self.send_json({'error':'Nicht gefunden'}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = body(self)
            with connect() as db:
                if path == '/api/items':
                    cur = db.execute("""INSERT INTO items(name,item_type,manufacturer_id,model,serial_number,part_number,unit,description,condition,min_stock)
                      VALUES(?,?,?,?,?,?,?,?,?,?)""", (data['name'].strip(), data.get('item_type','Werkzeug'), data.get('manufacturer_id') or None,
                      data.get('model',''), data.get('serial_number',''), data.get('part_number',''), data.get('unit','Stück'),
                      data.get('description',''), data.get('condition','Gut'), float(data.get('min_stock',0))))
                    self.send_json({'id':cur.lastrowid}, 201); return
                if path == '/api/locations':
                    name = data['name'].strip()
                    parent_id = data.get('parent_id') or None
                    if parent_id and not db.execute('SELECT 1 FROM locations WHERE id=?',(parent_id,)).fetchone():
                        raise ValueError('Übergeordneter Lagerort existiert nicht')
                    cur = db.execute('INSERT INTO locations(name,parent_id,description,notes) VALUES(?,?,?,?)',
                      (name, parent_id, data.get('description',''), data.get('notes','')))
                    self.send_json({'id':cur.lastrowid}, 201); return
                if path == '/api/manufacturers':
                    cur = db.execute('INSERT INTO manufacturers(name,website,notes) VALUES(?,?,?)',
                      (data['name'].strip(), data.get('website','').strip(), data.get('notes','')))
                    self.send_json({'id':cur.lastrowid}, 201); return
                if path == '/api/stock':
                    item_id, location_id, delta = int(data['item_id']), int(data['location_id']), float(data['delta'])
                    if not db.execute('SELECT 1 FROM items WHERE id=?',(item_id,)).fetchone(): raise ValueError('Artikel nicht gefunden')
                    if not db.execute('SELECT 1 FROM locations WHERE id=?',(location_id,)).fetchone(): raise ValueError('Lagerort nicht gefunden')
                    old = db.execute('SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?',(item_id,location_id)).fetchone()
                    new_qty = (old['quantity'] if old else 0) + delta
                    if new_qty < 0: raise ValueError('Bestand kann nicht negativ werden')
                    db.execute('INSERT INTO item_locations(item_id,location_id,quantity) VALUES(?,?,?) ON CONFLICT(item_id,location_id) DO UPDATE SET quantity=excluded.quantity',(item_id,location_id,new_qty))
                    db.execute('INSERT INTO stock_movements(item_id,location_id,delta,reason) VALUES(?,?,?,?)',(item_id,location_id,delta,data.get('reason','')))
                    self.send_json({'quantity':new_qty}, 201); return
        except (KeyError, ValueError, TypeError, sqlite3.IntegrityError) as exc:
            self.send_json({'error':str(exc)}, 400); return
        self.send_json({'error':'Nicht gefunden'}, 404)

    def do_PUT(self):
        path = urlparse(self.path).path
        try:
            data = body(self)
            match = re.fullmatch(r'/api/manufacturers/(\d+)', path)
            if match:
                with connect() as db:
                    cur = db.execute('UPDATE manufacturers SET name=?, website=?, notes=? WHERE id=?',
                      (data['name'].strip(), data.get('website','').strip(), data.get('notes',''), int(match.group(1))))
                    if not cur.rowcount: self.send_json({'error':'Hersteller nicht gefunden'},404); return
                self.send_json({'ok':True}); return
            match = re.fullmatch(r'/api/items/(\d+)', path)
            if match:
                with connect() as db:
                    cur = db.execute("""UPDATE items SET name=?,item_type=?,manufacturer_id=?,model=?,serial_number=?,
                      part_number=?,unit=?,description=?,condition=?,min_stock=? WHERE id=?""",
                      (data['name'].strip(),data.get('item_type','Werkzeug'),data.get('manufacturer_id') or None,
                       data.get('model',''),data.get('serial_number',''),data.get('part_number',''),
                       data.get('unit','Stück'),data.get('description',''),data.get('condition','Gut'),
                       float(data.get('min_stock',0)),int(match.group(1))))
                    if not cur.rowcount: self.send_json({'error':'Artikel nicht gefunden'},404); return
                self.send_json({'ok':True}); return
        except (KeyError, ValueError, TypeError, sqlite3.IntegrityError) as exc:
            self.send_json({'error':str(exc)},400); return
        self.send_json({'error':'Nicht gefunden'},404)

    def log_message(self, fmt, *args):
        print('WerkstattDB:', fmt % args, flush=True)


if __name__ == '__main__':
    init_db()
    ThreadingHTTPServer(('0.0.0.0', 8099), Handler).serve_forever()
