import sqlite3
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
from location_tree import move_location, validate_parent, parent_id

class LocationTreeTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE locations(id INTEGER PRIMARY KEY,name TEXT,parent_id INTEGER REFERENCES locations(id),qr_token TEXT UNIQUE,nfc_uid TEXT,description TEXT,notes TEXT,photo TEXT);
        CREATE TABLE item_locations(item_id INTEGER,location_id INTEGER REFERENCES locations(id),quantity REAL);
        CREATE TABLE stock_movements(id INTEGER PRIMARY KEY,location_id INTEGER REFERENCES locations(id),delta REAL);
        INSERT INTO locations VALUES(1,'Werkstatt',NULL,'root','','','',''),(2,'Schrank 5',1,'s5','','','',''),(3,'Schrank 1',1,'s1','','','',''),(4,'Kiste 3',2,'qr-box','rfid-box','Beschreibung','Notiz','Foto'),(5,'Fach 2',4,'qr-child','rfid-child','','','');
        INSERT INTO item_locations VALUES(11,4,50),(12,5,12);
        INSERT INTO stock_movements VALUES(1,4,50),(2,5,12);
        """)
    def move(self,lid,parent,old):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            return move_location(self.db,lid,parent,old)
    def test_move_preserves_everything_but_parent(self):
        before=self.db.execute("SELECT * FROM locations WHERE id=4").fetchone()
        stock=self.db.execute("SELECT * FROM item_locations").fetchall()
        moves=self.db.execute("SELECT * FROM stock_movements").fetchall()
        self.assertEqual(self.move(4,"3","2")["parent_id"],3)
        after=self.db.execute("SELECT * FROM locations WHERE id=4").fetchone()
        self.assertEqual(after,before[:2]+(3,)+before[3:])
        self.assertEqual(self.db.execute("SELECT parent_id FROM locations WHERE id=5").fetchone()[0],4)
        self.assertEqual(self.db.execute("SELECT id FROM locations WHERE qr_token=? OR nfc_uid=?",("qr-box","qr-box")).fetchone()[0],4)
        self.assertEqual(self.db.execute("SELECT id FROM locations WHERE qr_token=? OR nfc_uid=?",("rfid-box","rfid-box")).fetchone()[0],4)
        self.assertEqual(self.db.execute("SELECT * FROM item_locations").fetchall(),stock)
        self.assertEqual(self.db.execute("SELECT * FROM stock_movements").fetchall(),moves)
        with self.assertRaises(ValueError): self.move(4,2,2)
        self.move(4,None,3)
        self.assertIsNone(self.db.execute("SELECT parent_id FROM locations WHERE id=4").fetchone()[0])
    def test_cycle_and_invalid_target(self):
        for target in ("4","5",999,True,0,"-1"):
            with self.assertRaises(ValueError): self.move(4,target,2)
        self.assertEqual(self.db.execute("SELECT parent_id FROM locations WHERE id=4").fetchone()[0],2)
    def test_duplicate_sibling(self):
        self.db.execute("INSERT INTO locations VALUES(6,'kiste 3',3,'duplicate','','','','')")
        self.db.commit()
        with self.assertRaises(ValueError): self.move(4,3,2)
        with self.assertRaises(ValueError): validate_parent(self.db,None,3,"Kiste 3")
        self.assertEqual(self.db.execute("SELECT parent_id FROM locations WHERE id=4").fetchone()[0],2)

if __name__=="__main__":
    unittest.main()
