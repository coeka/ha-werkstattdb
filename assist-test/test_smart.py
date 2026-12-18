import json,unittest
import test_stock_ops
import catalog_search as cs,stock_ops as so,workshop as w,inventory_plus as inv,enrichment as e,smart_assistant as s

class SmartTest(unittest.TestCase):
    def setUp(self):
        test_stock_ops.InventoryTest.setUp(self);w.init(self.db);inv.init(self.db);e.init(self.db)
        self.db.execute("UPDATE items SET name='Muttern M8' WHERE id=2");self.db.commit()

    def test_questions_and_booking(self):
        d=s.query(self.db,'Wo sind Schrauben M8?; Bedarf 12 Stück Schrauben M8; Entnahme 2 Stück Schrauben M8 aus Schrank 1; Zugang 3 Muttern M8 in Kiste 3')
        self.assertEqual(len(d['answers']),4)
        self.assertEqual(d['answers'][1]['items'][0]['missing'],3)
        self.assertEqual(len(d['proposed']),2)
        self.assertEqual(so.quantity(self.db,1,1),7)
        data={'rows':d['proposed']};p=s.booking(self.db,data)
        with self.db:s.booking(self.db,dict(data,approval=p['approval'],confirmed=True),True)
        self.assertEqual(so.quantity(self.db,1,1),5);self.assertEqual(so.quantity(self.db,2,2),6)
        with self.assertRaises(ValueError),self.db:s.booking(self.db,dict(data,approval=p['approval'],confirmed=True),True)
        self.assertFalse(s.query(self.db,'Zugang 2 Schrauben M8 aus Schrank 1')['proposed'])
        self.assertFalse(s.query(self.db,'Entnahme 2 Schraube M8 aus Schrank 1')['proposed'])

    def test_reservations_projects_alternatives(self):
        with self.db:w.project_action(self.db,'create',{'name':'Regal','confirmed':True})
        with self.db:w.project_action(self.db,'material',{'project_id':1,'item_id':1,'required':10,'confirmed':True})
        with self.db:w.project_action(self.db,'reserve',{'material_id':1,'location_id':1,'quantity':6,'confirmed':True})
        with self.assertRaises(ValueError):s.booking(self.db,{'rows':[{'item_id':1,'location_id':1,'delta':-2}]})
        self.assertEqual(s.query(self.db,'Materialbedarf für Projekt Regal')['answers'][0]['projects'][0]['name'],'Regal')
        with self.db:
            inv.warehouse_action(self.db,'variant',{'item_id':1,'family':'M8','label':'A','confirmed':True})
        with self.db:
            inv.warehouse_action(self.db,'variant',{'item_id':2,'family':'M8','label':'B','confirmed':True})
        self.assertEqual(s.query(self.db,'Alternativen für Schrauben M8')['answers'][0]['items'][0]['id'],2)

    def test_reference_and_fill_only(self):
        ref=[{'name':'Schrauben M8','manufacturer':'Test','model':'M8-1','description':'Nicht überschreiben','properties':{'Material':'Stahl'},'gtin':'4006381333931'}]
        with self.db:r=e.references(self.db,json.dumps(ref),'Part-DB',True)
        self.assertEqual(r['added'],1)
        with self.db:self.assertEqual(e.references(self.db,json.dumps(ref),'Part-DB',True)['added'],0)
        d=e.candidates(self.db,1);self.assertEqual(d['candidates'][0]['confidence'],'niedrig')
        scan=e.candidates(self.db,1,'4006381333931');self.assertEqual(scan['candidates'][0]['confidence'],'hoch')
        row=dict(item_id=1,identity=d['identity'],data=ref[0],source='Part-DB',confidence='mittel')
        p=e.review(self.db,[row]);fields=p['articles'][0]['fields']
        self.assertFalse(next(f for f in fields if f['field']=='description')['allowed'])
        with self.db:r=e.review(self.db,[row],True,p['approval'],True)
        i=next(i for i in cs.catalog(self.db) if i['id']==1)
        self.assertEqual(i['manufacturer'],'Test');self.assertEqual(i['description'],'verzinkt');self.assertEqual(i['properties']['GTIN'],'4006381333931');self.assertEqual(i['stock'],9)
        self.assertEqual(r['fields'],4)
        self.assertEqual(len(e.candidates(self.db,1)['evidence']),4)
        with self.assertRaises(ValueError),self.db:e.review(self.db,[row],True,p['approval'],True)

    def test_public_product_unverified(self):
        code='4006381333931'
        result=e.public_product({'status':1,'product':{'code':code,'brands':'Beispiel','product_name':'Testgerät','image_front_url':'https://example.com/image.jpg'}},code)
        self.assertEqual(result['data']['properties']['Marke laut Open Products Facts'],'Beispiel')
        self.assertNotIn('Produktbild URL',result['data']['properties'])
        self.assertNotIn('manufacturer',result['data'])
        self.assertIsNone(e.public_product({'status':1,'product':{'code':'00000000'}},code))
        with self.assertRaises(ValueError):e.online(self.db,1,code,False)

    def test_import_safety_and_tasks(self):
        with self.assertRaises(ValueError),self.db:e.references(self.db,'[{"name":"bad","gtin":"12345678"}]','test',True)
        with self.db:r=e.references(self.db,'name;manufacturer;mpn\nMuttern M8;Test;123\n','CSV',True)
        self.assertEqual(r['added'],1)
        task=e.tasks(self.db,[2])['articles'][0]
        self.assertNotIn('locations',task['known'])
        self.assertNotIn('serial_number',task['known'])
        row=dict(item_id=2,identity=task['identity'],data={'model':'A'},source='Test',confidence='hoch')
        p=e.review(self.db,[row])
        with self.assertRaises(ValueError),self.db:e.review(self.db,[row],True,p['approval'],False)
        with self.assertRaises(ValueError):e.review(self.db,[row,row])
        self.db.execute("UPDATE items SET model='B' WHERE id=2");self.db.commit()
        with self.assertRaises(ValueError),self.db:e.review(self.db,[row],True,p['approval'],True)
        self.assertEqual(so.quantity(self.db,2,2),3)

if __name__=='__main__':unittest.main()
