'use strict';
(() => {
  const panel=document.getElementById('visual-review');
  const status=document.getElementById('visual-status');
  const root=document.getElementById('visual-cards');
  let busy=false, dirty=false, active=null, stamp='', generation=0, syncControls=()=>{};
  const labels={name:'Artikel',hersteller:'Hersteller',modell:'Modell',menge:'Menge',einheit:'Einheit',lagerort:'Lagerort',richtung:'Richtung',beschreibung:'Beschreibung'};
  const required=new Set(['name','menge','einheit','lagerort','richtung']);
  const fmt=n=>new Intl.NumberFormat('de-DE',{maximumFractionDigits:6}).format(n);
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
    const original=node(root,'details');node(original,'summary','Gesprochenen Originaltext anzeigen');node(original,'p',v.original);
    const list=node(root,'div');
    const fields=[];
    let commit, check, add, revise;
    const markDirty=()=>{dirty=true; if(check)check.checked=false;status.textContent='Änderungen bitte zuerst prüfen.';syncControls();};
    function addCard(a,row) {
      const box=node(list,'article');box.className='panel';box.style.margin='12px 0';
      const f=a.fields;
      node(box,'h3',f.name||'Neuer Eintrag');
      node(box,'p', (f.richtung==='in'?'+':f.richtung==='out'?'−':'')+(f.menge??'?')+' '+(f.einheit||'')+' · '+(row.location_name||f.lagerort||'Lagerort fehlt'));
      if(f.hersteller||f.modell)node(box,'p',[f.hersteller,f.modell].filter(Boolean).join(' · '));
      if(f.beschreibung)node(box,'p',f.beschreibung);
      if(row.new_article)node(box,'p','NEU: Artikel wird angelegt.');
      else if(row.item_id)node(box,'p','Vorhandener Artikel');
      else node(box,'p','Artikel noch nicht eindeutig zugeordnet.');
      if(row.new_location)node(box,'p','NEU: Lagerort wird angelegt.');
      if(row.new_manufacturer)node(box,'p','NEU: Hersteller wird angelegt.');
      if(row.stock_before!=null)node(box,'p','Bestand am Lagerort: '+fmt(row.stock_before)+' → '+fmt(row.stock_after)+' '+(f.einheit||''));
      const editor=node(box,'details');node(editor,'summary','Angaben bearbeiten');
      editor.open=!f.name||[...required].some(k=>f[k]==null)||a.item_candidates.length>1||a.location_names.length>1;
      if(a.item_candidates.length)node(editor,'p','Treffer: '+a.item_candidates.map(x=>[x.name,x.model,x.unit].filter(Boolean).join(' · ')).join('; '));
      if(a.location_names.length)node(editor,'p','Lagerorte: '+a.location_names.join('; '));
      const inputs={};
      for(const [key,label] of Object.entries(labels)){
        const l=node(editor,'label',label+(required.has(key)?' *':''));let input;
        if(key==='richtung'){
          input=node(l,'select');for(const [val,txt] of [['','Bitte wählen'],['in','Zugang'],['out','Entnahme']]){const opt=node(input,'option',txt);opt.value=val;}
        }else{input=node(l,'input');input.type=key==='menge'?'number':'text';if(key==='menge'){input.step='any';input.min='0';}else input.maxLength=500;}
        input.value=f[key]??'';inputs[key]=input;
        input.addEventListener('input',markDirty);input.addEventListener('change',markDirty);
      }
      const entry={inputs,box,remove:null};fields.push(entry);
      entry.remove=button(editor,'Eintrag entfernen',()=>{if(busy||fields.length<=1)return;fields.splice(fields.indexOf(entry),1);box.remove();markDirty();});
    }
    v.articles.forEach((a,i)=>addCard(a,v.rows[i]));
    add=button(root,'+ Fehlenden Artikel ergänzen',()=>{if(busy||fields.length>=5)return;addCard({fields:{},item_candidates:[],location_names:[]},{});markDirty();});
    for(const q of [...new Set([...v.questions,...v.warnings,...v.blockers])])node(root,'p',q);
    if(!v.can_commit)node(root,'p',v.blockers.length?'Bitte Pflichtangaben, Zuordnungen oder Mengen korrigieren.':'Buchungen sind deaktiviert.');
    if(v.new_entities){
      const label=node(root,'label','Neuanlagen ausdrücklich bestätigen ');
      check=node(label,'input');check.type='checkbox';check.style.width='auto';check.style.height='auto';
      check.addEventListener('change',()=>syncControls());
    }
    const actions=node(root,'div');actions.className='dialog-actions';
    const base=()=>({session:v.session,revision:v.revision});
    async function act(event,extra={}){
      if(busy)return;busy=true;generation++;syncControls();
      try{
        const r=await api({...base(),event,...extra});
        if(event==='revise'){render(r);status.textContent='Änderungen geprüft. Nichts gebucht.';}
        else{active=null;dirty=false;stamp='';root.replaceChildren();syncControls=()=>{};status.textContent=event==='commit'?r.speech:'Vorschau verworfen. Nichts gebucht.';if(event==='commit'&&typeof loadData==='function')await loadData();await refresh(true);}
      }catch(e){status.textContent=e.message+(event==='commit'?' Bestand prüfen, bevor du erneut buchst.':'');}
      finally{busy=false;syncControls();}
    }
    button(actions,'Abbrechen',()=>act('cancel'));
    revise=button(actions,'Änderungen prüfen',()=>act('revise',{output:{artikel:fields.map(({inputs})=>Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value.trim()===''?null:k==='menge'?Number(i.value):i.value.trim()])))}}));
    commit=button(actions,'Jetzt verbindlich buchen',()=>{if(!busy&&!dirty&&v.can_commit&&(!check||check.checked))act('commit',{confirmed:true,confirm_new:!!check?.checked});},true);
    syncControls=()=>{
      for(const b of root.querySelectorAll('button,input,select'))b.disabled=busy;
      for(const f of fields)f.remove.disabled=busy||fields.length<=1;
      add.disabled=busy||fields.length>=5;
      if(check)check.disabled=busy||dirty||!v.can_commit;
      commit.disabled=busy||dirty||!v.can_commit||!!(check&&!check.checked);
    };
    syncControls();
  }
  async function refresh(force=false){
    if((busy&&!force)||dirty)return;
    const requestId=++generation;
    try{
      const data=await api();
      if(requestId!==generation||dirty||(busy&&!force))return;
      const key=data.reviews.map(v=>v.session+v.revision).join(',');
      if(!force&&key===stamp)return;stamp=key;
      if(!data.reviews.length){root.replaceChildren();active=null;syncControls=()=>{};return;}
      panel.hidden=false;
      if(data.reviews.length===1){render(data.reviews[0]);panel.scrollIntoView({block:'start'});}
      else{root.replaceChildren();active=null;syncControls=()=>{};node(root,'h3','Offene Vorschauen');for(const v of [...data.reviews].reverse())button(root,v.articles.map(a=>a.fields.name||'?').join(', '),()=>render(v));}
    }catch(e){if(requestId===generation)status.textContent=e.message;}
  }
  document.getElementById('visual-refresh').addEventListener('click',()=>{if(!dirty&&!busy)refresh(true);else if(dirty)status.textContent='Bitte Änderungen prüfen oder abbrechen.';});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  window.addEventListener('focus',()=>refresh());
  refresh();
})();
