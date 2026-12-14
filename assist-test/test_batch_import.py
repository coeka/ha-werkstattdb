import copy
import sqlite3
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
import batch_import as batch

class BatchTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"inventory.db"
        self.db=self.connect()
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE manufacturers(id INTEGER PRIMARY KEY,name TEXT UNIQUE);
        CREATE TABLE items(id INTEGER PRIMARY KEY,name TEXT,manufacturer_id INTEGER REFERENCES manufacturers(id),model TEXT DEFAULT '',part_number TEXT DEFAULT '',serial_number TEXT DEFAULT '',unit TEXT,item_type TEXT DEFAULT 'Werkzeug',description TEXT DEFAULT '');
        CREATE TABLE locations(id INTEGER PRIMARY KEY,name TEXT,parent_id INTEGER REFERENCES locations(id),qr_token TEXT UNIQUE,nfc_uid TEXT DEFAULT '');
        CREATE TABLE item_locations(item_id INTEGER REFERENCES items(id),location_id INTEGER REFERENCES locations(id),quantity REAL,PRIMARY KEY(item_id,location_id));
        CREATE TABLE stock_movements(id INTEGER PRIMARY KEY,item_id INTEGER,location_id INTEGER,delta REAL,reason TEXT);
        INSERT INTO locations VALUES(1,'Garage',NULL,'garage','tag-g'),(2,'Schrank 5',1,'schrank','tag-s'),(3,'Kiste 3',2,'kiste','tag-k');
        INSERT INTO items(id,name,unit) VALUES(1,'Hammer','Stück');
        INSERT INTO item_locations VALUES(1,3,7),(1,2,2);
        """)
        batch.init(self.db)
        self.db.commit()
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.execute("PRAGMA foreign_keys=ON")
        return db
    def article(self,**kw):
        return dict(name="Hammer",einheit="Stück",menge=5,lagerort=["Garage","Schrank 5","Kiste 3"])|kw
    def doc(self,*articles,locations=None):
        return {"format":"werkstattdb-inventur-v1","import_id":str(uuid.uuid4()),"lagerorte":locations or [],"artikel":list(articles)}
    def commit(self,d,p,**kw):
        return batch.commit(self.db,d,p["approval"],**(dict(confirmed=True,confirm_new=True,confirm_existing=True)|kw))
    def count(self,table):
        return self.db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
    def test_snapshot_and_new_entities(self):
        d=self.doc(self.article(),self.article(name="Akkuschrauber",hersteller="Bosch",modell="GSR 18V",artikelnummer="ABC",seriennummer="123",beschreibung="Mit Koffer",typ="Elektrowerkzeug",menge=1,lagerort=["Garage","Schrank 5","Fach 2","Kiste 1"]),locations=[["Garage","Schrank 5","Fach 3"]])
        before=self.path.read_bytes()
        p=batch.preview(self.db,d)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual((p["rows"][0]["before"],p["rows"][0]["after"],p["rows"][0]["delta"]),(7,5,-2))
        self.assertEqual(len(p["new_locations"]),3)
        for option in ("confirmed","confirm_new","confirm_existing"):
            with self.assertRaises(ValueError): self.commit(d,p,**{option:False})
        self.assertEqual(before,self.path.read_bytes())
        result=self.commit(d,p)
        self.assertEqual(result["movements"],2)
        self.assertEqual(self.db.execute("SELECT quantity FROM item_locations WHERE item_id=1 AND location_id=3").fetchone()[0],5)
        self.assertEqual(self.db.execute("SELECT quantity FROM item_locations WHERE item_id=1 AND location_id=2").fetchone()[0],2)
        self.assertEqual(tuple(self.db.execute("SELECT qr_token,nfc_uid FROM locations WHERE id=3").fetchone()),("kiste","tag-k"))
        self.assertEqual(tuple(self.db.execute("SELECT part_number,serial_number,description FROM items WHERE id=2").fetchone()),("ABC","123","Mit Koffer"))
        self.assertEqual(self.count("inventory_imports"),1)
        self.assertEqual(self.count("stock_movements"),2)
        self.db.execute("UPDATE item_locations SET quantity=99 WHERE item_id=1 AND location_id=3")
        self.db.commit()
        with self.assertRaises(ValueError): self.commit(d,p)
        other=copy.deepcopy(d);other["import_id"]=str(uuid.uuid4());other["artikel"].reverse()
        with self.assertRaises(ValueError): batch.preview(self.db,other)
        self.assertEqual(self.db.execute("SELECT quantity FROM item_locations WHERE item_id=1 AND location_id=3").fetchone()[0],99)
    def test_stale_preview_and_modified_file(self):
        d=self.doc(self.article())
        p=batch.preview(self.db,d)
        modified=copy.deepcopy(d);modified["artikel"][0]["menge"]=6
        with self.assertRaises(ValueError): self.commit(modified,p)
        self.db.execute("UPDATE item_locations SET quantity=3 WHERE item_id=1 AND location_id=3")
        self.db.commit()
        with self.assertRaises(ValueError): self.commit(d,p)
        self.assertEqual(self.count("inventory_imports"),0)
        self.assertEqual(self.count("stock_movements"),0)
    def test_rollback(self):
        d=self.doc(self.article(name="Neu",hersteller="Neuhersteller",lagerort=["Garage","Neuort"]))
        p=batch.preview(self.db,d)
        self.db.execute("CREATE TRIGGER reject_move BEFORE INSERT ON stock_movements BEGIN SELECT RAISE(ABORT,'test'); END;")
        self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError): self.commit(d,p)
        for table,count in (("items",1),("locations",3),("manufacturers",0),("stock_movements",0),("inventory_imports",0)):
            self.assertEqual(self.count(table),count)
    def test_empty_locations_and_zero(self):
        d=self.doc(self.article(menge=0),locations=[["Garage","Regal 2","Fach 1"]])
        p=batch.preview(self.db,d)
        self.commit(d,p)
        self.assertEqual(self.db.execute("SELECT quantity FROM item_locations WHERE item_id=1 AND location_id=3").fetchone()[0],0)
        empty=self.doc(locations=[["Garage","Regal 3"]])
        self.assertEqual(self.commit(empty,batch.preview(self.db,empty))["articles"],0)
    def test_invalid_and_duplicate(self):
        for bad in (None,True,-1,"5",float("nan")):
            with self.assertRaises(ValueError): batch.preview(self.db,self.doc(self.article(menge=bad)))
        with self.assertRaises(ValueError): batch.preview(self.db,self.doc(self.article(),self.article()))
        with self.assertRaises(ValueError): batch.preview(self.db,self.doc(self.article(lagerort="Garage")))
        with self.assertRaises(ValueError): batch.preview(self.db,self.doc(*[self.article(name=str(i)) for i in range(251)]))
        self.db.execute("INSERT INTO items(name,unit) VALUES('Hammer','Stück')")
        self.db.commit()
        with self.assertRaises(ValueError): batch.preview(self.db,self.doc(self.article()))
    def test_concurrent_replay(self):
        d=self.doc(self.article())
        p=batch.preview(self.db,d)
        def run(_):
            db=self.connect()
            try:
                batch.commit(db,d,p["approval"],True,True,True)
                return True
            except ValueError: return False
            finally: db.close()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(run,range(2))),[False,True])
        self.assertEqual(self.count("inventory_imports"),1)
    def test_250_positions(self):
        d=self.doc(*[self.article(name="Artikel "+str(i),menge=i) for i in range(250)])
        p=batch.preview(self.db,d)
        self.assertEqual(len(p["new_items"]),250)
        self.assertEqual(self.commit(d,p)["articles"],250)
        self.assertEqual(self.count("items"),251)

if __name__=="__main__":
    unittest.main()
