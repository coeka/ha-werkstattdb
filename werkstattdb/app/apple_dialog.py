"""Server-directed dialog; all conversation state is bounded and process-local."""
import hmac
import json
import re
import secrets
import threading
from apple_preview import Sessions, instructions, preview, spoken_preview
from apple_booking import make_plan, plan_speech, book

class Dialog:
    def __init__(self, db_path, booking_enabled=False):
        self.db_path=db_path
        self.booking_enabled=booking_enabled
        self.sessions=Sessions()
        self.lock=threading.Lock()

    def reply(self, key, state, speech, action="listen", **extra):
        return dict(session=key, state=state, speech=speech, action=action, **extra)

    def start(self):
        with self.lock:
            key=self.sessions.put({"state":"capture"})
        return self.reply(key,"capture","Was möchtest du erfassen?", "listen")

    def turn(self, payload):
        key=payload.get("session")
        if not isinstance(key,str) or len(key)>100:
            raise ValueError("Ungültige Sitzung.")
        with self.lock:
            state=self.sessions.get(key)
            if state is None:
                raise ValueError("Sitzung abgelaufen. Bestand prüfen, bevor du erneut buchst.")
            phase=state["state"]
            if phase=="model":
                if payload.get("request")!=state["request"] or "output" not in payload:
                    raise ValueError("Modellantwort gehört nicht zur aktuellen Anfrage.")
                value=preview(self.db_path,state["original"],payload["output"])
                self.sessions.replace(key,{"state":"review","value":value})
                return self.reply(key,"review",spoken_preview(value)+" Sage Weiter, eine Korrektur oder Abbrechen.", articles=value["articles"], questions=value["questions"], warnings=value["warnings"])
            text=payload.get("text")
            if not isinstance(text,str) or not text.strip() or len(text)>4000:
                raise ValueError("Bitte einen Text sprechen.")
            command=" ".join(re.sub(r"[,.!?]", " ",text.casefold()).split())
            if command=="abbrechen":
                self.sessions.cancel(key)
                return self.reply(key,"cancelled","Vorgang abgebrochen. Nichts gebucht.","stop")
            if phase=="confirm" and command=="ja buchen":
                approval=payload.get("approval")
                if not self.booking_enabled or not isinstance(approval,str) or not hmac.compare_digest(approval,state["approval"]):
                    raise ValueError("Buchungsfreigabe ungültig.")
                result=book(self.db_path,state["plan"])
                self.sessions.cancel(key)
                return self.reply(key,"booked",result["speech"],"stop",booked=result["booked"])
            if command=="weiter" and phase in ("review","confirm"):
                if not self.booking_enabled:
                    self.sessions.cancel(key)
                    return self.reply(key,"preview_only","Buchungen sind deaktiviert. Nichts gespeichert.","stop")
                rows,blockers=make_plan(state["value"])
                if blockers:
                    self.sessions.replace(key,{"state":"review","value":state["value"]})
                    return self.reply(key,"review"," ".join(blockers)+" Bitte korrigieren oder abbrechen.")
                approval=secrets.token_urlsafe(24)
                self.sessions.replace(key,{"state":"confirm","value":state["value"],"plan":rows,"approval":approval})
                return self.reply(key,"confirm",plan_speech(rows),approval=approval)
            if command in ("nein","stopp","stop") and phase=="confirm":
                self.sessions.replace(key,{"state":"review","value":state["value"]})
                return self.reply(key,"review","Nicht gebucht. Bitte korrigieren, Weiter oder Abbrechen sagen.")
            if command=="ja buchen":
                raise ValueError("Zuerst die vollständige Buchungsvorschau prüfen.")
            if phase=="capture":
                original=text
                prompt=instructions()["prompt"]+"\nEingabe:\n"+text
            elif phase in ("review","confirm"):
                value=state["value"]
                original=value["original"]+"\nKorrektur: "+text
                context={"artikel":[a["fields"] for a in value["articles"]]}
                prompt=instructions()["prompt"]+"\nBisherige Artikelliste: "+json.dumps(context,ensure_ascii=False)+"\nOriginal und Korrekturen:\n"+original+"\nGib die vollständige korrigierte Artikelliste zurück. Ändere nur ausdrücklich korrigierte Angaben."
            else:
                raise ValueError("Ungültiger Dialogschritt.")
            if len(original)>4000:
                raise ValueError("Dialog zu lang. Bitte abbrechen und neu beginnen.")
            request=secrets.token_urlsafe(24)
            self.sessions.replace(key,{"state":"model","request":request,"original":original})
            return self.reply(key,"model","","model",request=request,prompt=prompt)

    def cancel(self,key):
        if not isinstance(key,str) or len(key)>100:
            raise ValueError("Ungültige Sitzung.")
        with self.lock:
            self.sessions.cancel(key)
        return {"action":"stop","state":"cancelled","speech":"Vorgang abgebrochen."}
