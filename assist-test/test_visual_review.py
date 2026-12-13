import unittest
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
