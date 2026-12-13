"""Shared RAM inbox for one-shot Siri capture and authenticated ingress review."""
import secrets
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
        return dict(value, rows=rows, blockers=blockers,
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
                result=book(self.db_path,value["rows"])
                del self.entries[key]
                return result
            raise ValueError("Unbekannte Aktion.")
