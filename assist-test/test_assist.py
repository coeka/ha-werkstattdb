import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "werkstattdb/app"))
from assist_readonly import lookup

class LookupTest(unittest.TestCase):
    def test_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"
            with sqlite3.connect(path) as db:
                db.executescript("""
                CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT, unit TEXT);
                CREATE TABLE item_locations(item_id INTEGER, quantity REAL);
                INSERT INTO items VALUES (1,'Schrauben M8','Stück'),(2,'Schrauben M6','Stück'),(3,'Hammer','Stück');
                INSERT INTO item_locations VALUES (1,5),(1,7);
                """)
            self.assertEqual(lookup(path, "SCHRAUBEN M8"), "Bestand Schrauben M8: 12 Stück.")
            self.assertIn("Mehrere", lookup(path, "Schrauben"))
            self.assertIn("Kein", lookup(path, "Bohrer"))
            self.assertEqual(lookup(path, "Hammer"), "Bestand Hammer: 0 Stück.")

if __name__ == "__main__":
    unittest.main()
