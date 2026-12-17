"""Token-protected internal Assist endpoint; booking separately opt-in."""
import hmac
import json
import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

def lookup(db_path, query):
    from catalog_search import search, norm
    query = query.strip()
    if not query or len(query) > 250:
        return "Bitte nenne einen Artikel."
    with closing(sqlite3.connect(Path(db_path).as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("BEGIN")
        matches = search(db, query)
    exact = [r for r in matches if norm(r["name"]) == norm(query)]
    matches = exact or matches
    if not matches:
        return "Kein passender Artikel gefunden."
    if len(matches) != 1:
        return "Mehrere Artikel gefunden: " + ", ".join(r["name"] for r in matches[:5]) + ". Bitte genauer angeben."
    r=matches[0]
    speech=f"Bestand {r['name']}: {r['stock']:g} {r['unit']}."
    places=[p for p in r["locations"] if p["quantity"]>0]
    if places:
        speech+=" Lagerorte: "+ "; ".join(f"{p['full_path']}, {p['quantity']:g} {r['unit']}" for p in places[:8])+"."
    return speech

def start_assist(db_path, options=None, address=("0.0.0.0", 8100), visual_review=None):
    if options is None:
        options = json.loads(Path("/data/options.json").read_text())
    token = options.get("assist_token", "")
    if not options.get("assist_enabled", False):
        return
    if len(token) < 32 or not token.isascii():
        print("Assist deaktiviert: Token muss mindestens 32 ASCII-Zeichen enthalten.", flush=True)
        return
    from apple_preview import instructions, preview, Sessions, spoken_preview
    from apple_booking import make_plan, plan_speech, book
    import secrets
    import re
    sessions = Sessions()
    dialog_lock = threading.Lock()
    booking_enabled = options.get("apple_booking_enabled", False)
    from apple_dialog import Dialog
    dialog = Dialog(db_path, booking_enabled)
    def preview_response(value, key):
        return dict(value, session=key, speech=spoken_preview(value), booking_enabled=booking_enabled, correction_context={"artikel":[a["fields"] for a in value["articles"]]})
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(15)
        def authorized(self):
            return hmac.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode())
        def send_json(self, value, status=200):
            data = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_POST(self):
            if not self.authorized():
                self.send_error(401)
                return
            if not options.get("apple_preview_enabled", False):
                self.send_error(404)
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 32768:
                    raise ValueError("Anfrage zu groß oder leer.")
                if "application/json" not in self.headers.get("Content-Type", ""):
                    raise ValueError("JSON erforderlich.")
                payload = json.loads(self.rfile.read(n))
                if not isinstance(payload, dict):
                    raise ValueError("JSON-Objekt erforderlich.")
                path = urlparse(self.path).path
                if path == "/apple/dialog":
                    event = payload.get("event")
                    if event == "visual" and visual_review is not None:
                        self.send_json(visual_review.submit(payload.get("text"),payload.get("output")))
                    elif event == "start":
                        self.send_json(dialog.start())
                    elif event == "turn":
                        self.send_json(dialog.turn(payload))
                    elif event == "cancel":
                        self.send_json(dialog.cancel(payload.get("session")))
                    else:
                        raise ValueError("Unbekanntes Dialogereignis.")
                elif path == "/apple/preview":
                    value = preview(db_path, payload.get("original"), payload.get("output"))
                    key = sessions.put(value)
                    self.send_json(preview_response(value, key))
                elif path == "/apple/revise":
                    key = payload.get("session")
                    if not isinstance(key, str) or len(key) > 100:
                        raise ValueError("Ungültige Sitzung.")
                    previous = sessions.get(key)
                    if previous is None:
                        self.send_json({"error":"Sitzung abgelaufen."}, 404)
                        return
                    value = preview(db_path, payload.get("original"), payload.get("output"))
                    with dialog_lock:
                        if sessions.get(key) is not previous:
                            raise ValueError("Sitzung wurde geändert.")
                        sessions.replace(key, value)
                    self.send_json(preview_response(value, key))
                elif path in ("/apple/prepare", "/apple/commit"):
                    if not booking_enabled:
                        self.send_json({"error":"Buchung deaktiviert.", "speech":"Buchung ist deaktiviert."}, 403)
                        return
                    key = payload.get("session")
                    if not isinstance(key, str) or len(key)>100:
                        raise ValueError("Ungültige Sitzung.")
                    with dialog_lock:
                        value = sessions.get(key)
                        if value is None:
                            raise ValueError("Sitzung abgelaufen. Keine erneute Buchung ohne neue Vorschau.")
                        if path == "/apple/prepare":
                            rows, blockers = make_plan(value)
                            if blockers:
                                sessions.replace(key, {k:v for k,v in value.items() if k not in ("plan","approval")})
                                self.send_json({"status":"needs_correction","questions":blockers,"speech":" ".join(blockers)})
                                return
                            approval = secrets.token_urlsafe(24)
                            sessions.replace(key, dict(value, plan=rows, approval=approval))
                            self.send_json({"status":"awaiting_confirmation","session":key,"approval":approval,"speech":plan_speech(rows)})
                        else:
                            confirmation = payload.get("confirmation")
                            approval = payload.get("approval")
                            if not isinstance(confirmation,str) or " ".join(re.sub(r"[,.!]", " ", confirmation.strip().casefold()).split()) != "ja buchen":
                                raise ValueError("Ausdrückliche Bestätigung Ja buchen fehlt.")
                            if not isinstance(approval,str) or not value.get("approval") or not hmac.compare_digest(approval,value["approval"]):
                                raise ValueError("Freigabe ungültig. Bitte neue Vorschau prüfen.")
                            result = book(db_path,value["plan"])
                            sessions.cancel(key)
                            self.send_json(result)
                elif path in ("/apple/session", "/apple/cancel"):
                    key = payload.get("session")
                    if not isinstance(key, str) or len(key) > 100:
                        raise ValueError("Ungültige Sitzung.")
                    if path.endswith("/cancel"):
                        with dialog_lock:
                            sessions.cancel(key)
                        self.send_json({"ok": True})
                    else:
                        value = sessions.get(key)
                        self.send_json({k:v for k,v in value.items() if k not in ("plan","approval")} if value else {"error":"Sitzung abgelaufen."}, 200 if value else 404)
                else:
                    self.send_error(404)
            except (ValueError, UnicodeError) as exc:
                self.send_json({"error": str(exc)[:300], "speech": "Die KI-Antwort konnte nicht verarbeitet werden. Bitte erneut versuchen. Nichts gespeichert."}, 400)
            except sqlite3.Error:
                self.send_json({"error": "Datenbank derzeit nicht verfügbar."}, 503)

        def do_GET(self):
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), ("Bearer " + token).encode()):
                self.send_error(401)
                return
            url = urlparse(self.path)
            if url.path == "/apple/instructions" and options.get("apple_preview_enabled", False):
                self.send_json(instructions())
                return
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
    server = ThreadingHTTPServer(address, Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("Assist: interner Dienst gestartet.", flush=True)
    return server
