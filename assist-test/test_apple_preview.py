import sys
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
from apple_preview import FIELDS, preview, Sessions, path_norm, instructions, spoken_preview, decode_output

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
            self.assertIn("Schrauben M6 x 40", spoken_preview(result))
            self.assertIn("nichts gespeichert", spoken_preview(result))
            self.assertEqual(before,p.read_bytes())
            for encoded in (json.dumps({"artikel":[entry]}), json.dumps(json.dumps({"artikel":[entry]})), "```json\n"+json.dumps({"artikel":[entry]})+"\n```"):
                self.assertEqual(preview(p,"200 Schrauben M6 x 40",encoded), result)
            for encoded in ([entry], json.dumps([entry]), json.dumps(json.dumps([entry])), "```json\n"+json.dumps([entry])+"\n```"):
                self.assertEqual(preview(p,"200 Schrauben M6 x 40",encoded),result)
            self.assertEqual(before,p.read_bytes())
            for malformed in ("not json", "[]", [entry]*6, [None], [42], [{"name":"Hammer"}], "{}", {"output":{"artikel":[entry]}}, None):
                with self.assertRaises(ValueError):
                    preview(p,"Test",malformed)
            for bad in [True, float("nan"), -1, "200"]:
                with self.assertRaises(ValueError):
                    preview(p,"Test",{"artikel":[dict(entry,menge=bad)]})
            with self.assertRaises(ValueError):
                preview(p,"Test",{"artikel":[{"name":"Hammer"}]})
    def test_shortcuts_string_null(self):
        from apple_preview import clean
        entry = dict.fromkeys(FIELDS, "null")
        entry.update(name="Schrauben M8 x 30", menge=50, einheit="Stück", lagerort="Schrank 2, Fach 4", richtung="in")
        result = clean(entry)
        for key in ("hersteller", "modell", "beschreibung"):
            self.assertIsNone(result[key])
        self.assertEqual(result["menge"], 50)
        self.assertIsNone(clean(dict(entry, menge=" NULL "))["menge"])
        self.assertIsNone(clean(dict(entry, richtung="null"))["richtung"])
        self.assertEqual(clean(dict(entry, beschreibung="Nullserie"))["beschreibung"], "Nullserie")
        with self.assertRaises(ValueError):
            clean(dict(entry, menge="50"))

    def test_normalization(self):
        self.assertEqual(path_norm("Schrank zwei Fach vier"), ("schrank 2","fach 4"))
        self.assertEqual(instructions()["version"], 2)

    def test_shared_location_and_warnings(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"db.sqlite"
            with sqlite3.connect(p) as db:
                db.executescript("""
                CREATE TABLE manufacturers(id INTEGER,name TEXT);
                CREATE TABLE items(id INTEGER,name TEXT,model TEXT,unit TEXT,manufacturer_id INTEGER);
                CREATE TABLE locations(id INTEGER,name TEXT,parent_id INTEGER);
                INSERT INTO locations VALUES(1,'Garage',NULL),(2,'Schrank 2',1),(3,'Fach 4',2);
                """)
            before = p.read_bytes()
            a = dict.fromkeys(FIELDS)
            a.update(name="Schrauben M8 x 30", menge=50, einheit="Stück", lagerort="Schrank zwei Fach vier", hersteller="Bosch")
            b = dict(a, name="Akkuschrauber", modell="GSR 18V-55", menge=2)
            result = preview(p,"Schrauben und Akkuschrauber gekauft",{"artikel":[a,b]})
            self.assertEqual(result["articles"][0]["location_candidates"],[3])
            self.assertEqual(result["articles"][0]["fields"]["richtung"],"in")
            self.assertTrue(any("Gleiche Angabe" in w for w in result["warnings"]))
            self.assertEqual(sum(q.startswith("Hersteller Bosch:") for q in result["questions"]),1)
            self.assertFalse(result["can_commit"])
            self.assertEqual(before,p.read_bytes())
            with sqlite3.connect(p) as db:
                db.execute("INSERT INTO locations VALUES(4,'Werkstatt',NULL),(5,'Schrank 2',4),(6,'Fach 4',5)")
            result = preview(p,"Nicht gekauft",{"artikel":[a]})
            self.assertEqual(sorted(result["articles"][0]["location_candidates"]),[3,6])
            self.assertIsNone(result["articles"][0]["fields"]["richtung"])
            self.assertTrue(any(q.startswith("Lagerort") for q in result["questions"]))

    def test_sessions(self):
        s = Sessions(limit=1)
        key = s.put({"test":1})
        self.assertEqual(s.get(key),{"test":1})
        with self.assertRaises(ValueError):
            s.put({})
        s.replace(key, {"test":2})
        self.assertEqual(s.get(key), {"test":2})
        s.cancel(key)
        self.assertIsNone(s.get(key))
        with self.assertRaises(ValueError):
            s.replace(key, {})
        expired = Sessions(ttl=0)
        self.assertIsNone(expired.get(expired.put({})))

if __name__ == "__main__":
    unittest.main()
