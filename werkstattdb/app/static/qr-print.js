/* Shared A4 label layout for single, selected and all storage locations. */
function qrPrintPages(rows, density=30) {
  const size=Number(density)===24?24:30;
  const pages=[];
  for(let i=0;i<rows.length;i+=size) pages.push(rows.slice(i,i+size));
  return pages;
}
function qrPrintEscape(value) {
  return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function qrPrintDocument(rows,density,baseURL) {
  const columns=Number(density)===24?4:5;
  const e=qrPrintEscape;
  const pages=qrPrintPages(rows,density).map(page=>'<section class="sheet">'+page.map(l=>{
    const path=l.full_path||l.name||'';
    const src=new URL('api/locations/'+encodeURIComponent(String(l.id))+'/qr.svg',baseURL).href;
    const name=l.name||path;
    const suffix=[' › ',' / '].map(separator=>separator+name).find(value=>path.endsWith(value));
    const parent=suffix?path.slice(0,-suffix.length):path===name?'':path;
    return '<article class="label"><div class="location" title="'+e(path)+'">'+ '<strong>'+e(name)+'</strong><span>'+e(parent)+'</span></div><img src="'+e(src)+'" alt="QR-Code"><div class="token">'+e(l.qr_token)+'</div></article>';
  }).join('')+'</section>').join('');
  return `<!doctype html><html lang="de"><head><meta charset="utf-8"><title>WerkstattDB – QR-Etiketten</title><style>
@page{size:A4 portrait;margin:8mm}
*{box-sizing:border-box}
body{margin:0;color:#000;background:#fff;font-family:Arial,sans-serif}
.sheet{display:grid;grid-template-columns:repeat(${columns},minmax(0,1fr));grid-auto-rows:44mm;gap:2mm;width:194mm;break-after:page;page-break-after:always;break-inside:avoid}
.sheet:last-child{break-after:auto;page-break-after:auto}
.label{border:.2mm solid #bbb;padding:1mm;display:grid;grid-template-rows:10mm 25mm 5mm;gap:.5mm;justify-items:center;align-items:center;text-align:center;min-width:0;break-inside:avoid}
.location{font-size:7.5pt;font-weight:bold;line-height:1.15;overflow-wrap:anywhere;overflow:hidden;max-height:10mm;width:100%}
.location strong{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.location span{display:block;font-weight:normal;font-size:6.5pt;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.label img{width:25mm;height:25mm;object-fit:contain;display:block}
.token{font-size:5.5pt;line-height:1.1;overflow-wrap:anywhere;width:100%;max-height:5mm;overflow:hidden}
.toolbar{padding:10px;font-size:14px}
@media screen{body{padding:8px}.sheet{margin:0 auto 12px;outline:1px solid #ddd}}
@media print{.toolbar{display:none!important}}
</style></head><body><div class="toolbar"><button id="print" disabled>Drucken</button> <span id="status">QR-Codes werden geladen …</span></div>${pages}
<script>
window.addEventListener('load',()=>{
  const button=document.getElementById('print'),status=document.getElementById('status');
  if([...document.images].some(img=>!img.complete||!img.naturalWidth)){
    status.textContent='Mindestens ein QR-Code konnte nicht geladen werden. Bitte Fenster schließen und erneut versuchen.';
    return;
  }
  button.disabled=false;button.onclick=()=>window.print();
  status.textContent='DIN A4 · Hochformat · 100 % · Kopf- und Fußzeilen ausschalten';
  window.print();
},{once:true});
</script></body></html>`;
}
function printLocationLabels(rows) {
  if(!rows.length)return toast('Keine Lagerorte zum Drucken.');
  const density=document.getElementById('qr-print-density')?.value||30;
  let w;
  try {
    w=window.open('','_blank');
    if(!w)return toast('Druckfenster blockiert. Bitte Pop-ups erlauben.');
    w.document.open();
    w.document.write(qrPrintDocument(rows,density,document.baseURI));
    w.document.close();
  } catch(error) {
    try{w?.close()}catch{}
    toast('Druckfenster konnte nicht geöffnet werden. Bitte im Browser öffnen und erneut versuchen.');
  }
}
if(typeof document!=='undefined'){
  const selectors=['qr-print-density','warehouse-qr-density'].map(id=>document.getElementById(id)).filter(Boolean);
  for(const select of selectors)select.addEventListener('change',()=>{for(const other of selectors)other.value=select.value;});
}
if(typeof module!=='undefined')module.exports={qrPrintPages,qrPrintDocument};
