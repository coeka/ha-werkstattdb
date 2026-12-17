"""Deterministic local catalog search. Fuzzy results are suggestions, never booking targets."""
import json
import re
import unicodedata
from difflib import SequenceMatcher

SYNONYMS = (
    ("schraube", "schrauben", "schraub"),
    ("mutter", "muttern", "sechskantmutter"),
    ("unterlegscheibe", "unterlegscheiben", "beilagscheibe", "beilagscheiben"),
    ("schraubendreher", "schraubenzieher"),
    ("akkuschrauber", "akkubohrschrauber", "bohrschrauber"),
    ("schieblehre", "messschieber"),
    ("seitenschneider", "seitenschneidezange"),
    ("zollstock", "gliedermaßstab", "gliederstab"),
)
STOP = set("wo ist sind finde finden suche suchen zeige mir bitte mein meine meinen ich habe alle die der das den dem ein eine einen mit welche welcher welches von in im am auf und nach lagerort bestand lagerbestands wie viel viele liegen liegt befinden sich kann man".split())

def norm(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("×", "x")
    value=re.sub(r"\b(m\d+(?:[.,]\d+)?)\s*x\s*(\d)",r"\1 x \2",value)
    return " ".join(re.findall(r"[\w]+(?:[.,]\d+)?", value))

def tokens(s):
    return norm(s).split()

def properties(value):
    if value is None: return {}
    if not isinstance(value, dict) or len(value)>40: raise ValueError("Eigenschaften als Objekt mit höchstens 40 Feldern angeben.")
    out={}
    for k,v in value.items():
        if not isinstance(k,str) or not k.strip() or len(k)>80 or not isinstance(v,str) or not v.strip() or len(v)>200:
            raise ValueError("Eigenschaft: Name (max. 80) und Wert (max. 200 Zeichen) erforderlich.")
        if norm(k) in {norm(key) for key in out}: raise ValueError("Eigenschaft doppelt vorhanden.")
        out[k.strip()]=v.strip()
    return out

def aliases(value):
    if value is None: return ""
    if not isinstance(value,str) or len(value)>1000: raise ValueError("Alternative Namen: maximal 1000 Zeichen.")
    return "; ".join(dict.fromkeys(x.strip() for x in re.split(r"[;\n]",value) if x.strip()))

def init(db):
    have={r[1] for r in db.execute("PRAGMA table_info(items)")}
    for name,default in (("aliases",""),("properties","{}")):
        if name not in have: db.execute("ALTER TABLE items ADD COLUMN "+name+" TEXT NOT NULL DEFAULT '"+default+"'")

def path_map(db):
    loc={r[0]:(r[1],r[2]) for r in db.execute("SELECT id,name,parent_id FROM locations")}
    result={}
    for lid in loc:
        p=[]; seen=set(); i=lid
        while i in loc and i not in seen:
            seen.add(i); name,i=loc[i]; p.insert(0,name)
        result[lid]=" › ".join(p)
    return result

def catalog(db):
    paths=path_map(db)
    places={}
    for iid,lid,quantity in db.execute("SELECT item_id,location_id,quantity FROM item_locations"):
        places.setdefault(iid,[]).append({"location_id":lid,"full_path":paths.get(lid,""),"quantity":quantity})
    cur=db.execute("""SELECT i.*,m.name manufacturer,s.name supplier,c.name category
        FROM items i LEFT JOIN manufacturers m ON m.id=i.manufacturer_id
        LEFT JOIN suppliers s ON s.id=i.supplier_id LEFT JOIN categories c ON c.id=i.category_id ORDER BY i.name,i.id""")
    cols=[x[0] for x in cur.description]
    rows=[]
    for r in cur:
        item=dict(zip(cols,r))
        item["properties"]=json.loads(item.get("properties") or "{}")
        item["locations"]=sorted(places.get(item["id"],[]),key=lambda p:p["full_path"])
        item["stock"]=sum(p["quantity"] for p in item["locations"])
        rows.append(item)
    return rows

def compare_term(term, words):
    if term in words: return 5
    for synonyms in SYNONYMS:
        if term in synonyms and any(w in synonyms for w in words): return 4
    if any(c.isdigit() for c in term): return 0
    if len(term)>=4 and any(w.startswith(term) or (len(w)>=5 and term.startswith(w) and len(term)-len(w)<=2) for w in words): return 3
    # Numbers and model/part identifiers containing digits must never be fuzzy matched.
    if len(term)>=5 and term.isalpha() and any(w.isalpha() and abs(len(w)-len(term))<=2 and SequenceMatcher(None,term,w).ratio()>=.8 for w in words): return 1
    return 0

def length_mm(item):
    for k,v in item["properties"].items():
        if norm(k) in ("länge","lange","laenge","länge mm","laenge mm","length"):
            m=re.fullmatch(r"\s*(\d+(?:[,.]\d+)?)\s*(mm|cm|m)?\s*",v,re.I)
            if m: return float(m[1].replace(",","."))*{"mm":1,"cm":10,"m":1000,None:1}[m[2].lower() if m[2] else None]
    m=re.search(r"\bm\s*\d+(?:[,.]\d+)?\s*[x×]\s*(\d+(?:[,.]\d+)?)",item["name"],re.I)
    return float(m[1].replace(",",".")) if m else None

def search(db, query):
    if not isinstance(query,str) or len(query)>250: raise ValueError("Suchtext maximal 250 Zeichen.")
    rows=catalog(db)
    q=query.casefold().replace("×","x")
    # Explicit length constraints; unknown lengths never count as a match.
    constraints=[]
    def extract(m):
        constraints.append((m[1],float(m[2].replace(",","."))*{"mm":1,"millimeter":1,"cm":10,"zentimeter":10}[m[3]]))
        return " "
    q=re.sub(r"\b(mindestens|wenigstens|höchstens|maximal|genau)\s+(\d+(?:[.,]\d+)?)\s*(mm|millimeter|cm|zentimeter)\b(?:\s+lang)?",extract,q)
    q=re.sub(r"\bm\s+(\d+)\b",r"m\1",q)
    terms=[t for t in tokens(q) if t not in STOP and t!="x"]
    if len(terms)>24: raise ValueError("Bitte kürzere Suchanfrage eingeben.")
    found=[]
    for item in rows:
        l=length_mm(item)
        if any(l is None or (l<n if op in ("mindestens","wenigstens") else l>n if op in ("höchstens","maximal") else l!=n) for op,n in constraints): continue
        name=norm(item["name"])
        hay=[item.get(k) for k in ("name","aliases","manufacturer","model","part_number","serial_number","supplier","category","item_type","description")]
        hay += [k+" "+v for k,v in item["properties"].items()]
        hay += [p["full_path"] for p in item["locations"] if p["quantity"]>0]
        words=set(tokens(" ".join(str(v or "") for v in hay)))
        scores=[compare_term(t,words) for t in terms]
        if all(scores) and (terms or constraints or not query.strip()):
            score=sum(scores)+(30 if name==norm(query) else 0)
            found.append((score,item))
    return [dict(item,search_score=score) for score,item in sorted(found,key=lambda x:(-x[0],x[1]["name"].casefold(),x[1]["id"]))]
