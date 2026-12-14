"""Shared RAM inbox for one-shot Siri capture and authenticated ingress review."""
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
import threading
import time
from apple_preview import preview
from apple_booking import make_plan, book

class VisualReview:
    def __init__(self, db_path, booking_enabled=False, limit=8, ttl=600):
        self.db_path=db_path
        self.booking_enabled=booking_enabled
        self.limit=limit
        self.ttl=ttl
        self.entries={}
        self.lock=threading.Lock()

    def prune(self):
        now=time.monotonic()
        for key in list(self.entries):
            if self.entries[key]["expires"]<=now:
                del self.entries[key]

    def _checked(self, original, output):
        value=preview(self.db_path,original,output)
        rows, blockers=make_plan(value)
        # A read-only estimate, including earlier movements in this batch.
        # book() still rechecks the actual stock in its write transaction.
        running={}
        new_entities=False
        with closing(sqlite3.connect(Path(self.db_path).as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
            for i,row in enumerate(rows,1):
                f=row["fields"]
                row["new_article"]=not row["item_id"] and not value["articles"][i-1]["item_candidates"] and bool(f["name"]) and f["richtung"]=="in"
                row["new_location"]=not row["location_id"] and not value["articles"][i-1]["location_candidates"] and bool(f["lagerort"]) and f["richtung"]=="in"
                row["new_manufacturer"]=bool(f["hersteller"]) and not row["manufacturer_id"] and not value["articles"][i-1]["manufacturer_candidates"] and f["richtung"]=="in"
                new_entities=new_entities or any(row[k] for k in ("new_article","new_location","new_manufacturer"))
                row["stock_before"]=row["stock_after"]=None
                if row["item_id"] is None or row["location_id"] is None or f["menge"] is None or f["richtung"] not in ("in","out"):
                    continue
                key=(row["item_id"],row["location_id"])
                if key not in running:
                    found=db.execute("SELECT quantity FROM item_locations WHERE item_id=? AND location_id=?",key).fetchone()
                    running[key]=found[0] if found else 0
                row["stock_before"]=running[key]
                running[key]+=f["menge"] if f["richtung"]=="in" else -f["menge"]
                row["stock_after"]=running[key]
                if running[key]<0:
                    blockers.append(f"Artikel {i}: Bestand am Lagerort reicht für diese Entnahme nicht aus.")
        return dict(value, rows=rows, blockers=blockers, new_entities=new_entities,
                    revision=secrets.token_urlsafe(24))

    def _public(self,key,entry):
        return dict(entry["value"],session=key,
                    can_commit=self.booking_enabled and not entry["value"]["blockers"])

    def submit(self,original,output):
        value=self._checked(original,output)
        with self.lock:
            self.prune()
            if len(self.entries)>=self.limit:
                raise ValueError("Zu viele offene Vorschauen. Bitte eine abbrechen.")
            key=secrets.token_urlsafe(24)
            self.entries[key]={"value":value,"expires":time.monotonic()+self.ttl}
        return {"status":"visual_ready","open_url":"homeassistant://navigate/ce92733b_werkstattdb","speech":"Vorschau bereit. Bitte in WerkstattDB prüfen. Nichts gebucht."}

    def inbox(self):
        with self.lock:
            self.prune()
            return {"reviews":[self._public(k,e) for k,e in self.entries.items()]}

    def action(self,payload):
        key=payload.get("session")
        with self.lock:
            self.prune()
            if not isinstance(key,str) or key not in self.entries:
                raise ValueError("Vorschau abgelaufen. Bitte Bestand prüfen und neu erfassen.")
            entry=self.entries[key]
            value=entry["value"]
            if payload.get("revision")!=value["revision"]:
                raise ValueError("Vorschau geändert. Bitte neu laden.")
            event=payload.get("event")
            if event=="cancel":
                del self.entries[key]
                return {"status":"cancelled"}
            if event=="revise":
                new=self._checked(value["original"],payload.get("output"))
                self.entries[key]={"value":new,"expires":time.monotonic()+self.ttl}
                return self._public(key,self.entries[key])
            if event=="commit":
                if not self.booking_enabled or value["blockers"] or payload.get("confirmed") is not True:
                    raise ValueError("Buchung nicht freigegeben.")
                if value["new_entities"] and payload.get("confirm_new") is not True:
                    raise ValueError("Neuanlagen bitte ausdrücklich bestätigen.")
                result=book(self.db_path,value["rows"])
                del self.entries[key]
                return result
            raise ValueError("Unbekannte Aktion.")
