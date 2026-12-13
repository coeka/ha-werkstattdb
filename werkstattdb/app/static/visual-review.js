'use strict';
(() => {
  const panel=document.getElementById('visual-review');
  const status=document.getElementById('visual-status');
  const root=document.getElementById('visual-cards');
  let busy=false, dirty=false, active=null, stamp='';
  const labels={name:'Artikel',hersteller:'Hersteller',modell:'Modell',menge:'Menge',einheit:'Einheit',lagerort:'Lagerort',richtung:'Richtung',beschreibung:'Beschreibung'};
  function node(parent,tag,text) {
    const n=document.createElement(tag); if(text!==undefined)n.textContent=text; parent.append(n); return n;
  }
  async function api(data) {
    const r=await fetch('./api/apple/visual',data?{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify(data)}:{cache:'no-store'});
    const v=await r.json(); if(!r.ok)throw Error(v.error||'HTTP '+r.status); return v;
  }
  function button(parent,text,handler,primary=false) {
    const b=node(parent,'button',text);b.type='button';b.className=primary?'primary-button':'secondary-button';b.addEventListener('click',handler);return b;
  }
  function render(v) {
    root.replaceChildren(); active=v;dirty=false;
    node(root,'h3',v.articles.length+' Artikel – Vorschau');
    node(root,'p','Original: '+v.original);
    const fields=[];
    v.articles.forEach((a,i)=>{
      const box=node(root,'article');box.className='panel';box.style.margin='12px 0';
      node(box,'h3',(i+1)+'. '+(a.fields.name||'Artikelname fehlt'));
      const row=v.rows[i];
      node(box,'p',row.item_id?'Vorhandener Artikel':a.item_candidates.length>1?'Artikel mehrdeutig':'Kein Treffer – ggf. Neuanlage');
      if(!row.location_id) node(box,'p','Lagerort nicht eindeutig – ggf. Neuanlage.');
      if(a.fields.hersteller&&!row.manufacturer_id)node(box,'p','Hersteller nicht eindeutig – ggf. Neuanlage.');
      if(row.location_name)node(box,'p','Zugeordneter Lagerort: '+row.location_name);
      if(a.item_candidates.length)node(box,'p','Treffer: '+a.item_candidates.map(x=>[x.name,x.model,x.unit].filter(Boolean).join(' · ')).join('; '));
      if(a.location_names.length)node(box,'p','Lagerorte: '+a.location_names.join('; '));
      const inputs={};
      for(const [key,label] of Object.entries(labels)){
        const l=node(box,'label',label);let input;
        if(key==='richtung'){
          input=node(l,'select');for(const [val,txt] of [['','Bitte wählen'],['in','Zugang'],['out','Entnahme']]){const opt=node(input,'option',txt);opt.value=val;}
        }else{input=node(l,'input');input.type=key==='menge'?'number':'text';if(key==='menge'){input.step='any';input.min='0';}else input.maxLength=500;}
        input.value=a.fields[key]??'';inputs[key]=input;
        input.addEventListener('input',()=>{dirty=true;commit.disabled=true;status.textContent='Änderungen bitte zuerst prüfen.';});
      }
      fields.push(inputs);
    });
    for(const q of [...new Set([...v.questions,...v.warnings,...v.blockers])])node(root,'p',q);
    if(!v.can_commit)node(root,'p',v.blockers.length?'Bitte Pflichtangaben und Zuordnungen korrigieren.':'Buchungen sind deaktiviert.');
    const actions=node(root,'div');actions.className='dialog-actions';
    const base=()=>({session:v.session,revision:v.revision});
    async function act(event,extra={}){
      if(busy)return;busy=true;for(const b of root.querySelectorAll('button,input,select'))b.disabled=true;
      try{
        const r=await api({...base(),event,...extra});
        if(event==='revise'){render(r);status.textContent='Änderungen geprüft. Nichts gebucht.';}
        else{active=null;dirty=false;stamp='';root.replaceChildren();status.textContent=event==='commit'?r.speech:'Vorschau verworfen. Nichts gebucht.';if(event==='commit'&&typeof loadData==='function')await loadData();await refresh(true);}
      }catch(e){status.textContent=e.message+' Bestand prüfen, bevor du erneut buchst.';}
      finally{busy=false;for(const b of root.querySelectorAll('button,input,select'))b.disabled=false;if(active===v)commit.disabled=dirty||!v.can_commit;else if(active)root.querySelector('button.primary-button').disabled=!active.can_commit;}
    }
    button(actions,'Abbrechen',()=>act('cancel'));
    button(actions,'Änderungen prüfen',()=>act('revise',{output:{artikel:fields.map(inputs=>Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value.trim()===''?null:k==='menge'?Number(i.value):i.value.trim()])))}}));
    const commit=button(actions,'Jetzt verbindlich buchen',()=>{if(!dirty&&v.can_commit)act('commit',{confirmed:true});},true);
    commit.disabled=!v.can_commit;
  }
  async function refresh(force=false){
    if((busy&&!force)||dirty)return;
    try{
      const data=await api();const key=data.reviews.map(v=>v.session+v.revision).join(',');
      if(!force&&key===stamp)return;stamp=key;
      if(!data.reviews.length){root.replaceChildren();active=null;return;}
      panel.hidden=false;
      if(data.reviews.length===1){render(data.reviews[0]);panel.scrollIntoView({block:'start'});}
      else{root.replaceChildren();active=null;node(root,'h3','Offene Vorschauen');for(const v of data.reviews)button(root,v.articles.map(a=>a.fields.name||'?').join(', '),()=>render(v));}
    }catch(e){status.textContent=e.message;}
  }
  document.getElementById('visual-refresh').addEventListener('click',()=>{if(!dirty)refresh(true);else status.textContent='Bitte Änderungen prüfen oder abbrechen.';});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  window.addEventListener('focus',()=>refresh());
  refresh();
})();
