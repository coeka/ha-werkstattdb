import sqlite3,sys,unittest, tempfile
from pathlib import Path
from io import BytesIO
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))
import test_stock_ops
import inventory_plus as inv
import stock_ops,workshop,backup_ops

class InventoryPlusTest(test_stock_ops.InventoryTest):
    def setUp(self):
        super().setUp();workshop.init(self.db);inv.init(self.db)
        self.db.execute("INSERT INTO suppliers(id,name) VALUES(1,'Testlieferant')");self.db.commit()

    def buy(self,action,**kw):
        with self.db:return inv.buy_action(self.db,action,dict(kw,confirmed=True))
    def warehouse(self,action,**kw):
        with self.db:return inv.warehouse_action(self.db,action,dict(kw,confirmed=True))
    def test_batch_warehouse(self):
        p={"kind":"transfer","location_id":1,"target_id":2,"rows":[{"item_id":1,"quantity":3}]}
        prev=inv.batch(self.db,p);self.assertEqual(prev["rows"][0]["after"],4)
        with self.db:r=inv.batch(self.db,dict(p,approval=prev["approval"],confirmed=True),True)
        self.assertEqual(stock_ops.quantity(self.db,1,1),4);self.assertEqual(stock_ops.quantity(self.db,1,2),5)
        with self.assertRaises(ValueError),self.db:inv.batch(self.db,dict(p,approval=prev["approval"],confirmed=True),True)
        with self.db:stock_ops.undo(self.db,r["operation_id"],True)
        self.assertEqual(stock_ops.quantity(self.db,1,1),7)
        p={"kind":"count","location_id":2,"rows":[{"item_id":2,"quantity":0}]};prev=inv.batch(self.db,p)
        with self.db:inv.batch(self.db,dict(p,approval=prev["approval"],confirmed=True),True)
        self.assertEqual(stock_ops.quantity(self.db,2,2),0);self.assertEqual(stock_ops.quantity(self.db,1,2),2)
        self.assertEqual(inv.occupancy(self.db)[0]["subtree_positions"],2)

    def test_reservation_blocks_batch(self):
        with self.db:
            workshop.project_action(self.db,"create",{"name":"Test","confirmed":True})
        with self.db:
            workshop.project_action(self.db,"material",{"project_id":1,"item_id":1,"required":6,"confirmed":True})
        with self.db:
            workshop.project_action(self.db,"reserve",{"material_id":1,"location_id":1,"quantity":6,"confirmed":True})
        p={"kind":"transfer","location_id":1,"target_id":2,"rows":[{"item_id":1,"quantity":2}]}
        with self.assertRaises(ValueError):inv.batch(self.db,p)
        self.assertEqual(stock_ops.quantity(self.db,1,1),7)

    def test_variants_and_remnant(self):
        self.warehouse("variant",item_id=1,family="Schrauben",label="M8")
        self.warehouse("capacity",location_id=1,positions=10)
        self.assertTrue(inv.suggestions(self.db,1))
        r=self.warehouse("remnant",item_id=1,location_id=1,target_id=2,source_quantity=2,length_mm=30)
        self.assertEqual(stock_ops.quantity(self.db,1,1),5)
        self.assertEqual(stock_ops.quantity(self.db,r["item_id"],2),1)
        self.assertEqual(inv.warehouse_view(self.db)["remnants"][0]["length_mm"],30)

    def test_purchase_packages_partial_receipt_and_stats(self):
        self.buy("offer",item_id=1,supplier_id=1,pack_qty=5,pack_price=10,sku="M8-5")
        d=inv.purchasing(self.db);row=next(r for r in d["shopping"] if r["item_id"]==1)
        self.assertEqual(row["packages"],3);self.assertEqual(row["estimated"],30)
        oid=self.buy("order",supplier_id=1,reference="P100")["id"]
        self.buy("line",order_id=oid,offer_id=d["offers"][0]["id"],packages=3)
        self.buy("status",order_id=oid,status="Bestellt")
        self.assertTrue(inv.receipt_suggestions(self.db,"Bestellung P100"))
        line=inv.purchasing(self.db)["orders"][0]["lines"][0]
        self.buy("receive",line_id=line["id"],location_id=2,quantity=5,expected_received=0)
        self.assertEqual(stock_ops.quantity(self.db,1,2),7)
        self.assertEqual(inv.purchasing(self.db)["orders"][0]["status"],"Teilweise")
        with self.assertRaises(ValueError):self.buy("receive",line_id=line["id"],location_id=2,quantity=5,expected_received=0)
        self.buy("receive",line_id=line["id"],location_id=2,quantity=10,expected_received=5)
        self.assertEqual(inv.purchasing(self.db)["orders"][0]["status"],"Erhalten")
        stats=inv.statistics(self.db,90);self.assertEqual(stats["stock_value"],48);self.assertEqual(stats["purchase_cost"],30);self.assertEqual(stats["unpriced_articles"],1)
        self.assertEqual(stats["withdrawals"],[])

    def test_backup_restore_and_export(self):
        folder=Path(self.path).parent
        self.db.execute("INSERT INTO app_settings VALUES('nextcloud_password','fictional-test')");self.db.commit()
        snapshot=backup_ops.snapshot(self.path,folder)
        self.assertTrue(backup_ops.check(snapshot,self.path)["ok"])
        self.assertNotIn("app_settings",backup_ops.export_data(self.db)["tables"])
        loaded=backup_ops.accept_upload(self.path,folder,BytesIO(snapshot.read_bytes()),snapshot.stat().st_size)
        self.assertEqual(loaded["articles"],2)
        with self.assertRaises((ValueError,sqlite3.Error)):backup_ops.accept_upload(self.path,folder,BytesIO(b"bad"),3)
        self.db.execute("UPDATE items SET name='Geändert' WHERE id=1");self.db.commit()
        backup_ops.stage(self.path,folder,snapshot.name)
        self.assertTrue((folder/"restore.pending.sqlite").exists())
        self.db.close()
        self.assertTrue(backup_ops.apply_pending(self.path,folder))
        with sqlite3.connect(self.path) as db:self.assertEqual(db.execute("SELECT name FROM items WHERE id=1").fetchone()[0],"Schrauben M8")
        self.assertFalse((folder/"restore.pending.sqlite").exists())
        self.assertTrue(any(x["name"].startswith("before-restore") for x in backup_ops.files(folder)))

if __name__=="__main__":unittest.main()
