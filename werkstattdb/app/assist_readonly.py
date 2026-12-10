"""Opt-in, token-protected read-only Assist endpoint."""
import hmac
import json
import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

def lookup(db_path, query):
    query = query.strip().casefold()
    if not query or len(query) > 200:
        return "Bitte nenne einen Artikel."
    with closing(sqlite3.connect(Path(db_path).as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        rows = db.execute("""SELECT i.name, i.unit, COALESCE(SUM(l.quantity),0)
            FROM items i LEFT JOIN item_locations l ON l.item_id=i.id
            GROUP BY i.id ORDER BY i.name""").fetchall()
    exact = [r for r in rows if r[0].casefold() == query]
    matches = exact or [r for r in rows if query in r[0].casefold()]
    if not matches:
        return "Kein passender Artikel gefunden."
    if len(matches) != 1:
        return "Mehrere Artikel gefunden: " + ", ".join(r[0] for r in matches[:5]) + ". Bitte genauer angeben."
    name, unit, quantity = matches[0]
    return f"Bestand {name}: {quantity:g} {unit}."

def start_assist(db_path):
    options = json.loads(Path("/data/options.json").read_text())
    token = options.get("assist_token", "")
    if not options.get("assist_enabled", False):
        return
    if len(token) < 32 or not token.isascii():
        print("Assist deaktiviert: Token muss mindestens 32 ASCII-Zeichen enthalten.", flush=True)
        return
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), ("Bearer " + token).encode()):
                self.send_error(401)
                return
            url = urlparse(self.path)
            if url.path != "/stock":
                self.send_error(404)
                return
            try:
                speech = lookup(db_path, parse_qs(url.query).get("q", [""])[0])
                status = 200
            except sqlite3.Error:
                speech, status = "Bestand derzeit nicht verfügbar.", 503
            data = json.dumps({"speech": speech}, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("0.0.0.0", 8100), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("Assist: lesender interner Dienst gestartet.", flush=True)
