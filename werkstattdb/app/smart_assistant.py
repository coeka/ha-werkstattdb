"""Local German-language workshop assistant, no model or external requests."""
import hmac
import re
import math
import catalog_search as cs
import stock_ops as so
import workshop as w

def item_summary(db,i):
    return dict(id=i['id'],name=i['name'],unit=i['unit'],stock=i['stock'],available=max(0,i['stock']-w.reserved(db,i['id'])),locations=[dict(p,available=max(0,p['quantity']-w.reserved(db,i['id'],p['location_id']))) for p in i['locations'] if p['quantity']>0])

def query(db,text):
    if not isinstance(text,str) or not 1<=len(text.strip())<=2000:raise ValueError('Frage mit maximal 2000 Zeichen eingeben.')
    parts=[s.strip(' ?!') for s in re.split(r'[;\n]+|\?\s*',text) if s.strip(' ?!')]
    if len(parts)>10:raise ValueError('Maximal zehn Fragen oder Buchungswünsche gleichzeitig.')
    all_items=cs.catalog(db); answers=[]; proposed=[]
    for part in parts:
        q=part.strip(); lower=q.casefold()
        m=re.fullmatch(r'(entnahme|zugang|entnimm)\s+(\d+(?:[,.]\d+)?)\s+(.+?)\s+(aus|in|nach)\s+(.+)',q,re.I)
        if m:
            cmd,raw,term,direction,place=m.groups(); delta=float(raw.replace(',','.'))*(-1 if cmd.casefold() in ('entnahme','entnimm') else 1)
            exact=[i for i in all_items if cs.norm(term)==cs.norm(i['name']) or cs.norm(term)==cs.norm(i['unit']+' '+i['name'])]
            paths=cs.path_map(db); lids=[lid for lid,p in paths.items() if cs.norm(p)==cs.norm(place) or cs.norm(p.split(' › ')[-1])==cs.norm(place)]
            if len(exact)==len(lids)==1 and delta and ((delta<0 and direction.casefold()=='aus') or (delta>0 and direction.casefold() in ('in','nach'))):
                r=dict(item_id=exact[0]['id'],location_id=lids[0],delta=delta)
                proposed.append(r);answers.append(dict(question=q,message='Buchungswunsch erkannt; Vorschau und Bestätigung erforderlich.',items=[item_summary(db,exact[0])]))
            else:answers.append(dict(question=q,message='Artikel oder Lagerort nicht eindeutig. Bitte exakten Namen, optional Einheit und vollständigen Lagerort nennen.',items=[item_summary(db,i) for i in cs.search(db,term[:250])[:12]]))
            continue
        if re.search(r'\b(entnimm|entnahme|zugang|buche|buchen|abbuchen|einlagern|umbuchen)\b',lower):
            answers.append(dict(question=q,message='Keine Buchung erkannt. Format: Entnahme 2 Stück Schrauben aus Schrank 1; Zugang 5 Schrauben in Schrank 1.',items=[]));continue
        if re.search(r'\b(nachbestellen|einkaufsliste|mindestbestand|nachbestellbedarf)\b',lower):
            answers.append(dict(question=q,message='Nachbestellbedarf laut Mindestbeständen.',shopping=so.shopping(db)[:100]));continue
        dm=re.fullmatch(r'bedarf\s+(\d+(?:[,.]\d+)?)\s+(.+)',q,re.I)
        if dm:
            need=float(dm[1].replace(',','.')); term=dm[2]
            exact=[i for i in all_items if cs.norm(term) in (cs.norm(i['name']),cs.norm(i['unit']+' '+i['name']))]
            if len(exact)==1 and 0<need<=1e9:
                item=item_summary(db,exact[0]);item['required']=need;item['missing']=max(0,need-item['available'])
                answers.append(dict(question=q,message='Materialbedarf in Artikeleinheiten. Bestand und Reservierungen bleiben unverändert.',items=[item]))
            else:answers.append(dict(question=q,message='Bedarf nicht eindeutig. Exakten Artikelnamen und Menge verwenden.',items=[]))
            continue
        pm=re.match(r'(?:materialbedarf|material|bedarf|was fehlt)\s+(?:für\s+)?(?:projekt\s+)?(.+)',q,re.I)
        if pm:
            name=cs.norm(pm[1]);matches=[p for p in w.project_list(db) if name==cs.norm(p['name'])]
            answers.append(dict(question=q,message='Bedarf eines bestehenden Projekts (keine automatische Projektplanung).' if len(matches)==1 else 'Projektname nicht eindeutig oder noch nicht angelegt.',projects=matches[:1]));continue
        alt=re.match(r'(?:alternativen?|ersatz|ähnliche artikel)\s+(?:für\s+|zu\s+)?(.+)',q,re.I)
        if alt:
            exact=[i for i in all_items if cs.norm(i['name'])==cs.norm(alt[1])]
            ids=set()
            if len(exact)==1:
                iid=exact[0]['id'];ids.update(r[0] for r in db.execute('SELECT b.item_id FROM variants a JOIN variants b ON a.family=b.family WHERE a.item_id=? AND b.item_id<>?',(iid,iid)))
                # Explicit accessory/part relations are labeled as such, never assumed compatible substitutes.
                links=w.fetch(db,'SELECT * FROM item_links WHERE item_id=? OR related_id=?',(iid,iid))
                related=[dict(x,name=next((i['name'] for i in all_items if i['id']==(x['related_id'] if x['item_id']==iid else x['item_id'])),'')) for x in links]
            else:related=[]
            answers.append(dict(question=q,message='Varianten sind mögliche Alternativen, keine bestätigte Kompatibilität.' if len(exact)==1 else 'Bitte exakten Artikelnamen nennen.',items=[item_summary(db,i) for i in all_items if i['id'] in ids],related=related));continue
        # A quantity query is read-only. Catalog search never silently chooses fuzzy matches for writes.
        term=re.sub(r'^(?:wo (?:ist|sind|liegt|liegen)|wie viel(?:e)?(?: habe ich)?|habe ich|finde|suche|zeige mir|bestand(?: von)?)\s+','',q,flags=re.I)
        term=re.sub(r'\s+(?:habe ich(?: noch)?|noch|vorrätig|auf lager|im lager)$','',term,flags=re.I)
        matches=cs.search(db,term[:250])
        answers.append(dict(question=q,message='Suchergebnisse (frei verfügbar nach Projektreservierungen).' if matches else 'Keine passenden Artikel gefunden.',items=[item_summary(db,i) for i in matches[:30]]))
    return dict(answers=answers,proposed=proposed)

