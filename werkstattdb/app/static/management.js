/* Local inventory controls, with explicit confirmation and conflict checks. */
'use strict';
let correctionRevision=0, correctionState=null, shoppingRows=[], mergeRevision=0;
function refreshManagement(){
  for(const id of ['correct-item','merge-source','merge-target'])fillSelect(id,state.items,x=>x.name+' · #'+x.id);
  fillSelect('correct-location',state.locations,x=>x.full_path);
  refreshCorrection();refreshShopping();invalidateMerge();
}
async function refreshCorrection(){
  const rev=++correctionRevision, iid=Number($('correct-item').value),lid=Number($('correct-location').value);
  correctionState=null;$('correct-submit').disabled=true;
  $('correct-current').textContent='Artikel und Lagerort auswählen.';
  if(!iid||!lid)return;
  try{
    const d=await api('api/items/'+iid);
    if(rev!==correctionRevision)return;
    const before=d.locations.find(x=>x.location_id===lid)?.quantity||0;
    correctionState={iid,lid,before,unit:d.item.unit,name:d.item.name};
    $('correct-current').textContent='Aktueller Bestand: '+qty(before)+' '+d.item.unit;
    $('correct-submit').disabled=false;
  }catch(e){if(rev===correctionRevision)$('correct-current').textContent=e.message}
}
$('correct-item').onchange=refreshCorrection;$('correct-location').onchange=refreshCorrection;
$('correction-form').onsubmit=async e=>{
  e.preventDefault();const p=correctionState,raw=$('correct-quantity').value,n=Number(raw);
  if(!p||!raw||!Number.isFinite(n)||n<0)return;
  const path=state.locations.find(x=>x.id===p.lid)?.full_path;
  if(!confirm(p.name+' · '+path+'\nBestand '+qty(p.before)+' → '+qty(n)+' '+p.unit+' korrigieren?'))return;
  $('correct-submit').disabled=true;
  try{
    await api('api/stock/correct',{method:'POST',body:JSON.stringify({item_id:p.iid,location_id:p.lid,quantity:n,expected:p.before,reason:$('correct-reason').value,confirmed:true})});
    $('correct-status').textContent='Korrektur gespeichert.';$('correct-quantity').value='';await loadData();
  }catch(e){$('correct-status').textContent=e.message;await refreshCorrection()}
};
let shoppingRevision=0;
async function refreshShopping(){
  const rev=++shoppingRevision;
  try{
    const rows=await api('api/stock/shopping');if(rev!==shoppingRevision)return;shoppingRows=rows;
    $('shopping-list').innerHTML=rows.length?rows.map(x=>'<div class="movement-row"><span>'+esc(x.name)+'<small>'+esc([x.manufacturer,x.part_number,x.supplier].filter(Boolean).join(' · '))+' · Bestand '+qty(x.stock)+' / Soll '+qty(x.min_stock)+'</small></span><strong>'+qty(x.reorder)+' '+esc(x.unit)+'</strong></div>').join(''):'<p class="hint">Alle Mindestbestände erfüllt.</p>';
    $('shopping-download').disabled=!rows.length;
  }catch(e){if(rev===shoppingRevision){$('shopping-list').textContent=e.message;shoppingRows=[];$('shopping-download').disabled=true}}
}
$('shopping-refresh').onclick=refreshShopping;
$('shopping-download').onclick=()=>{
  const text=shoppingRows.map(x=>[qty(x.reorder)+' '+x.unit,x.name,x.manufacturer,x.part_number,x.supplier].filter(Boolean).join(' · ')).join('\n');
  const url=URL.createObjectURL(new Blob([text+'\n'],{type:'text/plain;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='WerkstattDB-Nachbestellliste.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
};
function renderHistory(moves){
  const shown=new Set();
  $('movement-list').innerHTML=moves.length?moves.map(m=>{
    const button=m.can_undo&&!shown.has(m.operation_id);
    shown.add(m.operation_id);
    return '<div class="movement-row"><span>'+esc(m.item_name_snapshot||m.item_name)+'<small>'+esc(m.full_path||m.location_name)+' · '+esc(m.reason||m.kind||'')+'</small><small>'+esc(m.created_at||'')+(m.reversed_by?' · storniert':'')+(m.before_qty!=null?' · '+qty(m.before_qty)+' → '+qty(m.after_qty):'')+'</small></span><strong class="'+(m.delta<0?'negative':'positive')+'">'+(m.delta>0?'+':'')+qty(m.delta)+' '+esc(m.unit_snapshot||m.unit)+'</strong>'+(button?'<button class="small-action" data-undo="'+esc(m.operation_id)+'">Rückgängig</button>':'')+'</div>';
  }).join(''):'<p class="hint">Noch keine Buchungen.</p>';
  $('movement-list').querySelectorAll('[data-undo]').forEach(b=>b.onclick=async()=>{
    b.disabled=true;const id=b.dataset.undo;
    try{
      const rows=await api('api/stock/undo-preview?id='+encodeURIComponent(id));
      const lines=rows.map(r=>r.name+' · '+r.full_path+': '+qty(r.after)+' → '+qty(r.before)+' '+r.unit);
      if(!confirm('Ganze Buchungsgruppe rückgängig machen? Stammdaten bleiben erhalten.\n'+lines.join('\n')))return;
      await api('api/stock/undo',{method:'POST',body:JSON.stringify({operation_id:id,confirmed:true})});await loadData();toast('Buchung storniert.');
    }catch(e){toast(e.message)}finally{b.disabled=false}
  });
}
function invalidateMerge(){mergeRevision++;$('merge-result').replaceChildren()}
$('merge-source').onchange=invalidateMerge;$('merge-target').onchange=invalidateMerge;
$('duplicates-check').onclick=async()=>{
  const root=$('duplicates-result');root.textContent='Suche …';
  try{
    const pairs=await api('api/items/duplicates');root.replaceChildren();
    if(!pairs.length){root.textContent='Keine Kandidaten anhand Name, Alias oder Artikelnummer.';return}
    for(const [a,b] of pairs){
      const btn=document.createElement('button');btn.type='button';btn.className='secondary-button';
      btn.textContent=a.name+' #'+a.id+' ('+qty(a.stock)+' '+a.unit+') ↔ '+b.name+' #'+b.id+' ('+qty(b.stock)+' '+b.unit+')';
      btn.onclick=()=>{$('merge-source').value=a.id;$('merge-target').value=b.id;invalidateMerge()};root.append(btn);
    }
  }catch(e){root.textContent=e.message}
};
$('merge-preview').onclick=async()=>{
  const source_id=Number($('merge-source').value),target_id=Number($('merge-target').value),root=$('merge-result'),rev=++mergeRevision;
  root.textContent='Vorschau wird erstellt …';
  if(!source_id||!target_id||source_id===target_id){root.textContent='Zwei unterschiedliche Artikel auswählen.';return}
  try{
    const p=await api('api/items/merge-preview',{method:'POST',body:JSON.stringify({source_id,target_id})});if(rev!==mergeRevision)return;
    root.replaceChildren();
    const lines=[
      p.source.name+' (#'+source_id+') → '+p.target.name+' (#'+target_id+')',
      'Gesamtbestand: '+qty(p.source.stock)+' + '+qty(p.target.stock)+' = '+qty(p.source.stock+p.target.stock)+' '+p.target.unit,
      'Bestände beider Datensätze werden je Lagerort addiert. Die Ziel-ID bleibt erhalten.',
      'Dokumente und alte Buchungen bleiben erhalten; Stammdatenkonflikte werden archiviert. Vorherige Rückgängig-Gruppen werden gesperrt.',
      'Zielname, Zustand und vorhandene Ziel-Stammdaten haben Vorrang. Mindestbestand: größerer Wert.',
      ...Object.entries(p.stock).map(([id,n])=>(state.locations.find(l=>l.id===Number(id))?.full_path||id)+': '+qty(n)+' '+p.target.unit)
    ];
    for(const line of lines){const n=document.createElement('p');n.textContent=line;root.append(n)}
    const btn=document.createElement('button');btn.type='button';btn.className='danger-button';btn.textContent='Artikel endgültig zusammenführen';root.append(btn);
    btn.onclick=async()=>{
      if(rev!==mergeRevision||!confirm('Dubletten bestätigt? Der Quellartikel wird entfernt; die Ziel-ID bleibt erhalten. Dies ist nicht per Storno umkehrbar.'))return;
      btn.disabled=true;
      try{await api('api/items/merge',{method:'POST',body:JSON.stringify({source_id,target_id,approval:p.approval,confirmed:true})});await loadData();$('duplicates-result').replaceChildren();root.textContent='Artikel zusammengeführt.';toast('Zusammenführung abgeschlossen.')}
      catch(e){root.textContent=e.message+' Erneut prüfen.'}
    };
  }catch(e){if(rev===mergeRevision)root.textContent=e.message}
};

$('merge-log-refresh').onclick=async()=>{
  const root=$('merge-log');
  try{const rows=await api('api/items/merges');root.replaceChildren();if(!rows.length)root.textContent='Noch keine Zusammenführungen.';
    for(const r of rows){const p=document.createElement('p');p.textContent=r.created_at+' · '+r.source+' #'+r.source_id+' → '+r.target+' #'+r.target_id;root.append(p)}
  }catch(e){root.textContent=e.message}
};
