const test=require('node:test');
const assert=require('node:assert/strict');
const {qrPrintPages,qrPrintDocument}=require('../werkstattdb/app/static/qr-print');
const rows=Array.from({length:61},(_,i)=>({id:i+1,name:'Kiste '+i,full_path:'Werkstatt › Schrank 5 › Kiste '+i,qr_token:'WDB-LOC-'+String(i).padStart(32,'0')}));
const base='https://ha.example/ingress/token/';
test('30 labels per page by default',()=>{
  assert.deepEqual(qrPrintPages(rows).map(p=>p.length),[30,30,1]);
  assert.deepEqual(qrPrintPages(rows.slice(0,30)).map(p=>p.length),[30]);
  assert.deepEqual(qrPrintPages([]),[]);
});
test('24 labels per page and consistent order',()=>{
  const pages=qrPrintPages(rows,'24');
  assert.deepEqual(pages.map(p=>p.length),[24,24,13]);
  assert.deepEqual(pages.flat(),rows);
  assert.deepEqual(qrPrintPages(rows.slice(0,25),24).map(p=>p.length),[24,1]);
});
test('A4 physical dimensions, page breaks and all stable identifiers',()=>{
  for(const density of [24,30]){
    const html=qrPrintDocument(rows,density,base);
    assert.match(html,/@page\{size:A4 portrait;margin:8mm\}/);
    assert.match(html,new RegExp('repeat\\('+ (density===24?4:5)+',minmax'));
    assert.match(html,/grid-auto-rows:44mm/);
    assert.match(html,/\.sheet:last-child\{break-after:auto/);
    assert.match(html,/width:25mm;height:25mm/);
    assert.ok(html.includes('<strong>Kiste 0</strong><span>Werkstatt › Schrank 5</span>'));
    assert.equal((html.match(/<article class="label">/g)||[]).length,rows.length);
    assert.equal((html.match(/<section class="sheet">/g)||[]).length,3);
    for(const row of rows){
      assert.ok(html.includes('src="'+base+'api/locations/'+row.id+'/qr.svg"'));
      assert.ok(html.includes(row.qr_token));
    }
  }
});
test('escapes label content and blocks automatic printing on image failure',()=>{
  const html=qrPrintDocument([{id:1,full_path:'<script> & "Kiste"',qr_token:'token<&'}],30,base);
  assert.ok(html.includes('&lt;script&gt; &amp; &quot;Kiste&quot;'));
  assert.ok(html.includes('token&lt;&amp;'));
  assert.match(html,/!img.complete\|\|!img.naturalWidth/);
});

test('print invocation opens the selected labels and reports a blocked window',()=>{
  const vm=require('node:vm');
  const source=require('node:fs').readFileSync(require.resolve('../werkstattdb/app/static/qr-print'),'utf8');
  let opened=0,printed='',closed=0,error='';
  const context={URL,document:{baseURI:base,getElementById:()=>({value:'24',addEventListener(){}})},
    window:{open(){opened++;return {document:{open(){},write(html){printed=html},close(){closed++}}}}},
    toast(message){error=message}};
  vm.createContext(context);
  vm.runInContext(source,context);
  context.printLocationLabels(rows.slice(0,25));
  assert.equal(opened,1);
  assert.equal(closed,1);
  assert.equal((printed.match(/<section class="sheet">/g)||[]).length,2);
  assert.equal((printed.match(/<article class="label">/g)||[]).length,25);
  assert.equal(error,'');
  context.window.open=()=>null;
  context.printLocationLabels(rows);
  assert.match(error,/Druckfenster blockiert/);
  context.window.open=()=>{throw new Error('Sandbox')};
  context.printLocationLabels(rows);
  assert.match(error,/Druckfenster konnte nicht geöffnet werden/);
});
