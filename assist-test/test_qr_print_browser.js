// Exercise actual Chromium pagination, with a QR image at the same physical size.
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {qrPrintDocument}=require('../werkstattdb/app/static/qr-print');
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'wdb-qr-print-'));
try{
  const svg=execFileSync('python',['-c','import qrcode; from qrcode.image.svg import SvgPathImage; import sys; qrcode.make("WDB-LOC-"+ "0"*32,image_factory=SvgPathImage,border=4).save(sys.stdout.buffer)']);
  const src='data:image/svg+xml;base64,'+svg.toString('base64');
  const chrome=process.env.CHROME_BIN||'google-chrome';
  for(const density of [24,30]){
    for(const count of [density,density+1]){
      const rows=Array.from({length:count},(_,i)=>({id:i+1,name:'Kiste '+i,full_path:'Werkstatt › Schrank 5 › Kiste '+i,qr_token:'WDB-'+String(i).padStart(3,'0')}));
      const html=qrPrintDocument(rows,density,'https://ha.example/').replace(/src="https:\/\/ha\.example\/api\/locations\/\d+\/qr\.svg"/g,'src="'+src+'"').replaceAll('window.print();','');
      const file=path.join(dir,'print.html'), pdf=path.join(dir,'print.pdf');
      fs.writeFileSync(file,html);
      execFileSync(chrome,['--headless','--no-sandbox','--disable-gpu','--no-pdf-header-footer','--user-data-dir='+path.join(dir,'profile'),'--print-to-pdf='+pdf,pathToFileURL(file).href],{timeout:60000,stdio:'ignore'});
      const info=execFileSync('pdfinfo',[pdf],{encoding:'utf8'});
      assert.equal(Number(info.match(/^Pages:\s+(\d+)/m)?.[1]),Math.ceil(count/density));
      assert.match(info,/Page size:\s+59[45](?:\.\d+)? x 84[012](?:\.\d+)? pts/);
      const pages=execFileSync('pdftotext',['-layout',pdf,'-'],{encoding:'utf8'}).split('\f').filter(p=>p.trim());
      assert.deepEqual(pages.map(p=>(p.match(/WDB-\d{3}/g)||[]).length),count===density?[density]:[density,1]);
      console.log(density+' per A4, '+count+' labels: correct page count and placement');
    }
  }
}finally{fs.rmSync(dir,{recursive:true,force:true});}
