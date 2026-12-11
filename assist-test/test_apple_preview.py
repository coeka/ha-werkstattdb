import sys
import sqlite3
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
from apple_preview import FIELDS, preview, Sessions

class PreviewTest(unittest.TestCase):
    def test_preview(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"db.sqlite"
            with sqlite3.connect(p) as db:
                db.executescript("""
                CREATE TABLE manufacturers(id INTEGER,name TEXT);
                CREATE TABLE items(id INTEGER,name TEXT,model TEXT,unit TEXT,manufacturer_id INTEGER);
                CREATE TABLE locations(id INTEGER,name TEXT,parent_id INTEGER);
                INSERT INTO items VALUES(1,'Schrauben M6 x 40','','Stück',NULL);
                INSERT INTO locations VALUES(1,'Garage',NULL),(2,'Schrank 2',1);
                """)
            before = p.read_bytes()
            entry = dict.fromkeys(FIELDS)
            entry.update(name="Schrauben M6 x 40", menge=200, einheit="Stück", lagerort="Garage, Schrank 2", richtung="in")
            result = preview(p,"200 Schrauben M6 x 40",{"artikel":[entry]})
            self.assertEqual(result["articles"][0]["location_candidates"],[2])
            self.assertEqual(result["articles"][0]["item_candidates"][0]["id"],1)
            self.assertFalse(result["can_commit"])
            self.assertEqual(result["questions"],[])
            self.assertEqual(before,p.read_bytes())
            for bad in [True, float("nan"), -1, "200"]:
                with self.assertRaises(ValueError):
                    preview(p,"Test",{"artikel":[dict(entry,menge=bad)]})
            with self.assertRaises(ValueError):
                preview(p,"Test",{"artikel":[{"name":"Hammer"}]})
    def test_sessions(self):
        s = Sessions(limit=1)
        key = s.put({"test":1})
        self.assertEqual(s.get(key),{"test":1})
        with self.assertRaises(ValueError):
            s.put({})
        s.cancel(key)
        self.assertIsNone(s.get(key))
        expired = Sessions(ttl=0)
        self.assertIsNone(expired.get(expired.put({})))

if __name__ == "__main__":
    unittest.main()
