'use strict';
const val=id=>$(id).value;
const num=id=>Number(val(id));
const today=()=>new Date().toLocaleDateString('sv-SE');
function addNode(root,tag,text){const n=document.createElement(tag);if(text!=null)n.textContent=text;root.append(n);return n}
function actionButton(root,label,fn){const b=addNode(root,'button',label);b.type='button';b.className='secondary-button';b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){toast(e.message)}finally{b.disabled=false}};return b}
function refreshWorkshopSelectors(){
  for(const id of ['condition-item','maintenance-item','link-item','link-related','material-item'])fillSelect(id,state.items,x=>x.name+' · #'+x.id);
  fillSelect('loan-item',state.items.filter(x=>['Werkzeug','Elektrowerkzeug','Maschine'].includes(x.item_type)),x=>x.name+' · '+qty(x.stock));
  fillSelect('loan-location',state.locations,x=>x.full_path);
}
async function runWorkshop(group,action,data,question){
  if(question&&!confirm(question))return;
  try{
    await api('api/'+group+'/'+action,{method:'POST',body:JSON.stringify({...data,confirmed:true})});
    $(group+'-status').textContent='Gespeichert.';await loadData();
    if(group==='tools')await refreshTools();else await refreshProjects();
  }catch(e){$(group+'-status').textContent=e.message;toast(e.message)}
}
$('tools-refresh').onclick=refreshTools;
$('loan-form').onsubmit=e=>{e.preventDefault();runWorkshop('tools','lend',{item_id:num('loan-item'),location_id:num('loan-location'),quantity:num('loan-qty'),borrower:val('loan-person'),due_date:val('loan-due')},'Werkzeug ausleihen und Lagerbestand entsprechend reduzieren?')};
$('condition-form').onsubmit=e=>{e.preventDefault();runWorkshop('tools','condition',{item_id:num('condition-item'),condition:val('condition-value')},'Artikelzustand ändern?')};
$('maintenance-form').onsubmit=e=>{e.preventDefault();runWorkshop('tools','maintenance',{item_id:num('maintenance-item'),task:val('maintenance-task'),interval_days:num('maintenance-days'),next_date:val('maintenance-date')},'Wartungsplan speichern?')};
$('link-form').onsubmit=e=>{e.preventDefault();runWorkshop('tools','link',{item_id:num('link-item'),related_id:num('link-related'),kind:val('link-kind')},'Artikel zuordnen?')};
async function refreshTools(){
  try{
    const d=await api('api/tools');refreshWorkshopSelectors();
    for(const id of ['loan-list','maintenance-list','maintenance-log','link-list','condition-list'])$(id).replaceChildren();
    addNode($('loan-list'),'h3','Ausleihen und Rückgaben');if(!d.loans.length)addNode($('loan-list'),'p','Noch keine Ausleihen.');
    for(const l of d.loans){
      const row=addNode($('loan-list'),'div');row.className='movement-row';
      addNode(row,'span',l.name+' · '+qty(l.quantity)+' '+l.unit+' · '+l.borrower+(l.returned_at?' · zurückgegeben '+l.returned_at:l.due_date?' · fällig '+l.due_date:'')+(!l.returned_at&&l.due_date&&l.due_date<today()?' · ÜBERFÄLLIG':''));
      if(!l.returned_at)actionButton(row,'Zurückgeben',()=>runWorkshop('tools','return',{id:l.id},'Rückgabe an ursprünglichen Lagerort bestätigen?'));
    }
    addNode($('maintenance-list'),'h3','Wartungstermine');
    for(const m of d.maintenance){
      const row=addNode($('maintenance-list'),'div');row.className='movement-row';
      addNode(row,'span',m.name+' · '+m.task+' · '+m.next_date+(m.next_date<=today()?' · FÄLLIG':''));
      actionButton(row,'Erledigt',()=>{const notes=prompt('Wartungsnotiz (optional):','');if(notes===null)return;return runWorkshop('tools','complete',{id:m.id,date:today(),notes},'Wartung heute als erledigt speichern und nächsten Termin berechnen?')});
    }
    if(!d.maintenance.length)addNode($('maintenance-list'),'p','Keine Wartungspläne.');
    for(const m of d.maintenance_log)addNode($('maintenance-log'),'p',m.completed_date+' · '+m.name+' · '+m.task+' · '+m.notes);
    for(const l of d.links){
      const row=addNode($('link-list'),'div');row.className='movement-row';
      addNode(row,'span',l.name+' → '+l.kind+': '+l.related_name);
      actionButton(row,'Öffnen',()=>showItem(l.related_id));actionButton(row,'Entfernen',()=>runWorkshop('tools','unlink',l,'Zuordnung entfernen?'));
    }
    if(!d.links.length)addNode($('link-list'),'p','Keine Artikelzuordnungen.');
    for(const i of d.conditions){const row=addNode($('condition-list'),'div');row.className='movement-row';addNode(row,'span',i.name+' · '+i.condition);actionButton(row,'Öffnen',()=>showItem(i.id))}
    if(!d.conditions.length)addNode($('condition-list'),'p','Keine als fehlend oder defekt markierten Artikel.');
  }catch(e){$('tools-status').textContent=e.message}
}
$('projects-refresh').onclick=refreshProjects;
$('project-form').onsubmit=e=>{e.preventDefault();runWorkshop('projects','create',{name:val('project-name'),description:val('project-description')},'Projekt anlegen?')};
$('material-form').onsubmit=e=>{e.preventDefault();runWorkshop('projects','material',{project_id:num('material-project'),item_id:num('material-item')||null,name:val('material-name'),unit:val('material-unit'),required:num('material-qty'),unit_cost:num('material-cost')},'Materialposition anlegen?')};
const eur=n=>new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR'}).format(n);
function downloadProject(p){
  const text=[p.name,...p.materials.filter(m=>m.missing>0).map(m=>qty(m.missing)+' '+m.unit+' · '+m.name),'Geschätzte Gesamtkosten: '+eur(p.estimate),'Erfasste Istkosten: '+eur(p.actual)].join('\n');
  const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='WerkstattDB-Projekt-Einkaufsliste.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
async function refreshProjects(){
  try{
    const ps=await api('api/projects');fillSelect('material-project',ps.filter(p=>p.status==='offen'),p=>p.name);
    const root=$('projects-list');root.replaceChildren();
    for(const p of ps){
      const box=addNode(root,'article');box.className='panel';addNode(box,'h3',p.name+' · '+p.status);if(p.description)addNode(box,'p',p.description);
      addNode(box,'p','Plan: '+eur(p.estimate)+' · Ist: '+eur(p.actual));
      actionButton(box,'Einkaufsliste',()=>downloadProject(p));
      actionButton(box,p.status==='offen'?'Abschließen':'Wieder öffnen',()=>runWorkshop('projects','status',{project_id:p.id,status:p.status==='offen'?'abgeschlossen':'offen'},'Projektstatus ändern?'));
      for(const m of p.materials){
        const card=addNode(box,'div');card.className='panel';addNode(card,'strong',m.current_name||m.name);
        addNode(card,'p',qty(m.required)+' '+m.unit+' benötigt · '+qty(m.reserved)+' reserviert · '+qty(m.used)+' verbraucht · '+qty(m.available)+' frei · '+qty(m.missing)+' fehlt');
        addNode(card,'p','Plan '+eur(m.required*m.unit_cost)+' · Ist '+eur(m.actual_cost));
        if(p.status!=='offen')continue;
        actionButton(card,'Bedarf ändern',()=>{const q=prompt('Benötigte Gesamtmenge:',m.required);if(q===null)return;return runWorkshop('projects','edit',{material_id:m.id,required:Number(q)},'Menge ändern?')});
        actionButton(card,'Kosten bearbeiten',()=>{const u=prompt('Geplanter Stückpreis (€):',m.unit_cost);if(u===null)return;const a=prompt('Tatsächliche Gesamtkosten dieser Position (€):',m.actual_cost);if(a===null)return;return runWorkshop('projects','cost',{material_id:m.id,unit_cost:Number(u),actual_cost:Number(a)},'Kosten speichern?')});
        if(m.item_id){
          const select=addNode(card,'select');select.setAttribute('aria-label','Lagerort für Reservierung');
          for(const l of state.locations){const o=addNode(select,'option',l.full_path);o.value=l.id}
          const amount=addNode(card,'input');amount.type='number';amount.min='0.000001';amount.step='any';amount.value='1';amount.setAttribute('aria-label','Reservierungsmenge');
          actionButton(card,'Reservieren',()=>runWorkshop('projects','reserve',{material_id:m.id,location_id:Number(select.value),quantity:Number(amount.value)},'Bestand für Projekt verbindlich reservieren?'));
          for(const r of m.reservations){
            const row=addNode(card,'div');row.className='movement-row';addNode(row,'span',(state.locations.find(l=>l.id===r.location_id)?.full_path||r.location_id)+' · '+qty(r.quantity)+' '+m.unit);
            for(const [label,action] of [['Freigeben','release'],['Verbrauchen','consume']])actionButton(row,label,()=>{const q=prompt(label+' – Menge:',r.quantity);if(q===null)return;return runWorkshop('projects',action,{material_id:m.id,location_id:r.location_id,quantity:Number(q)},label+' bestätigen?')});
          }
        }else{
          const select=addNode(card,'select');select.setAttribute('aria-label','Artikel zuordnen');for(const i of state.items.filter(i=>i.unit===m.unit)){const o=addNode(select,'option',i.name);o.value=i.id}
          if(select.options.length)actionButton(card,'Artikel zuordnen',()=>runWorkshop('projects','assign',{material_id:m.id,item_id:Number(select.value)},'Vorhandenen Artikel zuordnen?'));
        }
        if(!m.used&&!m.reserved)actionButton(card,'Entfernen',()=>runWorkshop('projects','remove',{material_id:m.id},'Materialposition entfernen?'));
      }
    }
    if(!ps.length)addNode(root,'p','Noch keine Projekte.');
  }catch(e){$('projects-status').textContent=e.message}
}
async function photoReview(image,visual=false,local=false){
  $('photo-status').textContent='Wird analysiert …';$('photo-ocr').disabled=true;$('photo-match').disabled=true;$('photo-local-vision').disabled=true;
  try{
    const d=await api(local?'api/photo/local-vision':visual?'api/photo/visual':'api/photo/review',{method:'POST',body:JSON.stringify(visual?{output:val('photo-json')}:image?{image}:{text:val('photo-text')})});
    const fields={...d.fields,...d.visual_fields};
    $('photo-text').value=d.text;const root=$('photo-result');root.replaceChildren();
    if(Object.keys(fields).length){
      addNode(root,'h3','Erkannte Typenschildfelder');for(const [k,v] of Object.entries(fields))addNode(root,'p',k+': '+v);
    }
    addNode(root,'h3','Kandidaten aus dem Inventar');
    for(const i of d.matches){const row=addNode(root,'div');row.className='panel';addNode(row,'strong',i.name+' · '+(i.manufacturer||'')+' '+(i.model||''));addNode(row,'p','Übereinstimmung: '+i.evidence.join(', '));actionButton(row,'Artikel öffnen',()=>showItem(i.id));for(const l of i.locations)addNode(row,'p',l.full_path+' · '+qty(l.quantity)+' '+i.unit)}
    if(!d.matches.length)addNode(root,'p','Kein sicherer Katalogtreffer. Artikel nicht automatisch neu anlegen.');
    actionButton(root,'Neuen Artikel prüfen',()=>{openItemForm();$('item-name').value=fields.name||'';$('item-aliases').value=fields.aliases||'';$('item-properties').value=propertyText(fields.properties||{});$('item-model').value=fields.model||'';$('item-part').value=fields.part_number||'';$('item-serial').value=fields.serial_number||'';$('item-description').value=(fields.description||d.text).slice(0,1000);const maker=state.manufacturers.find(x=>x.name.toLowerCase()===String(fields.manufacturer||'').toLowerCase());if(maker)$('item-maker').value=maker.id;});
    $('photo-status').textContent='Vorschläge bereit. Nichts gespeichert.';
  }catch(e){$('photo-status').textContent=e.message}
  finally{$('photo-ocr').disabled=false;$('photo-match').disabled=false;$('photo-local-vision').disabled=false}
}
$('photo-ocr').onclick=async()=>{const f=$('photo-input').files[0];if(!f||f.size>8000000){$('photo-status').textContent='JPEG/PNG/WebP bis 8 MB wählen.';return}await photoReview(await fileData(f))};
$('photo-match').onclick=()=>photoReview(null);

$('photo-visual').onclick=()=>photoReview(null,true);
$('photo-prompt').onclick=async()=>{
  const text='Analysiere ausschließlich mein Foto. Erkenne Artikel, Typenschild und Verpackung. Gib ein einzelnes gültiges JSON-Objekt mit den optionalen Feldern name, manufacturer, model, part_number, serial_number, description, aliases (Semikolon-getrennt), properties (Objekt mit Textwerten) und location_hint zurück. Unklare Informationen als Vermutung in description markieren. Keine erfundenen Nummern, Mengen oder Lagerorte. Kein Markdown.';
  try{await navigator.clipboard.writeText(text);$('photo-status').textContent='Analyseanweisung kopiert.'}catch(e){prompt('Analyseanweisung kopieren:',text)}
};

$('photo-local-vision').onclick=async()=>{const f=$('photo-input').files[0];if(!f||f.size>8000000){$('photo-status').textContent='JPEG/PNG/WebP bis 8 MB wählen.';return}if(!confirm('Foto an den in den Add-on-Optionen eingestellten lokalen Vision-Server senden?'))return;await photoReview(await fileData(f),false,true)};
