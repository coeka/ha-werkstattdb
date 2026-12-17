import sqlite3,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
import test_stock_ops
import workshop, stock_ops, ha_status, photo_review

class WorkshopTest(test_stock_ops.InventoryTest):
    def setUp(self):
        super().setUp();workshop.init(self.db)
        self.db.execute("UPDATE items SET item_type='Werkzeug' WHERE id=1");self.db.commit()

    def tool(self,action,**args):
        with self.db: return workshop.tool_action(self.db,action,dict(args,confirmed=True))
    def project(self,action,**args):
        with self.db: return workshop.project_action(self.db,action,dict(args,confirmed=True))
    def test_loans(self):
        self.tool("lend",item_id=1,location_id=1,quantity=2,borrower="Test",due_date="2020-01-01")
        self.assertEqual(stock_ops.quantity(self.db,1,1),5)
        self.assertEqual(ha_status.summary(self.db)["loans_overdue"],1)
        self.tool("return",id=1)
        self.assertEqual(stock_ops.quantity(self.db,1,1),7)
        with self.assertRaises(ValueError):self.tool("return",id=1)
        self.tool("condition",item_id=1,condition="Defekt")
        with self.assertRaises(ValueError):self.tool("lend",item_id=1,location_id=1,quantity=1,borrower="Test")
    def test_maintenance(self):
        self.tool("maintenance",item_id=1,task="Prüfen",interval_days=30,next_date="2020-01-01")
        self.assertEqual(ha_status.summary(self.db)["maintenance_due"],1)
        self.tool("complete",id=1,date="2020-01-02",notes="OK")
        self.assertEqual(workshop.tool_list(self.db)["maintenance"][0]["next_date"],"2020-02-01")
        with self.assertRaises(ValueError):self.tool("complete",id=1,date="2020-01-02")
        self.tool("link",item_id=1,related_id=2,kind="Zubehör")
        self.assertEqual(len(workshop.tool_list(self.db)["links"]),1)
    def test_projects_reservations(self):
        self.project("create",name="Testprojekt")
        self.project("material",project_id=1,item_id=1,required=10,unit_cost=2.5)
        self.project("reserve",material_id=1,location_id=1,quantity=6)
        with self.assertRaises(sqlite3.IntegrityError),self.db:stock_ops.set_stock(self.db,1,1,5)
        with self.assertRaises(ValueError):self.tool("lend",item_id=1,location_id=1,quantity=2,borrower="Test")
        with self.assertRaises(ValueError):self.project("status",project_id=1,status="abgeschlossen")
        p=workshop.project_list(self.db)[0];self.assertEqual(p["estimate"],25);self.assertEqual(p["materials"][0]["missing"],1)
        self.project("consume",material_id=1,location_id=1,quantity=2)
        self.assertEqual(stock_ops.quantity(self.db,1,1),5)
        self.project("release",material_id=1,location_id=1,quantity=4)
        self.project("cost",material_id=1,actual_cost=7)
        self.project("status",project_id=1,status="abgeschlossen")
        self.assertEqual(workshop.project_list(self.db)[0]["actual"],7)
    def test_catalog_photo(self):
        self.db.execute("UPDATE items SET model='ABC-123',part_number='99-882' WHERE id=1");self.db.commit()
        p=photo_review.suggestions(self.db,"Modell: ABC-123\nArtikelnummer: 99-882")
        self.assertEqual(p["matches"][0]["id"],1)
        self.assertEqual(p["fields"]["model"],"ABC-123")
        self.assertEqual(photo_review.suggestions(self.db,"unbekannt")["matches"],[])
        out=photo_review.visual_review(self.db,{"name":"Schrauben M8","model":"ABC-123","properties":{"Länge":"30 mm"}})
        self.assertEqual(out["visual_fields"]["properties"],{"Länge":"30 mm"})
        with self.assertRaises(ValueError):photo_review.visual_review(self.db,{"menge":10})
        with self.assertRaises(ValueError):photo_review.local_vision("",{})
        with self.assertRaises(ValueError):photo_review.local_vision("",{"vision_enabled":True,"vision_host":"8.8.8.8","vision_model":"test"})
    # Inherited stock tests use two equal article types; keep their original fixture.
    def test_merge_and_history(self):
        self.db.execute("UPDATE items SET item_type='Verbrauchsmaterial' WHERE id=1");self.db.commit()
        super().test_merge_and_history()
    def test_merge_conflicting_properties_and_stale(self):
        self.db.execute("UPDATE items SET item_type='Verbrauchsmaterial' WHERE id=1");self.db.commit()
        super().test_merge_conflicting_properties_and_stale()

if __name__=="__main__":unittest.main()
