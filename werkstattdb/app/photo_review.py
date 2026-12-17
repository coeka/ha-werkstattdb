"""Photo OCR and deterministic catalog suggestions; no remote requests."""
import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path
import catalog_search

def ocr(encoded):
    if not isinstance(encoded,str) or len(encoded)>11_000_000: raise ValueError("Bild maximal 8 MB.")
    raw=base64.b64decode(encoded,validate=True)
    if not 0<len(raw)<=8_000_000: raise ValueError("Bild maximal 8 MB.")
    if not (raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG\r\n\x1a\n") or (raw[:4]==b"RIFF" and raw[8:12]==b"WEBP")): raise ValueError("JPEG, PNG oder WebP wählen.")
    path=None
    try:
        with tempfile.NamedTemporaryFile(dir="/dev/shm",delete=False) as f: f.write(raw);path=f.name
        result=subprocess.run(["tesseract",path,"stdout","-l","deu+eng","--psm","11"],capture_output=True,timeout=45,env=dict(os.environ,OMP_THREAD_LIMIT="2"))
        if result.returncode: raise ValueError("OCR fehlgeschlagen. Foto schärfer aufnehmen oder Text manuell eingeben.")
        return result.stdout.decode("utf-8",errors="replace").strip()[:10000]
    except FileNotFoundError: raise ValueError("OCR ist im Add-on-Image noch nicht installiert.")
    except subprocess.TimeoutExpired: raise ValueError("OCR hat zu lange gedauert.")
    finally:
        if path: Path(path).unlink(missing_ok=True)

def suggestions(db,text):
    if not isinstance(text,str) or len(text)>10000: raise ValueError("Text maximal 10000 Zeichen.")
    normalized=catalog_search.norm(text)
    words=set(normalized.split())
    matches=[]
    for item in catalog_search.catalog(db):
        reasons=[];score=0
        for key,label,weight in (("serial_number","Seriennummer",80),("part_number","Artikelnummer",60),("model","Modell",40),("name","Name",20),("manufacturer","Hersteller",10)):
            val=catalog_search.norm(item.get(key))
            if val and len(val)>=3 and re.search(r"(?<!\w)"+re.escape(val)+r"(?!\w)",normalized):
                reasons.append(label);score+=weight
        if score>=20: matches.append(dict(item,score=score,evidence=reasons))
    matches.sort(key=lambda i:(-i["score"],i["id"]))
    # Human-review-only extraction of explicit printed labels.
    fields={}
    for line in text.splitlines():
        m=re.match(r"\s*(Hersteller|Manufacturer|Modell|Model|Artikelnummer|Part(?: Number| No\.?)|Seriennummer|Serial(?: Number| No\.?)|Typ|Type)\s*[:=]\s*(.{1,150})$",line,re.I)
        if m:
            label=m[1].casefold()
            key="manufacturer" if label in ("hersteller","manufacturer") else "model" if label in ("modell","model","typ","type") else "serial_number" if label.startswith("serial") or label.startswith("serien") else "part_number"
            fields.setdefault(key,m[2].strip())
    return {"text":text,"fields":fields,"matches":matches[:20],"suggested_locations":[p for i in matches[:5] for p in i["locations"] if p["quantity"]>0][:20]}

def visual_review(db,output):
    """Parse only bounded, human-reviewable visual-model output."""
    import json
    if isinstance(output,str):
        if len(output)>20000: raise ValueError("Bild-KI-Antwort zu groß.")
        try: output=json.loads(output.strip())
        except ValueError: raise ValueError("Gültiges JSON aus der Bildanalyse erforderlich.")
    allowed={"name","manufacturer","model","part_number","serial_number","description","properties","aliases","location_hint"}
    if not isinstance(output,dict) or not set(output)<=allowed: raise ValueError("Unbekannte Felder in der Bildanalyse.")
    cleaned={}
    for k,v in output.items():
        if v is None: continue
        if k=="properties": cleaned[k]=catalog_search.properties(v)
        elif not isinstance(v,str) or len(v)>1000: raise ValueError("Ungültiges Bildanalysefeld.")
        else: cleaned[k]=v.strip()
    evidence="\n".join(str(v) for v in cleaned.values() if isinstance(v,str))
    out=suggestions(db,evidence[:10000]);out["visual_fields"]=cleaned
    return out

VISUAL_PROMPT="""Analysiere ausschließlich das Foto. Erkenne Artikel, Typenschild und Verpackung. Gib ein einziges JSON-Objekt mit optionalen Feldern name, manufacturer, model, part_number, serial_number, description, aliases (Semikolon-getrennt), properties (Objekt aus Textwerten) und location_hint aus. Nur sichtbare oder sehr plausible Informationen, unsichere Informationen ausdrücklich in description kennzeichnen. Keine erfundenen Nummern, Mengen oder Lagerorte. Keine Markdown-Codeblöcke."""

def local_vision(encoded,options):
    """Optional OpenAI-compatible vision server on explicitly configured private LAN IPv4.
    No internet endpoints, redirects, automatic installs or background image processing.
    """
    import ipaddress,json
    from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler,Request
    from urllib.error import URLError
    if options.get("vision_enabled") is not True: raise ValueError("Lokale Bild-KI ist deaktiviert. OCR oder ChatGPT-JSON nutzen.")
    try:
        addr=ipaddress.IPv4Address(options.get("vision_host",""))
        if not any(addr in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")): raise ValueError()
        port=int(options.get("vision_port",8080))
        if not 1<=port<=65535: raise ValueError()
    except (ValueError,TypeError): raise ValueError("Private IPv4-Adresse und gültigen Port des lokalen Vision-Servers konfigurieren.")
    model=options.get("vision_model","")
    if not isinstance(model,str) or not model.strip() or len(model)>150: raise ValueError("Lokales Vision-Modell konfigurieren.")
    if not isinstance(encoded,str) or len(encoded)>11_000_000: raise ValueError("Bild maximal 8 MB.")
    raw=base64.b64decode(encoded,validate=True)
    if not 0<len(raw)<=8_000_000: raise ValueError("Bild maximal 8 MB.")
    if raw.startswith(b"\xff\xd8\xff"): mime="image/jpeg"
    elif raw.startswith(b"\x89PNG\r\n\x1a\n"): mime="image/png"
    elif raw[:4]==b"RIFF" and raw[8:12]==b"WEBP": mime="image/webp"
    else: raise ValueError("JPEG, PNG oder WebP wählen.")
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    data=json.dumps({"model":model,"temperature":0,"max_tokens":1500,"messages":[{"role":"user","content":[{"type":"text","text":VISUAL_PROMPT},{"type":"image_url","image_url":{"url":"data:"+mime+";base64,"+encoded}}]}]}).encode()
    opener=build_opener(ProxyHandler({}),NoRedirect())
    try:
        with opener.open(Request(f"http://{addr}:{port}/v1/chat/completions",data=data,headers={"Content-Type":"application/json"}),timeout=120) as res:
            payload=res.read(100001)
            if len(payload)>100000: raise ValueError("Bild-KI-Antwort zu groß.")
        return json.loads(payload)["choices"][0]["message"]["content"]
    except (URLError,TimeoutError,KeyError,IndexError,TypeError) as e:
        raise ValueError("Lokale Bild-KI nicht erreichbar oder inkompatibel. Modellkonfiguration prüfen.") from e
