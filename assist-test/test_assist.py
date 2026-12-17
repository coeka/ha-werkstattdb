import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
from assist_readonly import lookup
import catalog_search

def schema(db):
    db.executescript("""
    CREATE TABLE manufacturers(id INTEGER PRIMARY KEY,name TEXT);
    CREATE TABLE suppliers(id INTEGER PRIMARY KEY,name TEXT);
    CREATE TABLE categories(id INTEGER PRIMARY KEY,name TEXT);
    CREATE TABLE items(id INTEGER PRIMARY KEY,name TEXT,unit TEXT,manufacturer_id INTEGER,supplier_id INTEGER,category_id INTEGER,model TEXT,part_number TEXT,serial_number TEXT,description TEXT,min_stock REAL DEFAULT 0);
    CREATE TABLE locations(id INTEGER PRIMARY KEY,name TEXT,parent_id INTEGER);
    CREATE TABLE item_locations(item_id INTEGER,location_id INTEGER,quantity REAL,PRIMARY KEY(item_id,location_id));
    INSERT INTO items(id,name,unit) VALUES (1,'Schrauben M8 x 30','Stück'),(2,'Schrauben M6 x 20','Stück'),(3,'Hammer','Stück'),(4,'Messschieber','Stück');
    INSERT INTO locations VALUES(1,'Garage',NULL),(2,'Schrank 5',1),(3,'Kiste 3',2);
    INSERT INTO item_locations VALUES(1,2,5),(1,3,7);
    """)
    catalog_search.init(db)
    db.execute("UPDATE items SET properties=?,aliases=? WHERE id=1",('{"Oberfläche":"verzinkt"}','Sechskantschraube'))
    db.commit()

class LookupTest(unittest.TestCase):
    def test_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.db"
            with sqlite3.connect(path) as db:
                schema(db)
                self.assertIn("Garage › Schrank 5 › Kiste 3",lookup(path,"SCHRAUBEN M8"))
                self.assertIn("12 Stück",lookup(path,"SCHRAUBEN M8"))
                self.assertIn("Mehrere",lookup(path,"Schrauben"))
                self.assertIn("Kein",lookup(path,"Bohrer"))
                self.assertEqual(lookup(path,"Hammer"),"Bestand Hammer: 0 Stück.")
                for q in ("Wo sind meine verzinkten M8 Schrauben die mindestens 30 Millimeter lang sind","Schraubn M8","Sechskantschraube","Kiste 3 M8"):
                    # Inflected adjective and typos should still match.
                    self.assertEqual([x["id"] for x in catalog_search.search(db,q)],[1],q)
                self.assertEqual([x["id"] for x in catalog_search.search(db,"Schieblehre")],[4])
                self.assertEqual(catalog_search.search(db,"Schrauben M9"),[])
                self.assertEqual(catalog_search.search(db,"Schrauben mindestens 40 mm"),[])

if __name__=="__main__":unittest.main()
