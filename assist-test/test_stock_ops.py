import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
import stock_ops, catalog_search, batch_import

class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"db.sqlite"
        self.db=sqlite3.connect(self.path);self.addCleanup(self.db.close);self.db.execute("PRAGMA foreign_keys=ON")
        source=(Path(__file__).resolve().parents[1]/"werkstattdb/app/server.py").read_text()
        self.db.executescript(source.split('db.executescript("""',1)[1].split('"""',1)[0])
        self.db.executescript("""
        INSERT INTO items(id,name,item_type,min_stock,description) VALUES(1,'Schrauben M8','Verbrauchsmaterial',20,'verzinkt'),(2,'Schrauben M8','Verbrauchsmaterial',5,'Packung');
        INSERT INTO locations(id,name,parent_id,qr_token,nfc_uid) VALUES(1,'Schrank 1',NULL,'q1','tag1'),(2,'Kiste 3',1,'q2','tag2');
        INSERT INTO item_locations VALUES(1,1,7),(1,2,2),(2,2,3);
        INSERT INTO item_documents(item_id,name,webdav_path) VALUES(2,'Datenblatt','source/file');
        INSERT INTO stock_movements(item_id,location_id,delta,reason) VALUES(1,1,7,'Alt');
        """)
        batch_import.init(self.db);self.db.commit()

    def move(self,iid,lid,after,oid=None):
        oid=oid or stock_ops.operation(self.db,"Buchung")
        before=stock_ops.quantity(self.db,iid,lid)
        stock_ops.set_stock(self.db,iid,lid,after);stock_ops.record(self.db,oid,iid,lid,before,after,"Test");return oid

    def test_correct_stale_and_undo(self):
        with self.db:
            r=stock_ops.correction(self.db,{"item_id":1,"location_id":1,"quantity":4,"expected":7,"confirmed":True})
        self.assertEqual(stock_ops.quantity(self.db,1,1),4)
        with self.assertRaises(ValueError),self.db: stock_ops.correction(self.db,{"item_id":1,"location_id":1,"quantity":2,"expected":7,"confirmed":True})
        with self.db: stock_ops.undo(self.db,r["operation_id"],True)
        self.assertEqual(stock_ops.quantity(self.db,1,1),7)
        with self.assertRaises(ValueError),self.db: stock_ops.undo(self.db,r["operation_id"],True)
        self.assertEqual(len(stock_ops.history(self.db)),3)
        self.assertEqual(stock_ops.history(self.db)[0]["kind"],"Storno")

    def test_transfer_atomic_and_stale(self):
        with self.db:
            oid=stock_ops.operation(self.db,"Umbuchung")
            self.move(1,1,4,oid);self.move(1,2,5,oid)
        self.assertEqual(len(stock_ops.undo_plan(self.db,oid)),2)
        with self.db: stock_ops.undo(self.db,oid,True)
        self.assertEqual([stock_ops.quantity(self.db,1,l) for l in (1,2)],[7,2])
        with self.db:
            oid=self.move(1,1,5);self.move(1,1,6)
        with self.assertRaises(ValueError),self.db: stock_ops.undo(self.db,oid,True)
        self.assertEqual(stock_ops.quantity(self.db,1,1),6)

    def test_merge_and_history(self):
        with self.db: oid=self.move(2,2,4)
        p=stock_ops.merge_preview(self.db,2,1)
        self.assertTrue(stock_ops.duplicates(self.db))
        with self.assertRaises(ValueError),self.db: stock_ops.merge(self.db,2,1,p["approval"],False)
        with self.db: result=stock_ops.merge(self.db,2,1,p["approval"],True)
        self.assertEqual(result["stock"],13)
        self.assertEqual(stock_ops.quantity(self.db,1,2),6)
        self.assertEqual(self.db.execute("SELECT item_id FROM item_documents").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0],2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM item_merges").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT qr_token,nfc_uid FROM locations WHERE id=2").fetchone(),("q2","tag2"))
        self.assertEqual(stock_ops.shopping(self.db)[0]["reorder"],7)
        with self.assertRaises(ValueError): stock_ops.undo_plan(self.db,oid)

    def test_merge_conflicting_properties_and_stale(self):
        p=stock_ops.merge_preview(self.db,2,1)
        with self.db: self.move(1,1,8)
        with self.assertRaises(ValueError),self.db: stock_ops.merge(self.db,2,1,p["approval"],True)
        with self.db:
            self.db.execute("UPDATE items SET serial_number='A' WHERE id=1")
            self.db.execute("UPDATE items SET serial_number='B' WHERE id=2")
        with self.assertRaises(ValueError): stock_ops.merge_preview(self.db,2,1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM items").fetchone()[0],2)

    def test_batch_props_and_undo(self):
        import uuid
        d={"format":"werkstattdb-inventur-v1","import_id":str(uuid.uuid4()),"lagerorte":[],"artikel":[{"name":"Bolzen","menge":7,"einheit":"Stück","lagerort":["Schrank 1","Kiste 3"],"synonyme":"Stift","eigenschaften":{"Länge":"30 mm"}}]}
        p=batch_import.preview(self.db,d);batch_import.commit(self.db,d,p["approval"],True,True,True)
        found=catalog_search.search(self.db,"Stift mindestens 30 mm")[0]
        self.assertEqual(found["properties"],{"Länge":"30 mm"})
        op=stock_ops.history(self.db)[0]["operation_id"]
        with self.db: stock_ops.undo(self.db,op,True)
        self.assertEqual(stock_ops.quantity(self.db,found["id"],2),0)
        with self.assertRaises(ValueError): batch_import.preview(self.db,d)

if __name__=="__main__":unittest.main()
