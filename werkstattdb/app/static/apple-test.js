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
    el('result').textContent = data.articles.map((a,i)=>'Artikel '+(i+1)+': '+JSON.stringify(a.fields,null,2)+'\nArtikel-ID: '+a.item_candidates.map(x=>x.id).join(', ')+'\nLagerort-ID: '+a.location_candidates.join(', ')+'\nHersteller-ID: '+a.manufacturer_candidates.map(x=>x.id).join(', ')).join('\n\n')+'\n\nRückfragen:\n'+(data.questions.join('\n')||'Keine formalen Rückfragen.')+'\n\nKeine Buchung durchgeführt.';
  } catch(e) { el('result').textContent = 'Fehler: '+e.message; }
  finally { button.disabled = false; }
};