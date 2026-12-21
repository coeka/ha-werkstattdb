'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const input=el('import-text'),file=el('import-file'),root=el('import-result'),status=el('import-status'),check=el('import-preview');
  let busy=false,version=0;
  const fmt=n=>new Intl.NumberFormat('de-DE',{maximumFractionDigits:8}).format(n);
  function node(parent,tag,text){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;parent.append(n);return n;}
  function invalidate(){version++;root.replaceChildren();status.textContent='Datei erneut prüfen. Nichts gebucht.';}
  function setBusy(v){busy=v;input.disabled=v;file.disabled=v;check.disabled=v;for(const b of root.querySelectorAll('button,input,select'))b.disabled=v;}
  async function api(path,data){
    const body=JSON.stringify(data);
    if(new Blob([body]).size>1000000)throw Error('Anfrage größer als 1 MB.');
    const r=await fetch('./api/import/'+path,{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body});
    const v=await r.json();if(!r.ok)throw Error(v.error||'HTTP '+r.status);return v;
  }
  input.addEventListener('input',invalidate);
  file.addEventListener('change',async()=>{
    const f=file.files[0];if(!f)return;
    const seq=++version;root.replaceChildren();input.value='';
    if(f.size>1000000){status.textContent='Datei größer als 1 MB.';return;}
    try{const content=await f.text();if(seq!==version)return;input.value=content;invalidate();}
    catch(e){status.textContent=e.message;}
  });
  el('import-example').onclick=()=>{
    const a=crypto.getRandomValues(new Uint8Array(16));a[6]=(a[6]&15)|64;a[8]=(a[8]&63)|128;
    const hex=Array.from(a,x=>x.toString(16).padStart(2,'0')).join('');
    const id=hex.slice(0,8)+'-'+hex.slice(8,12)+'-'+hex.slice(12,16)+'-'+hex.slice(16,20)+'-'+hex.slice(20);
    const example={format:'werkstattdb-inventur-v1',import_id:id,lagerorte:[['Garage','Schrank 5','Fach 3']],artikel:[{name:'Schrauben M8 x 30',typ:'Verbrauchsmaterial',menge:50,einheit:'Stück',lagerort:['Garage','Schrank 5','Fach 2','Kiste 3']}]};
    const url=URL.createObjectURL(new Blob([JSON.stringify(example,null,2)],{type:'application/json'}));
    const aTag=document.createElement('a');aTag.href=url;aTag.download='WerkstattDB-Beispiel.json';aTag.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  function render(p,data){
    root.replaceChildren();
    node(root,'h3',p.rows.length+' Artikelpositionen · '+p.new_items.length+' neue Artikel · '+p.new_locations.length+' neue Lagerorte · '+p.new_makers.length+' neue Hersteller');
    node(root,'p','Gezählter Bestand ersetzt ausschließlich den Bestand am jeweils angegebenen Lagerort. Nicht aufgeführte Bestände werden nicht geändert.');
    if(p.price_rows?.length)node(root,'p',p.price_rows.filter(r=>!r.already_exists).length+' neue Preisangaben; '+p.price_rows.filter(r=>r.already_exists).length+' bereits vorhanden. Preise ändern keine Bestandsmenge.');
    if(p.new_locations.length){
      const d=node(root,'details');d.open=true;node(d,'summary','Neue Lagerorte ('+p.new_locations.length+')');
      for(const l of p.new_locations)node(d,'p',l.path.join(' › '));
    }
    if(p.new_makers.length)node(root,'p','Neue Hersteller: '+p.new_makers.map(m=>m.name).join(', '));
    for(const w of p.warnings)node(root,'p',w);
    p.rows.forEach((r,i)=>{
      const box=node(root,'article');box.className='panel';box.style.margin='12px 0';
      const a=r.article,m=r.matched_item;
      node(box,'h3',(i+1)+'. '+a.name);
      node(box,'p',[a.hersteller,a.modell,a.artikelnummer,a.seriennummer].filter(Boolean).join(' · ')||'Keine weiteren Kennungen angegeben');
      if(a.beschreibung)node(box,'p',a.beschreibung);
      if(a.synonyme)node(box,'p','Alternative Namen: '+a.synonyme);
      if(a.eigenschaften)node(box,'p',Object.entries(a.eigenschaften).map(([k,v])=>k+': '+v).join(' · '));
      for(const pr of a.preise||[])node(box,'p','Preis: '+priceLabel(pr)+' · '+priceNumber(pr.pack_price)+' € / '+fmt(pr.pack_qty)+' '+a.einheit+' · '+priceNumber(pr.pack_price/pr.pack_qty)+' € je '+a.einheit);
      node(box,'p',r.path.join(' › '));
      node(box,'p',r.existing_item?'Vorhandener Artikel #'+r.item_id+' · '+[m.name,r.matched_maker,m.model,m.part_number,m.serial_number].filter(Boolean).join(' · '):'NEU: Artikel wird angelegt');
      node(box,'p','Bestand: '+fmt(r.before)+' → '+fmt(r.after)+' '+a.einheit+' ('+(r.delta>0?'+':'')+fmt(r.delta)+')');
      const d=node(box,'details');node(d,'summary','Position korrigieren');
      const fields={name:'Artikel',hersteller:'Hersteller',modell:'Modell',artikelnummer:'Artikelnummer',seriennummer:'Seriennummer',beschreibung:'Beschreibung',typ:'Typ',einheit:'Einheit',menge:'Gezählte Menge',lagerort:'Vollständiger Pfad (› als Trenner)'};
      for(const [k,l] of Object.entries(fields)){
        const label=node(d,'label',l),field=node(label,'input');
        field.type=k==='menge'?'number':'text';if(k==='menge'){field.min='0';field.step='any';}
        field.value=k==='lagerort'?a.lagerort.join(' › '):a[k]??'';
        field.addEventListener('change',()=>{
          data.artikel[i][k]=k==='menge'?(field.value.trim()===''?null:Number(field.value)):k==='lagerort'?field.value.split('›').map(s=>s.trim()):field.value.trim();
          input.value=JSON.stringify(data,null,2);invalidate();
        });
      }
      const remove=node(d,'button','Position entfernen');remove.type='button';remove.className='secondary-button';
      remove.onclick=()=>{data.artikel.splice(i,1);input.value=JSON.stringify(data,null,2);invalidate();};
    });
    function consent(text){
      const l=node(root,'label',text+' '),b=node(l,'input');b.type='checkbox';b.style.width='auto';b.style.height='auto';return b;
    }
    const newCheck=p.has_new?consent('Neuanlagen ausdrücklich bestätigen'):null;
    const stockCheck=p.changes_existing?consent('Änderung bereits erfasster Bestände ausdrücklich bestätigen'):null;
    const commit=node(root,'button','Import verbindlich bestätigen');commit.type='button';commit.className='primary-button';
    const cancel=node(root,'button','Vorschau verwerfen');cancel.type='button';cancel.className='secondary-button';cancel.onclick=invalidate;
    const sync=()=>commit.disabled=busy||!!(newCheck&&!newCheck.checked)||!!(stockCheck&&!stockCheck.checked);
    if(newCheck)newCheck.onchange=sync;if(stockCheck)stockCheck.onchange=sync;sync();
    commit.onclick=async()=>{
      if(commit.disabled||busy)return;
      setBusy(true);
      try{
        const result=await api('commit',{data,approval:p.approval,confirmed:true,confirm_new:!!newCheck?.checked,confirm_existing:!!stockCheck?.checked});
        root.replaceChildren();input.value='';file.value='';
        status.textContent='Import abgeschlossen: '+result.articles+' Positionen, '+result.movements+' Bestandsänderungen, '+result.new_locations+' neue Lagerorte, '+(result.prices||0)+' neue Preisangaben.';
        if(typeof loadData==='function')await loadData();
      }catch(e){root.replaceChildren();status.textContent=e.message+' Vor einem erneuten Import Bestand bzw. Importstatus prüfen.';}
      finally{setBusy(false);}
    };
  }
  check.onclick=async()=>{
    if(busy)return;root.replaceChildren();setBusy(true);
    try{const data=JSON.parse(input.value);const p=await api('preview',data);status.textContent='Vorschau bereit. Nichts gebucht.';setBusy(false);render(p,data);}
    catch(e){status.textContent=e.message;setBusy(false);}
  };
})();