def booking(db,data,commit=False):
    if commit:
        if data.get('confirmed') is not True:raise ValueError('Buchung ausdrücklich bestätigen.')
        db.execute('BEGIN IMMEDIATE')
    rows=data.get('rows')
    if not isinstance(rows,list) or not 1<=len(rows)<=10:raise ValueError('1–10 Buchungspositionen erforderlich.')
    result=[];seen=set();paths=cs.path_map(db)
    for r in rows:
        iid,lid=int(r['item_id']),int(r['location_id']);delta=r['delta']
        if type(delta) not in (int,float) or not math.isfinite(delta) or delta==0 or abs(delta)>1e9:raise ValueError('Ungültige Menge.')
        if (iid,lid) in seen:raise ValueError('Doppelte Position, bitte Mengen zusammenfassen.')
        seen.add((iid,lid));i=w.item(db,iid)
        if lid not in paths:raise ValueError('Lagerort fehlt.')
        before=so.quantity(db,iid,lid);after=before+delta
        if after<w.reserved(db,iid,lid) or not 0<=after<=1e9:raise ValueError('Bestand oder freier Bestand reicht nicht: '+i['name'])
        last=db.execute('SELECT COALESCE(MAX(id),0) FROM stock_movements WHERE item_id=? AND location_id=?',(iid,lid)).fetchone()[0]
        result.append(dict(item_id=iid,location_id=lid,name=i['name'],unit=i['unit'],path=paths[lid],before=before,after=after,delta=delta,last=last))
    approval=so.signature(result)
    if not commit:return dict(rows=result,approval=approval)
    if not isinstance(data.get('approval'),str) or not hmac.compare_digest(data['approval'],approval):raise ValueError('Vorschau veraltet. Neu prüfen.')
    oid=so.operation(db,'Bestandsbuchung')
    for r in result:
        so.set_stock(db,r['item_id'],r['location_id'],r['after'])
        so.record(db,oid,r['item_id'],r['location_id'],r['before'],r['after'],'Werkstattassistent')
    return dict(ok=True,operation_id=oid)
