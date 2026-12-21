'use strict';
let warehouseData=null,purchaseData=null,batchRows=[],batchApproval=null,batchRevision=0;
const ipEl=id=>document.getElementById(id);
const ipVal=id=>ipEl(id).value;
const ipNum=id=>Number(ipVal(id));
function plusNode(root,tag,text){const n=document.createElement(tag);if(text!=null)n.textContent=text;root.append(n);return n}
function plusButton(root,text,fn,primary=false){const b=plusNode(root,'button',text);b.type='button';b.className=primary?'primary-button':'secondary-button';b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){toast(e.message)}finally{b.disabled=false}};return b}
function plusRow(root,text){const r=plusNode(root,'div');r.className='plus-row';plusNode(r,'span',text);return r}
function plusStatus(id,text){ipEl(id).textContent=text}
function money(n){return new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR'}).format(n)}
function pathName(id){return state.locations.find(l=>l.id===id)?.full_path||('#'+id)}
function refreshPlusSelectors(){
  for(const id of ['suggest-item','batch-add-item','variant-item','offer-item'])fillSelect(id,state.items,x=>x.name+' · #'+x.id);
  fillSelect('remnant-item',state.items.filter(i=>['Material','Verbrauchsmaterial'].includes(i.item_type)),x=>x.name+' · '+qty(x.stock)+' '+x.unit);
  for(const id of ['batch-source','batch-target','remnant-source','remnant-target'])fillSelect(id,state.locations,x=>x.full_path);
  for(const id of ['offer-supplier','order-supplier'])fillSelect(id,state.suppliers,x=>x.name);
}
async function plusAction(group,action,data,promptText){
  if(promptText&&!confirm(promptText))return false;
  try{const r=await api('api/'+group+'/'+action,{method:'POST',body:JSON.stringify({...data,confirmed:true})});await loadData();if(group==='warehouse')await refreshWarehouse();if(group==='purchasing')await refreshPurchasing();toast('Gespeichert.');return r}
  catch(e){plusStatus(group==='warehouse'?'warehouse-status':'purchase-status',e.message);toast(e.message);return false}
}
async function refreshWarehouse(){
  try{
    warehouseData=await api('api/warehouse');refreshPlusSelectors();
    const occ=ipEl('warehouse-occupancy');occ.replaceChildren();
    for(const l of warehouseData.locations){
      const row=plusRow(occ,l.full_path+' · '+l.positions+' direkte Positionen · '+l.subtree_positions+' inkl. Unterorte'+(l.capacity?' · Sollkapazität '+l.capacity:''));
      const check=plusNode(row,'input');check.type='checkbox';check.dataset.qrId=l.id;check.setAttribute('aria-label','QR auswählen: '+l.full_path);
      plusButton(row,'Kapazität',()=>{const v=prompt('Maximale Artikelpositionen (0 = keine Aufteilung):',l.capacity||0);if(v===null)return;return plusAction('warehouse','capacity',{location_id:l.id,positions:Number(v)},'Kapazität speichern?')});
    }
    const variants=ipEl('variant-result');variants.replaceChildren();plusNode(variants,'h3','Artikelfamilien');for(const v of warehouseData.variants){const r=plusRow(variants,v.family+' · '+v.label+' · '+v.name);plusButton(r,'Öffnen',()=>showItem(v.item_id))}
    const remnants=ipEl('remnant-result');remnants.replaceChildren();plusNode(remnants,'h3','Reststücke nach Länge');for(const r of warehouseData.remnants){const row=plusRow(remnants,r.name+' · '+qty(r.length_mm)+' mm'+(r.width_mm?' × '+qty(r.width_mm)+' mm':'')+' · Bestand '+qty(r.stock));plusButton(row,'Öffnen',()=>showItem(r.item_id))}
  }catch(e){plusStatus('warehouse-status',e.message)}
}
ipEl('warehouse-refresh').onclick=refreshWarehouse;
ipEl('warehouse-qr').onclick=()=>{
  const ids=[...document.querySelectorAll('[data-qr-id]:checked')].map(e=>Number(e.dataset.qrId));if(!ids.length)return toast('Etiketten auswählen.');
  const w=window.open('','_blank');if(!w)return toast('Pop-up erlauben.');
  const rows=state.locations.filter(x=>ids.includes(x.id));
  w.document.write('<html><meta charset="utf-8"><title>WerkstattDB – Etiketten</title><style>body{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;font:14px Arial}article{text-align:center;border:1px solid #ddd;padding:8px;break-inside:avoid}img{width:125px;display:block;margin:auto}</style>'+rows.map(l=>'<article><b>'+esc(l.full_path)+'</b><img src="'+esc(new URL('api/locations/'+l.id+'/qr.svg',document.baseURI).href)+'"><small>'+esc(l.qr_token)+'</small></article>').join('')+'<script>window.onload=()=>window.print()<\/script></html>');w.document.close();
};
ipEl('suggest-run').onclick=async()=>{const root=ipEl('suggest-result');root.textContent='Suche …';try{const rows=await api('api/warehouse/suggestions?item_id='+ipNum('suggest-item'));root.replaceChildren();for(const r of rows)plusRow(root,r.full_path+' · '+(r.existing?'bereits vorhanden, ':'')+r.related+' verwandte Positionen');if(!rows.length)root.textContent='Keine belastbaren Vorschläge.'}catch(e){root.textContent=e.message}};
function invalidateBatch(){batchRevision++;batchApproval=null;ipEl('warehouse-batch-result').replaceChildren()}
function renderWarehouseBatch(){
  invalidateBatch();const root=ipEl('warehouse-batch-rows');root.replaceChildren();
  for(const row of batchRows){const r=plusRow(root,row.name+' · Soll/Ist aktuell '+qty(row.quantity)+' '+row.unit);const enabled=plusNode(r,'input');enabled.type='checkbox';enabled.checked=!!row.selected;enabled.setAttribute('aria-label','Artikel auswählen '+row.name);const input=plusNode(r,'input');input.type='number';input.min='0';input.step='any';input.value=row.counted??'';input.setAttribute('aria-label','Menge '+row.name);enabled.onchange=()=>{row.selected=enabled.checked;invalidateBatch()};input.oninput=()=>{row.counted=input.value;row.selected=true;enabled.checked=true;invalidateBatch()}}
}
ipEl('batch-kind').onchange=()=>{ipEl('batch-target-label').hidden=ipVal('batch-kind')!=='transfer';batchRows=[];renderWarehouseBatch()};
ipEl('batch-source').onchange=()=>{batchRows=[];renderWarehouseBatch()};ipEl('batch-target').onchange=invalidateBatch;
ipEl('batch-load').onclick=async()=>{try{batchRows=await api('api/warehouse/count?location_id='+ipNum('batch-source'));renderWarehouseBatch()}catch(e){toast(e.message)}};
ipEl('batch-add').onclick=()=>{const i=state.items.find(i=>i.id===ipNum('batch-add-item'));if(!i||batchRows.some(r=>r.item_id===i.id))return;batchRows.push({item_id:i.id,name:i.name,unit:i.unit,quantity:0});renderWarehouseBatch()};
ipEl('warehouse-batch-preview').onclick=async()=>{
  const root=ipEl('warehouse-batch-result');invalidateBatch();const chosen=batchRows.filter(r=>r.selected);
  if(!chosen.length||chosen.some(r=>r.counted===''||r.counted==null)){root.textContent='Positionen auswählen und jede Menge ausdrücklich eingeben.';return}
  const revision=batchRevision;const d={kind:ipVal('batch-kind'),location_id:ipNum('batch-source'),target_id:ipNum('batch-target'),rows:chosen.map(r=>({item_id:r.item_id,quantity:Number(r.counted)}))};
  try{const p=await api('api/warehouse/preview',{method:'POST',body:JSON.stringify(d)});if(revision!==batchRevision)return;batchApproval=p.approval;root.replaceChildren();plusNode(root,'p','Vorschau · '+p.source_path+(p.target_path?' → '+p.target_path:''));for(const r of p.rows)plusRow(root,r.name+' · '+qty(r.before)+' → '+qty(r.after)+' '+r.unit+(p.target_path?' | Ziel '+qty(r.target_before)+' → '+qty(r.target_after):''));
    plusButton(root,'Ausgewählte Positionen buchen',async()=>{if(batchApproval!==p.approval)return;if(!confirm('Diese Vorschau verbindlich buchen? Nicht ausgewählte Artikel bleiben unverändert.'))return;await api('api/warehouse/commit',{method:'POST',body:JSON.stringify({...d,approval:p.approval,confirmed:true})});batchRows=[];renderWarehouseBatch();await loadData();await refreshWarehouse();toast('Gebucht.')},true)
  }catch(e){root.textContent=e.message}
};
ipEl('variant-form').onsubmit=e=>{e.preventDefault();plusAction('warehouse','variant',{item_id:ipNum('variant-item'),family:ipVal('variant-family'),label:ipVal('variant-label')},'Variante zuordnen?')};
ipEl('remnant-form').onsubmit=e=>{e.preventDefault();plusAction('warehouse','remnant',{item_id:ipNum('remnant-item'),location_id:ipNum('remnant-source'),target_id:ipNum('remnant-target'),source_quantity:ipNum('remnant-qty'),length_mm:ipNum('remnant-length'),width_mm:ipNum('remnant-width'),thickness_mm:ipNum('remnant-thick')},'Ausgangsmaterial um angegebene Menge reduzieren und gemessenes Reststück als separaten Artikel buchen?')};
function updateOrderOffer(){const order=purchaseData?.orders.find(o=>o.id===ipNum('order-id'));fillSelect('order-offer',(purchaseData?.offers||[]).filter(o=>o.supplier_id===order?.supplier_id),o=>o.name+' · '+qty(o.pack_qty)+' '+o.unit+' · '+money(o.pack_price))}
ipEl('order-id').onchange=updateOrderOffer;
async function manageReceipt(line){
  const root=ipEl('receive-matches');root.replaceChildren();plusNode(root,'h3',line.name+' · Bestellung #'+line.order_id);plusNode(root,'p','Offen: '+qty(line.quantity-line.received)+' '+line.unit);
  const sel=plusNode(root,'select');sel.setAttribute('aria-label','Ziellagerort');for(const l of state.locations){const o=plusNode(sel,'option',l.full_path);o.value=l.id}const inp=plusNode(root,'input');inp.type='number';inp.step='any';inp.min='0.000001';inp.value=line.quantity-line.received;inp.setAttribute('aria-label','Empfangene Menge');
  plusButton(root,'Wareneingang bestätigen',async()=>{if(!sel.value)return toast('Lagerort wählen.');const r=await plusAction('purchasing','receive',{line_id:line.id,location_id:Number(sel.value),quantity:Number(inp.value),expected_received:line.received},'Wareneingang verbindlich buchen?');if(r)root.replaceChildren()},true);
  ipEl('receive-matches').scrollIntoView({block:'center'});
}
async function refreshPurchasing(){
  try{
    purchaseData=await api('api/purchasing');refreshPlusSelectors();
    fillSelect('order-id',purchaseData.orders.filter(o=>o.status==='Entwurf'),o=>'#'+o.id+' · '+o.supplier+' · '+o.reference);updateOrderOffer();
    const offers=ipEl('offers-result');offers.replaceChildren();plusNode(offers,'h3','Gespeicherte Angebote');
    for(const o of purchaseData.offers)plusRow(offers,o.name+' · '+o.supplier+' · '+qty(o.pack_qty)+' '+o.unit+' / '+money(o.pack_price)+' · '+money(o.pack_price/o.pack_qty)+' je '+o.unit);
    const shop=ipEl('purchase-shopping');shop.replaceChildren();let group=null;
    for(const x of [...purchaseData.shopping].sort((a,b)=>(a.supplier||'Ohne Händler').localeCompare(b.supplier||'Ohne Händler'))){
      if(group!==(x.supplier||'Ohne Händler')){group=x.supplier||'Ohne Händler';plusNode(shop,'h4',group)}
      plusRow(shop,x.name+' · Bedarf '+qty(x.need)+' '+x.unit+(x.packages?' · '+x.packages+' Packungen = '+qty(x.order_quantity)+' · '+money(x.estimated):' · Preis unbekannt'));
    }
    if(!purchaseData.shopping.length)plusNode(shop,'p','Derzeit kein zusätzlicher Mindestbestandsbedarf.');
    const orders=ipEl('orders-result');orders.replaceChildren();
    for(const o of purchaseData.orders){const card=plusNode(orders,'article');card.className='panel';plusNode(card,'h3','#'+o.id+' · '+o.supplier+' · '+o.status);plusNode(card,'p',o.reference+' · '+money(o.total));
      if(o.status==='Entwurf')plusButton(card,'Als bestellt markieren',()=>plusAction('purchasing','status',{order_id:o.id,status:'Bestellt'},'Bestellung als aufgegeben markieren? Es wird keine externe Bestellung gesendet.'));
      if(['Entwurf','Bestellt','Teilweise'].includes(o.status))plusButton(card,'Stornieren',()=>plusAction('purchasing','status',{order_id:o.id,status:'Storniert'},'Offene Bestellung stornieren? Bereits erhaltene Bestände bleiben bestehen.'));
      for(const l of o.lines){const row=plusRow(card,l.name+' · '+qty(l.received)+' / '+qty(l.quantity)+' '+l.unit);
        if(o.status==='Entwurf')plusButton(row,'Entfernen',()=>plusAction('purchasing','remove-line',{line_id:l.id},'Entwurfsposition entfernen?'));
        if(['Bestellt','Teilweise'].includes(o.status)&&l.received<l.quantity)plusButton(row,'Wareneingang',()=>manageReceipt(l));
      }
      for(const r of o.receipts)plusNode(card,'p',r.created_at+' · '+r.name+' · +'+qty(r.quantity)+' · '+pathName(r.location_id));
      for(const d of o.documents){const a=plusNode(card,'a',d.name);a.href=new URL('api/purchasing/document/'+d.id,document.baseURI).href;a.download='';a.className='secondary-button'}
      const file=plusNode(card,'input');file.type='file';file.accept='application/pdf,image/jpeg,image/png';file.setAttribute('aria-label','Kaufbeleg zur Bestellung #'+o.id);
      plusButton(card,'Beleg hinterlegen',async()=>{const f=file.files[0];if(!f||f.size>8000000)return toast('PDF/JPEG/PNG bis 8 MB wählen.');await plusAction('purchasing','document',{order_id:o.id,name:f.name,data:await fileData(f)},'Beleg lokal speichern?')});
    }
    const hist=ipEl('prices-result');hist.replaceChildren();for(const p of purchaseData.prices)plusRow(hist,(p.price_date||p.created_at)+' · '+p.name+' · '+(p.supplier||'Ohne Lieferant')+' · '+priceNumber(p.pack_price)+' € / '+qty(p.pack_qty)+' '+p.unit+' · '+priceNumber(p.pack_price/p.pack_qty)+' € je '+p.unit+' · '+p.source);
  }catch(e){plusStatus('purchase-status',e.message)}
}
ipEl('purchase-refresh').onclick=refreshPurchasing;
ipEl('offer-form').onsubmit=e=>{e.preventDefault();plusAction('purchasing','offer',{item_id:ipNum('offer-item'),supplier_id:ipNum('offer-supplier'),sku:ipVal('offer-sku'),pack_qty:ipNum('offer-pack'),pack_price:ipNum('offer-price')},'Preis speichern?')};
ipEl('order-form').onsubmit=e=>{e.preventDefault();plusAction('purchasing','order',{supplier_id:ipNum('order-supplier'),reference:ipVal('order-reference')},'Bestellentwurf erstellen?')};
ipEl('order-line-form').onsubmit=e=>{e.preventDefault();plusAction('purchasing','line',{order_id:ipNum('order-id'),offer_id:ipNum('order-offer'),packages:ipNum('order-packs')},'Bestellposition hinzufügen?')};
function downloadPlus(filename,text,type='text/plain'){const u=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=u;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(u),2000)}
ipEl('purchase-download').onclick=()=>{const rows=(purchaseData?.shopping||[]).sort((a,b)=>(a.supplier||'').localeCompare(b.supplier||''));downloadPlus('WerkstattDB-Einkaufsliste.txt',rows.map(r=>(r.supplier||'Ohne Händler')+' · '+r.name+' · '+qty(r.order_quantity)+' '+r.unit+(r.packages?' ('+r.packages+' Pack.) · '+money(r.estimated):'')).join('\n'))};
async function receiptSearch(image){const root=ipEl('receive-matches');root.textContent='Prüfe …';try{const d=await api('api/purchasing/receipt-preview',{method:'POST',body:JSON.stringify(image?{image}:{text:ipVal('receive-text')})});ipEl('receive-text').value=d.text;root.replaceChildren();for(const l of d.lines){const row=plusRow(root,l.name+' · Bestellung #'+l.order_id+' · offen '+qty(l.quantity-l.received)+' '+l.unit);plusButton(row,'Prüfen',()=>manageReceipt(l))}if(!d.lines.length)root.textContent='Keine passenden offenen Bestellpositionen. Bestellung manuell auswählen.'}catch(e){root.textContent=e.message}}
ipEl('receive-search').onclick=()=>receiptSearch();ipEl('receive-ocr').onclick=async()=>{const f=ipEl('receive-photo').files[0];if(!f||f.size>8000000)return toast('Foto bis 8 MB auswählen.');await receiptSearch(await fileData(f))};
async function refreshStatistics(){
  try{const d=await api('api/statistics?days='+ipNum('stats-days')),root=ipEl('stats-result');root.replaceChildren();const metrics=plusNode(root,'div');metrics.className='plus-metrics';
    for(const [label,v] of [['Artikel',d.articles],['Bestandswert (geschätzt)',money(d.stock_value)],['Davon Einkaufspreisbasis',money(d.purchase_basis_value)],['Davon Schätzwertbasis',money(d.estimate_basis_value)],['Davon Angebotsbasis',money(d.offer_basis_value)],['Bewertete Artikel',d.priced_articles+' · '+d.unpriced_articles+' ohne Preis'],['Wareneingangswert (Zeitraum)',money(d.purchase_cost)]]){const card=plusNode(metrics,'div');plusNode(card,'p',label);plusNode(card,'strong',v)}
    plusNode(root,'p','Bestandswert anhand bekannter Einkaufspreise, ersatzweise Schätz-/Angebotswerten. Unbekannte Preise nicht als null angesetzt. Wareneingangswert enthält nur gebuchte Bestellwareneingänge, keine historischen Preisimporte.');
    plusNode(root,'h3','Bestände nach Einheit');for(const [u,q] of Object.entries(d.units))plusRow(root,qty(q)+' '+u);
    plusNode(root,'h3','Entnahmen (ohne Umbuchungen, Korrekturen und Stornos)');for(const r of d.withdrawals)plusRow(root,qty(r.quantity)+' '+r.unit);if(!d.withdrawals.length)plusNode(root,'p','Keine erfassten Entnahmen.');
    const chart=(title,rows,key)=>{plusNode(root,'h3',title);const max=Math.max(1,...rows.map(r=>r[key]));for(const r of rows){plusNode(root,'p',r.name+' · '+qty(r[key]));const bar=plusNode(root,'div');bar.className='plus-bar';const fill=plusNode(bar,'div');fill.style.width=(100*r[key]/max)+'%'}if(!rows.length)plusNode(root,'p','Keine Daten im Zeitraum.')};
    chart('Häufigste Entnahmen / Ausleihen',d.top,'movements');chart('Ausgeliehene Werkzeuge',d.loans,'loans');
    plusNode(root,'h3','Bestand ohne gebuchte Bewegung im Zeitraum');for(const r of d.unused){const row=plusRow(root,r.name+' · '+qty(r.stock)+' '+r.unit);plusButton(row,'Öffnen',()=>showItem(r.id))}if(!d.unused.length)plusNode(root,'p','Keine älteren Artikel ohne Bewegungen.');
  }catch(e){plusStatus('stats-status',e.message)}
}
ipEl('stats-refresh').onclick=refreshStatistics;ipEl('stats-days').onchange=refreshStatistics;
async function refreshBackups(){
  const root=ipEl('backup-list');try{const d=await api('api/admin/backups');root.replaceChildren();ipEl('backup-cancel').hidden=!d.pending;
    if(d.pending)plusNode(root,'p','Wiederherstellung ist für nächsten Add-on-Neustart vorgemerkt. Änderungen seit Sicherung werden dann ersetzt.');
    for(const f of d.files){const row=plusRow(root,f.name+' · '+(f.size/1048576).toFixed(2)+' MB');const a=plusNode(row,'a','Herunterladen');a.href=new URL('api/admin/download?name='+encodeURIComponent(f.name),document.baseURI).href;a.download=f.name;
      plusButton(row,'Wiederherstellen',async()=>{if(!confirm('Diese Datenbanksicherung beim nächsten Add-on-Neustart einsetzen? Alle seitdem erfolgten Datenbankänderungen werden ersetzt. Aktueller Stand wird vor Wiederherstellung separat gesichert.'))return;await api('api/admin/restore',{method:'POST',body:JSON.stringify({name:f.name,confirmed:true})});await refreshBackups()});
    }
  }catch(e){root.textContent=e.message}
}
ipEl('backup-refresh').onclick=refreshBackups;
ipEl('backup-create').onclick=async()=>{try{await api('api/admin/snapshot',{method:'POST',body:JSON.stringify({confirmed:true})});await refreshBackups()}catch(e){plusStatus('backup-status',e.message)}};
ipEl('backup-check').onclick=async()=>{try{const r=await api('api/admin/check');plusStatus('backup-status','Integrität und Fremdschlüssel OK · '+r.articles+' Artikel · '+r.locations+' Lagerorte')}catch(e){plusStatus('backup-status',e.message)}};
ipEl('backup-export').onclick=async()=>{try{const d=await api('api/admin/export');downloadPlus('WerkstattDB-Datenexport.json',JSON.stringify(d,null,2),'application/json')}catch(e){plusStatus('backup-status',e.message)}};
ipEl('backup-upload').onclick=async()=>{const f=ipEl('backup-upload-file').files[0];if(!f||f.size>128*1024*1024)return toast('SQLite-Datei bis 128 MB wählen.');try{const res=await fetch(new URL('api/admin/upload',document.baseURI),{method:'POST',body:f,headers:{'Content-Type':'application/octet-stream'}});const r=await res.json();if(!res.ok)throw Error(r.error);plusStatus('backup-status','Sicherung geprüft: '+r.articles+' Artikel, '+r.locations+' Lagerorte. Zum Wiederherstellen separat auswählen.');await refreshBackups()}catch(e){plusStatus('backup-status',e.message)}};
ipEl('backup-cancel').onclick=async()=>{try{await api('api/admin/cancel',{method:'POST',body:JSON.stringify({confirmed:true})});await refreshBackups()}catch(e){plusStatus('backup-status',e.message)}};
