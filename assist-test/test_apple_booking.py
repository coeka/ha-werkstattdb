import sys
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
from apple_preview import FIELDS
import stock_ops
from assist_readonly import start_assist

class BookingTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"test.db"
        with sqlite3.connect(self.path) as db:
            db.executescript("""
            CREATE TABLE manufacturers(id INTEGER PRIMARY KEY,name TEXT UNIQUE);
            CREATE TABLE items(id INTEGER PRIMARY KEY,name TEXT,model TEXT DEFAULT '',unit TEXT,manufacturer_id INTEGER REFERENCES manufacturers(id),description TEXT DEFAULT '');
            CREATE TABLE locations(id INTEGER PRIMARY KEY,name TEXT,parent_id INTEGER REFERENCES locations(id),qr_token TEXT UNIQUE);
            CREATE TABLE item_locations(item_id INTEGER REFERENCES items(id),location_id INTEGER REFERENCES locations(id),quantity REAL,PRIMARY KEY(item_id,location_id));
            CREATE TABLE stock_movements(id INTEGER PRIMARY KEY,item_id INTEGER,location_id INTEGER,delta REAL,reason TEXT);
            INSERT INTO items VALUES(1,'Hammer','','Stück',NULL,'');
            INSERT INTO locations VALUES(1,'Garage',NULL,'g');
            INSERT INTO item_locations VALUES(1,1,3);
            """)
            stock_ops.init(db)
        self.token="x"*40
        self.server=start_assist(self.path,{"assist_enabled":True,"assist_token":self.token,"apple_preview_enabled":True,"apple_booking_enabled":True},("127.0.0.1",0))
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url="http://127.0.0.1:"+str(self.server.server_port)
    def call(self,path,data,auth=True):
        headers={"Content-Type":"application/json"}
        if auth: headers["Authorization"]="Bearer "+self.token
        req=Request(self.url+"/apple/"+path,json.dumps(data).encode(),headers)
        try:
            with urlopen(req,timeout=5) as r: return r.status,json.load(r)
        except HTTPError as e:
            return e.code,json.load(e) if e.headers.get_content_type()=="application/json" else {}
    def entry(self,**kw):
        return dict(dict.fromkeys(FIELDS),name="Hammer",menge=1,einheit="Stück",lagerort="Garage",richtung="in",**{}) | kw
    def preview(self,*entries):
        status,v=self.call("preview",{"original":"Test","output":{"artikel":list(entries)}})
        self.assertEqual(status,200)
        return v["session"]
    def prepare(self,key):
        status,v=self.call("prepare",{"session":key})
        self.assertEqual(status,200)
        self.assertEqual(v["status"],"awaiting_confirmation")
        return {"session":key,"approval":v["approval"],"confirmation":"Ja, buchen."}
    def count(self):
        with sqlite3.connect(self.path) as db:
            return db.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0]
    def test_confirm_replay_and_auth(self):
        before=self.path.read_bytes()
        k=self.preview(self.entry())
        p=self.prepare(k)
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(self.call("commit",p,False)[0],401)
        self.assertEqual(self.call("commit",dict(p,confirmation="Nein"))[0],400)
        self.assertEqual(self.call("commit",dict(p,approval="wrong"))[0],400)
        self.assertEqual(self.count(),0)
        with ThreadPoolExecutor(2) as pool:
            codes=list(pool.map(lambda _:self.call("commit",p)[0],range(2)))
        self.assertEqual(sorted(codes),[200,400])
        self.assertEqual(self.count(),1)
    def test_revision_invalidates_approval(self):
        k=self.preview(self.entry())
        p=self.prepare(k)
        status,v=self.call("revise",{"session":k,"original":"Korrektur","output":{"artikel":[self.entry(menge=2)]}})
        self.assertEqual(status,200)
        self.assertEqual(v["correction_context"]["artikel"][0]["menge"],2)
        self.assertEqual(self.call("commit",p)[0],400)
        self.assertEqual(self.call("commit",self.prepare(k))[0],200)
    def test_atomic_rollback_and_new_entities(self):
        new=self.entry(name="Säge",hersteller="Bosch",modell="X",lagerort="Garage, Schrank 2")
        k=self.preview(new,self.entry(menge=99,richtung="out"))
        self.assertEqual(self.call("commit",self.prepare(k))[0],400)
        self.assertEqual(self.count(),0)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM manufacturers").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM locations").fetchone()[0],1)
        k=self.preview(new)
        self.assertEqual(self.call("commit",self.prepare(k))[0],200)
        self.assertEqual(self.count(),1)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT model FROM items WHERE name='Säge'").fetchone()[0],"X")
            self.assertEqual(db.execute("SELECT reason FROM stock_movements").fetchone()[0],"Siri – ausdrücklich bestätigt")
    def test_missing_and_cancel(self):
        k=self.preview(self.entry(menge=None))
        self.assertEqual(self.call("prepare",{"session":k})[1]["status"],"needs_correction")
        self.assertEqual(self.call("cancel",{"session":k})[0],200)
        self.assertEqual(self.call("prepare",{"session":k})[0],400)
        self.assertEqual(self.count(),0)

if __name__=="__main__":
    unittest.main()
