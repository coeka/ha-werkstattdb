import json,unittest,uuid,sqlite3
import test_stock_ops
import catalog_search as cs,stock_ops as so,workshop as w,inventory_plus as inv,enrichment,sync_exchange as s

def uid():return str(uuid.uuid4())
def key(prefix):return prefix+uuid.uuid4().hex

class SyncTest(unittest.TestCase):
    def setUp(self):
        test_stock_ops.InventoryTest.setUp(self)
        w.init(self.db);inv.init(self.db);enrichment.init(self.db)
        s.init(self.db);s.init(self.db);self.db.commit()
        self.snapshot=s.export(self.db)
        self.i1=self.db.execute('SELECT item_key FROM sync_items WHERE item_id=1').fetchone()[0]
        self.i2=self.db.execute('SELECT item_key FROM sync_items WHERE item_id=2').fetchone()[0]
    def event(self,kind,**kwargs):return dict(event_id=uid(),kind=kind,**kwargs)
    def batch(self,*events):return dict(format=s.FORMAT,dataset_id=self.snapshot['dataset_id'],batch_id=uid(),events=list(events))
    def stock(self,delta,expected=7,revision=1,**kw):
        return self.event('stock',item_key=self.i1,location_key='q1',expected_quantity=expected,expected_revision=revision,delta=delta,unit='Stück',**kw)
    def commit(self,d):return s.review(self.db,d,True,s.review(self.db,d)['approval'],True)
    def test_initial_migration_and_preview_replay(self):
        self.assertEqual(self.snapshot['format'],'werkstattdb-sync-snapshot-v1')
        self.assertEqual({i['location_key'] for i in self.snapshot['locations']},{'q1','q2'})
        self.assertEqual(s.export(self.db)['dataset_id'],self.snapshot['dataset_id'])
        d=self.batch(self.stock(-2,occurred_at='2026-12-21T14:30:00+01:00'),self.stock(3,5))
        p=s.review(self.db,d)
        self.assertEqual(p['events'][1]['after'],8)
        self.assertEqual(so.quantity(self.db,1,1),7)
        self.assertEqual(s.history(self.db),[])
        with self.assertRaises(ValueError):s.review(self.db,d,True,p['approval'],False)
        s.review(self.db,d,True,p['approval'],True)
        self.assertEqual(so.quantity(self.db,1,1),8);self.assertEqual(len(s.history(self.db)),1)
        self.assertEqual(self.db.execute('SELECT created_at FROM stock_movements ORDER BY id LIMIT 1 OFFSET 1').fetchone()[0],'2026-12-21 13:30:00')
        self.assertEqual(len(s.export(self.db)['last_import']['event_ids']),2)
        with self.assertRaises(ValueError):s.review(self.db,d)
        with self.assertRaises(ValueError):s.review(self.db,dict(d,batch_id=uid()))
        with self.assertRaises(ValueError):s.review(self.db,self.batch(d['events'][0],self.stock(1,8,3)))
    def test_local_change_and_rollback(self):
        d=self.batch(self.stock(-2));p=s.review(self.db,d)
        with self.db:
            oid=so.operation(self.db,'Bestandsbuchung')
            so.set_stock(self.db,1,1,8);so.record(self.db,oid,1,1,7,8,'Test')
            so.set_stock(self.db,1,1,7);so.record(self.db,oid,1,1,8,7,'Test')
        with self.assertRaises(ValueError):s.review(self.db,d,True,p['approval'],True)
        self.assertEqual(so.quantity(self.db,1,1),7)
        d=self.batch(self.stock(-2,revision=3),self.stock(-99,5,3))
        with self.assertRaises(ValueError):s.review(self.db,d)
        self.assertEqual(so.quantity(self.db,1,1),7);self.assertEqual(s.history(self.db),[])
    def test_hierarchy_and_new_article(self):
        nk=key('WDB-LOC-');ik=key('WDB-ITEM-')
        d=self.batch(self.event('location_create',location_key=nk,name='Schrank 2',parent_key=None),
            self.event('location_update',location_key='q2',name='Kiste 3',parent_key=nk,expected_revision=0),
            self.event('item_create',item_key=ik,data={'name':'Bohrer 7mm','unit':'Stück','item_type':'Verbrauchsmaterial','manufacturer':'Test'}),
            self.event('stock',item_key=ik,location_key='q2',expected_quantity=0,expected_revision=0,delta=4,unit='Stück'))
        p=s.review(self.db,d);self.assertEqual(p['events'][1]['after'],'Schrank 2 › Kiste 3')
        self.assertEqual(len(cs.catalog(self.db)),2);self.commit(d)
        self.assertEqual(self.db.execute("SELECT qr_token,nfc_uid FROM locations WHERE id=2").fetchone(),('q2','tag2'))
        self.assertEqual(cs.path_map(self.db)[2],'Schrank 2 › Kiste 3')
        snap=s.export(self.db);self.assertTrue(any(x['item_key']==ik and x['quantity']==4 for x in snap['stocks']))
        self.assertEqual(next(x for x in snap['locations'] if x['location_key']=='q2')['revision'],1)
        with self.assertRaises(ValueError):s.review(self.db,self.batch(self.event('location_update',location_key=nk,name='Schrank 2',parent_key='q2',expected_revision=0)))
    def test_transfer_reservation(self):
        ev=self.event('transfer',item_key=self.i1,from_key='q1',to_key='q2',from_expected_quantity=7,from_expected_revision=1,to_expected_quantity=2,to_expected_revision=0,quantity=3,unit='Stück')
        d=self.batch(ev);p=s.review(self.db,d)
        with self.db:w.project_action(self.db,'create',{'name':'Regal','confirmed':True})
        with self.db:w.project_action(self.db,'material',{'project_id':1,'item_id':1,'required':6,'confirmed':True})
        with self.db:w.project_action(self.db,'reserve',{'material_id':1,'location_id':1,'quantity':6,'confirmed':True})
        with self.assertRaises(ValueError):s.review(self.db,d,True,p['approval'],True)
        self.assertEqual(so.quantity(self.db,1,1),7);self.assertEqual(so.quantity(self.db,1,2),2)
        self.db.execute('DELETE FROM reservations');self.db.commit()
        self.commit(d);self.assertEqual(so.quantity(self.db,1,1),4);self.assertEqual(so.quantity(self.db,1,2),5)
        self.assertEqual(self.db.execute("SELECT kind FROM stock_operations ORDER BY rowid DESC LIMIT 1").fetchone()[0],'Umbuchung')
    def test_stammdaten_conflict_and_deleted_keys(self):
        d=self.batch(self.event('item_update',item_key=self.i1,expected_revision=0,data={'manufacturer':'Test','description':'Neue Beschreibung'}))
        self.commit(d)
        self.assertEqual(self.db.execute('SELECT revision FROM sync_items WHERE item_id=1').fetchone()[0],1)
        stale=self.batch(self.event('item_update',item_key=self.i1,expected_revision=1,data={'model':'A'}))
        self.db.execute("UPDATE manufacturers SET name='Lokal' WHERE name='Test'");self.db.commit()
        with self.assertRaises(ValueError):s.review(self.db,stale)
        # Permanently reserve keys of deleted objects.
        ik=key('WDB-ITEM-');d=self.batch(self.event('item_create',item_key=ik,data={'name':'Testobjekt','unit':'Stück','item_type':'Werkzeug'}));self.commit(d)
        self.db.execute('DELETE FROM items WHERE id=(SELECT item_id FROM sync_items WHERE item_key=?)',(ik,));self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError):s.review(self.db,self.batch(self.event('item_create',item_key=ik,data={'name':'Anderer Artikel','unit':'Stück','item_type':'Werkzeug'})))
        self.assertNotIn('app_settings',self.snapshot)
        with self.assertRaises(ValueError):s.review(self.db,dict(self.batch(self.stock(1)),dataset_id='other'))
    def test_existing_batch_import_after_migration(self):
        import batch_import
        d={'format':'werkstattdb-inventur-v1','import_id':uid(),'lagerorte':[['Garage','Regal 2']],'artikel':[{'name':'Neues Werkzeug','einheit':'Stück','menge':5,'lagerort':['Garage','Regal 2']}]}
        p=batch_import.preview(self.db,d)
        batch_import.commit(self.db,d,p['approval'],True,True,True)
        snap=s.export(self.db)
        self.assertTrue(any(x['name']=='Neues Werkzeug' for x in snap['articles']))
        self.assertTrue(any(x['path']=='Garage › Regal 2' for x in snap['locations']))

if __name__=='__main__':unittest.main()
