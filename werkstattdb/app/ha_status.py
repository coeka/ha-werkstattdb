"""Opt-in token-protected aggregate read-only Home Assistant status service."""
import hmac
import json
import sqlite3
import threading
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

def summary(db):
    today=date.today().isoformat()
    result={}
    for key,sql,args in (
        ("articles","SELECT COUNT(*) FROM items",()),
        ("low_stock","SELECT COUNT(*) FROM items i WHERE i.min_stock>COALESCE((SELECT SUM(quantity) FROM item_locations WHERE item_id=i.id),0)",()),
        ("loans_open","SELECT COUNT(*) FROM loans WHERE returned_at IS NULL",()),
        ("loans_overdue","SELECT COUNT(*) FROM loans WHERE returned_at IS NULL AND due_date<?",(today,)),
        ("maintenance_due","SELECT COUNT(*) FROM maintenance WHERE next_date<=?",(today,)),
        ("tools_unavailable","SELECT COUNT(*) FROM items WHERE condition IN ('Defekt','In Reparatur','Fehlt','Ausgemustert')",()),
        ("projects_open","SELECT COUNT(*) FROM projects WHERE status='offen'",())
    ): result[key]=db.execute(sql,args).fetchone()[0]
    return result

def start(db_path,options,address=("0.0.0.0",8101)):
    if not options.get("ha_status_enabled",False): return None
    token=options.get("ha_status_token","")
    if not isinstance(token,str) or not token.isascii() or len(token)<32: print("HA-Status deaktiviert: Token muss mindestens 32 ASCII-Zeichen enthalten.",flush=True);return None
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(10)
        def do_GET(self):
            if not hmac.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+token).encode()):return self.send_error(401)
            if urlparse(self.path).path!="/status":return self.send_error(404)
            try:
                with closing(sqlite3.connect(Path(db_path).as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
                    db.execute("BEGIN");data=json.dumps(summary(db)).encode()
                self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
            except sqlite3.Error:self.send_error(503)
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(address,Handler);threading.Thread(target=server.serve_forever,daemon=True).start();return server
