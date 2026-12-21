import json,uuid,unittest
import test_stock_ops
import catalog_search as cs,stock_ops as so,workshop,inventory_plus as inv,enrichment,sync_exchange,batch_import as batch,price_import as p

class PriceImportTest(unittest.TestCase):
    def setUp(self):
        test_stock_ops.InventoryTest.setUp(self)
        workshop.init(self.db);inv.init(self.db);enrichment.init(self.db);sync_exchange.init(self.db)
        self.db.execute("UPDATE items SET name='Muttern M8' WHERE id=2");self.db.commit()
        self.key=self.db.execute('SELECT item_key FROM sync_items WHERE item_id=1').fetchone()[0]
    def uid(self):return str(uuid.uuid4())
    def data(self,*articles):return {'format':p.FORMAT,'import_id':self.uid(),'artikel':list(articles)}
    def article(self,**kw):return dict(name='Schrauben M8',einheit='Stück',item_key=self.key,**kw)
    def commit(self,d): 
        prev=p.review(self.db,d)
        with self.db:return p.review(self.db,d,True,prev['approval'],True)
    def test_batch_prices_and_fingerprint(self):
        doc={'format':'werkstattdb-inventur-v1','import_id':self.uid(),'lagerorte':[],'artikel':[
            {'name':'Schrauben M8','einheit':'Stück','menge':7,'lagerort':['Schrank 1'],'preise':[{'art':'einkauf','packungspreis':4.5,'packungsmenge':100,'lieferant':'Test','datum':'2025-01-01'}]},
            {'name':'Schrauben M8','einheit':'Stück','menge':2,'lagerort':['Schrank 1','Kiste 3'],'preise':[{'art':'einkauf','packungspreis':4.5,'packungsmenge':100,'lieferant':'Test','datum':'2025-01-01'}]},
            {'name':'Neuer Artikel','einheit':'Stück','menge':2,'lagerort':['Schrank 1'],'preis':2.5}]}
        prev=batch.preview(self.db,doc)
        self.assertEqual(len(prev['price_rows']),2);self.assertEqual(len(p.history(self.db)),0)
        r=batch.commit(self.db,doc,prev['approval'],True,True,True)
        self.assertEqual(r['prices'],2)
        self.assertEqual(len(p.history(self.db)),2);self.assertEqual(so.quantity(self.db,1,1),7)
        stats=inv.statistics(self.db);self.assertEqual(stats['purchase_basis_value'],.41);self.assertEqual(stats['estimate_basis_value'],5);self.assertEqual(stats['purchase_cost'],0)
        doc['import_id']=self.uid();doc['artikel'][0]['preise'][0]['packungspreis']=6
        with self.assertRaises(ValueError):batch.preview(self.db,doc)
    def test_existing_price_import_dedup_and_no_stock_changes(self):
        d=self.data(self.article(einkaufspreis=2.5,lieferant='Baumarkt',kaufdatum='2023-02-01'))
        prev=p.review(self.db,d);self.assertEqual(len(p.history(self.db)),0)
        with self.assertRaises(ValueError),self.db:p.review(self.db,d,True,prev['approval'],False)
        self.commit(d)
        self.assertEqual(so.quantity(self.db,1,1),7);self.assertEqual(so.quantity(self.db,1,2),2)
        self.assertEqual(self.db.execute("SELECT qr_token,nfc_uid FROM locations WHERE id=1").fetchone(),('q1','tag1'))
        self.assertEqual(inv.statistics(self.db)['stock_value'],22.5)
        self.assertEqual(inv.statistics(self.db)['purchase_cost'],0)
        self.assertEqual(inv.purchasing(self.db)['prices'][0]['supplier'],'Baumarkt')
        with self.assertRaises(ValueError):p.review(self.db,dict(d,import_id=self.uid()))
        self.assertEqual(sync_exchange.export(self.db)['price_records'][0]['item_key'],self.key)
    def test_stale_preview_and_match_validation(self):
        d=self.data(self.article(preis=2))
        preview=p.review(self.db,d)
        self.commit(self.data(self.article(schaetzwert=1)))
        with self.assertRaises(ValueError),self.db:p.review(self.db,d,True,preview['approval'],True)
        for a in ({'name':'Schrauben','einheit':'Stück','preis':2},{'name':'Schrauben M8','einheit':'kg','preis':2},{'name':'Schrauben M8','einheit':'Stück','preis':-1},{'name':'Schrauben M8','einheit':'Stück','preis':2,'menge':5},{'name':'Schrauben M8','einheit':'Stück','preise':[{'art':'einkauf','packungspreis':1,'packungsmenge':0}]},{'name':'Schrauben M8','einheit':'Stück','preise':[{'art':'einkauf','packungspreis':1,'packungsmenge':1,'waehrung':'USD'}]}):
            with self.assertRaises(ValueError):p.review(self.db,self.data(a))
        self.assertEqual(len(p.history(self.db)),1)
    def test_actual_beats_estimate_and_offer_but_not_expenses(self):
        self.commit(self.data(self.article(einkaufspreis=2,kaufdatum='2000-01-01',schaetzwert=10)))
        self.assertEqual(inv.statistics(self.db)['purchase_basis_value'],18)
        self.db.execute("INSERT INTO suppliers(id,name) VALUES(1,'Test')");self.db.commit()
        with self.db:inv.buy_action(self.db,'offer',dict(confirmed=True,item_id=1,supplier_id=1,pack_qty=1,pack_price=3))
        self.assertEqual(inv.statistics(self.db)['stock_value'],18)
        oid=inv.purchasing(self.db)['offers'][0]['id']
        with self.db:order=inv.buy_action(self.db,'order',dict(confirmed=True,supplier_id=1))['id']
        with self.db:inv.buy_action(self.db,'line',dict(confirmed=True,order_id=order,offer_id=oid,packages=1))
        with self.db:inv.buy_action(self.db,'status',dict(confirmed=True,order_id=order,status='Bestellt'))
        line=inv.purchasing(self.db)['orders'][0]['lines'][0]['id']
        with self.db:inv.buy_action(self.db,'receive',dict(confirmed=True,line_id=line,location_id=1,quantity=1,expected_received=0))
        stat=inv.statistics(self.db);self.assertEqual(stat['stock_value'],30);self.assertEqual(stat['purchase_cost'],3)

if __name__=='__main__':unittest.main()
