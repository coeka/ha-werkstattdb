import unittest
from test_apple_booking import BookingTest

class DialogTest(BookingTest):
    def dialog(self, **payload):
        return self.call("dialog", payload)
    def start(self):
        code, result=self.dialog(event="start")
        self.assertEqual(code,200)
        return result["session"]
    def text(self,key,text,**extra):
        return self.dialog(event="turn",session=key,text=text,**extra)
    def model(self,key,request,entry):
        return self.dialog(event="turn",session=key,request=request,output={"artikel":[entry]})
    def test_dialog_correction_confirmation(self):
        before=self.path.read_bytes()
        k=self.start()
        self.assertEqual(self.text(k,"Ja buchen")[0],400)
        code,m=self.text(k,"Ein Hammer gekauft in Garage")
        self.assertEqual(m["action"],"model")
        self.assertEqual(self.model(k,"wrong",self.entry())[0],400)
        code,v=self.model(k,m["request"],self.entry())
        self.assertEqual(v["state"],"review")
        self.assertEqual(self.text(k,"Ja buchen")[0],400)
        code,p=self.text(k,"Weiter")
        self.assertEqual(p["state"],"confirm")
        self.assertEqual(self.text(k,"Ja buchen",approval="wrong")[0],400)
        code,m=self.text(k,"Zwei statt einem")
        self.assertEqual(m["action"],"model")
        self.assertEqual(self.model(k,m["request"],self.entry(menge=2))[1]["state"],"review")
        code,p2=self.text(k,"Weiter")
        self.assertEqual(self.text(k,"Ja buchen",approval=p["approval"])[0],400)
        self.assertEqual(before,self.path.read_bytes())
        code,result=self.text(k,"Ja, buchen.",approval=p2["approval"])
        self.assertEqual(code,200)
        self.assertEqual(result["state"],"booked")
        self.assertEqual(result["booked"][0]["quantity"],5)
        self.assertEqual(self.text(k,"Ja buchen",approval=p2["approval"])[0],400)
        self.assertEqual(self.count(),1)
    def test_dialog_cancel_and_decline(self):
        k=self.start()
        _,m=self.text(k,"Hammer")
        _,v=self.model(k,m["request"],self.entry())
        _,p=self.text(k,"Weiter")
        self.assertEqual(self.text(k,"Nein")[1]["state"],"review")
        self.assertEqual(self.text(k,"Ja buchen",approval=p["approval"])[0],400)
        self.assertEqual(self.text(k,"Abbrechen")[1]["action"],"stop")
        self.assertEqual(self.count(),0)
    def test_dialog_missing_fields(self):
        k=self.start()
        _,m=self.text(k,"Hammer")
        self.model(k,m["request"],self.entry(menge=None))
        self.assertEqual(self.text(k,"Weiter")[1]["state"],"review")
        self.assertEqual(self.count(),0)

if __name__=="__main__":
    unittest.main()
