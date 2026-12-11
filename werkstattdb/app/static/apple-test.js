'use strict';
const el = id => document.getElementById(id);
async function request(path, options) {
  const r = await fetch('./api/apple/'+path, options);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || 'HTTP '+r.status);
  return data;
}
el('prepare').onclick = async () => {
  try {
    const data = await request('instructions');
    el('prompt').value = data.prompt + '\n\nEingabe:\n' + el('original').value;
    el('result').textContent = 'Anweisung erstellt. Bitte kopieren.';
  } catch(e) { el('result').textContent = e.message; }
};
el('review').onclick = async () => {
  const button = el('review');
  button.disabled = true;
  try {
    const output = JSON.parse(el('output').value);
    const data = await request('preview', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({original:el('original').value,output})});
    const root = el('result');
    root.replaceChildren();
    function line(parent, tag, text) {
      const node = document.createElement(tag);
      node.textContent = text;
      parent.append(node);
      return node;
    }
    line(root,'h2',data.articles.length+' Artikel – Vorschau');
    for (const [i,a] of data.articles.entries()) {
      const f=a.fields, card=document.createElement('article');
      card.className='panel';
      line(card,'h3',(i+1)+'. '+(f.name||'Artikelname fehlt'));
      line(card,'p', [f.hersteller,f.modell].filter(Boolean).join(' · ') || 'Hersteller/Modell nicht angegeben');
      line(card,'p',(f.richtung==='in'?'+':f.richtung==='out'?'−':'')+(f.menge??'?')+' '+(f.einheit||'')+' · '+(f.lagerort||'Lagerort fehlt'));
      if(f.beschreibung) line(card,'p',f.beschreibung);
      line(card,'p','Artikel: '+(a.item_candidates.map(x=>x.name+' (#'+x.id+')').join(', ')||'Kein eindeutiger Treffer'));
      line(card,'p','Lagerort: '+((a.location_names||[]).join(' / ')||'Kein Treffer'));
      line(card,'p','Hersteller: '+(a.manufacturer_candidates.map(x=>x.name).join(', ')||'Nicht zugeordnet'));
      root.append(card);
    }
    line(root,'h3','Rückfragen');
    for(const q of data.questions) line(root,'p',q);
    if(!data.questions.length) line(root,'p','Keine formalen Rückfragen.');
    if(data.warnings?.length) {
      line(root,'h3','Bitte besonders prüfen');
      for(const w of data.warnings) line(root,'p',w);
    }
    line(root,'p','Bitte alle Angaben mit dem Originaltext vergleichen. Keine Buchung durchgeführt.');
  } catch(e) { el('result').textContent = 'Fehler: '+e.message; }
  finally { button.disabled = false; }
};