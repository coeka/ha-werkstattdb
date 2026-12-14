import unittest
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from test_apple_booking import BookingTest
from visual_review import VisualReview
from assist_readonly import start_assist

class VisualTest(BookingTest):
    def setUp(self):
        super().setUp()
        self.visual=VisualReview(self.path,True)
        s=start_assist(self.path,{"assist_enabled":True,"assist_token":self.token,"apple_preview_enabled":True,"apple_booking_enabled":True},("127.0.0.1",0),visual_review=self.visual)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.url="http://127.0.0.1:"+str(s.server_port)
    def submit(self,*entries):
        p={"event":"visual","text":"Ich habe Hammer gekauft.","output":{"artikel":list(entries)}}
        self.assertEqual(self.call("dialog",p,False)[0],401)
        code,v=self.call("dialog",p)
        self.assertEqual(code,200)
        self.assertEqual(v["status"],"visual_ready")
        self.assertTrue(v["open_url"].startswith("homeassistant://navigate/"))
        return self.visual.inbox()["reviews"][-1]
    def event(self,v,event,**extra):
        return self.visual.action(dict(session=v["session"],revision=v["revision"],event=event,**extra))
    def test_visual_edit_and_book(self):
        before=self.path.read_bytes()
        v=self.submit(self.entry())
        self.assertTrue(v["can_commit"])
        with self.assertRaises(ValueError): self.event(v,"commit")
        n=self.event(v,"revise",output={"artikel":[self.entry(menge=2)]})
        self.assertEqual(before,self.path.read_bytes())
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True)
        self.assertEqual(self.event(n,"commit",confirmed=True)["booked"][0]["quantity"],5)
        with self.assertRaises(ValueError): self.event(n,"commit",confirmed=True)
        self.assertEqual(self.count(),1)
        self.assertEqual(self.visual.inbox()["reviews"],[])
    def test_visual_list_from_shortcut(self):
        before=self.path.read_bytes()
        for output in ([self.entry(), self.entry(menge=2)], __import__("json").dumps([self.entry()])):
            code,v=self.call("dialog",{"event":"visual","text":"Hammer gekauft","output":output})
            self.assertEqual(code,200)
            self.assertEqual(v["status"],"visual_ready")
            self.assertTrue(v["open_url"])
            review=self.visual.inbox()["reviews"][-1]
            self.event(review,"cancel")
        self.assertEqual(self.call("dialog",{"event":"visual","text":"Hammer gekauft","output":[None]})[0],400)
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(self.count(),0)
    def test_visual_missing_cancel(self):
        v=self.submit(self.entry(menge=None))
        self.assertFalse(v["can_commit"])
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True)
        self.event(v,"cancel")
        self.assertEqual(self.count(),0)
    def test_visual_disabled(self):
        self.visual.booking_enabled=False
        v=self.submit(self.entry())
        self.assertFalse(v["can_commit"])
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True)
    def test_visual_five_articles_and_neuanlage(self):
        before=self.path.read_bytes()
        v=self.submit(self.entry(menge=2),self.entry(name="Säge",hersteller="Bosch",modell="X",lagerort="Garage, Schrank 2"),self.entry(name="Schrauben M8 x 30",menge=50),self.entry(name="Muttern M8",menge=10),self.entry(name="Unterlegscheiben M8",menge=20))
        self.assertEqual(len(v["articles"]),5)
        self.assertTrue(v["new_entities"])
        self.assertTrue(v["rows"][1]["new_article"])
        self.assertTrue(v["rows"][1]["new_manufacturer"])
        self.assertTrue(v["rows"][1]["new_location"])
        self.assertEqual((v["rows"][0]["stock_before"],v["rows"][0]["stock_after"]),(3,5))
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True)
        self.assertEqual(before,self.path.read_bytes())
        entries=[dict(a["fields"]) for a in v["articles"]]
        entries[0]["menge"]=4
        entries.pop()
        n=self.event(v,"revise",output={"artikel":entries})
        self.assertEqual(len(n["articles"]),4)
        self.assertEqual(n["rows"][0]["stock_after"],7)
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True,confirm_new=True)
        self.assertEqual(before,self.path.read_bytes())
        result=self.event(n,"commit",confirmed=True,confirm_new=True)
        self.assertEqual(len(result["booked"]),4)
        self.assertEqual(self.count(),4)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM items").fetchone()[0],4)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM manufacturers").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM locations").fetchone()[0],2)

    def test_visual_cumulative_withdrawal(self):
        before=self.path.read_bytes()
        v=self.submit(self.entry(menge=2,richtung="out"),self.entry(menge=2,richtung="out"))
        self.assertEqual(v["rows"][0]["stock_after"],1)
        self.assertEqual(v["rows"][1]["stock_before"],1)
        self.assertEqual(v["rows"][1]["stock_after"],-1)
        self.assertFalse(v["can_commit"])
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True)
        n=self.event(v,"revise",output={"artikel":[self.entry(menge=1,richtung="out"),self.entry(menge=2,richtung="out")]})
        self.assertTrue(n["can_commit"])
        self.assertEqual(n["rows"][1]["stock_after"],0)
        self.assertEqual(before,self.path.read_bytes())
        self.event(n,"cancel")
        self.assertEqual(self.count(),0)

    def test_spoken_hierarchy_under_existing_cabinet(self):
        with sqlite3.connect(self.path) as db:
            db.executescript("INSERT INTO locations VALUES(2,'Schrank 5',1,'s5'); INSERT INTO locations VALUES(3,'Fach 2',2,'f2');")
        before=self.path.read_bytes()
        v=self.submit(self.entry(lagerort="Schrank fünf Fach zwei Kiste drei",menge=5))
        self.assertTrue(v["can_commit"])
        self.assertTrue(v["rows"][0]["new_location"])
        self.assertEqual(v["rows"][0]["location_parent_id"],3)
        self.assertEqual(v["rows"][0]["fields"]["lagerort"],"Garage › Schrank 5 › Fach 2 › Kiste 3")
        self.assertEqual(before,self.path.read_bytes())
        self.event(v,"commit",confirmed=True,confirm_new=True)
        with sqlite3.connect(self.path) as db:
            box=db.execute("SELECT id,parent_id,qr_token FROM locations WHERE name='Kiste 3'").fetchone()
            self.assertEqual(box[1],3)
            self.assertTrue(box[2].startswith("WDB-LOC-"))
            self.assertEqual(db.execute("SELECT quantity FROM item_locations WHERE item_id=1 AND location_id=?",(box[0],)).fetchone()[0],5)
            self.assertEqual(db.execute("SELECT count(*) FROM locations").fetchone()[0],4)

    def test_spoken_hierarchy_ambiguous_parent(self):
        with sqlite3.connect(self.path) as db:
            db.executescript("INSERT INTO locations VALUES(2,'Schrank 5',1,'s5'); INSERT INTO locations VALUES(3,'Werkstatt',NULL,'w'); INSERT INTO locations VALUES(4,'Schrank 5',3,'s5b');")
        v=self.submit(self.entry(lagerort="Schrank fünf Kiste drei"))
        self.assertFalse(v["can_commit"])
        self.assertTrue(v["articles"][0]["location_parent_ambiguous"])
        with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True,confirm_new=True)
        n=self.event(v,"revise",output={"artikel":[self.entry(lagerort="Garage, Schrank 5, Kiste 3")]})
        self.assertTrue(n["can_commit"])
        self.assertEqual(n["rows"][0]["location_parent_id"],2)
        self.assertEqual(self.count(),0)

    def test_stale_hierarchy_cannot_recreate_old_parent(self):
        with sqlite3.connect(self.path) as db:
            db.executescript("INSERT INTO locations VALUES(2,'Schrank 5',1,'s5'); INSERT INTO locations VALUES(3,'Schrank 1',1,'s1'); INSERT INTO locations VALUES(4,'Kiste 3',2,'box');")
        old=self.submit(self.entry(lagerort="Schrank 5 Kiste 3"))
        new=self.submit(self.entry(lagerort="Schrank 5 Kiste 3 Fach 2"))
        from location_tree import move_location
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            move_location(db,4,3,2)
        for v in (old,new):
            with self.assertRaises(ValueError): self.event(v,"commit",confirmed=True,confirm_new=True)
        self.assertEqual(self.count(),0)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM locations").fetchone()[0],4)
            self.assertEqual(db.execute("SELECT parent_id,qr_token FROM locations WHERE id=4").fetchone(),(3,"box"))

    def test_visual_replay(self):
        v=self.submit(self.entry())
        def attempt(_):
            try: self.event(v,"commit",confirmed=True); return True
            except ValueError: return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt,range(2))),[False,True])
        self.assertEqual(self.count(),1)

if __name__=="__main__":
    unittest.main()
