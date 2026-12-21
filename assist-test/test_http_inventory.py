"""Integration smoke test against the actual ingress handler (temporary SQLite)."""
import json
import uuid
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"werkstattdb/app"))

class HttpInventory(unittest.TestCase):
    def test_api_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            old=os.environ.get("WERKSTATTDB_DATA")
            os.environ["WERKSTATTDB_DATA"]=tmp
            try:
                import server
                server.DATA=Path(tmp);server.DB_PATH=Path(tmp)/"test.db"
                server.STATIC=Path(__file__).resolve().parents[1]/"werkstattdb/app/static"
                server.init_db();server.init_db() # idempotent migration
                trusted_ingress=False
                class TestHandler(server.Handler):
                    def setup(self):
                        super().setup()
                        if trusted_ingress:self.client_address=("172.30.32.2",self.client_address[1])
                http=server.ThreadingHTTPServer(("127.0.0.1",0),TestHandler)
                thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
                def call(path,data=None,method=None):
                    req=Request("http://127.0.0.1:"+str(http.server_port)+"/"+path,
                                json.dumps(data).encode() if data is not None else None,
                                {"Content-Type":"application/json"},method=method)
                    try:
                        with urlopen(req,timeout=10) as res:return res.status,json.load(res)
                    except HTTPError as e:return e.code,json.load(e)
                try:
                    code,c=call("api/locations",{"name":"Schrank 5","nfc_uid":"tag5"});self.assertEqual(code,201)
                    code,k=call("api/locations",{"name":"Kiste 3","parent_id":c["id"]});self.assertEqual(code,201)
                    code,item=call("api/items",{"name":"Schrauben M8 x 30","min_stock":30,"properties":{"Oberfläche":"verzinkt"},"aliases":"Schraube","item_type":"Verbrauchsmaterial"});self.assertEqual(code,201)
                    iid,lid=item["id"],k["id"]
                    self.assertEqual(call("api/stock",{"item_id":iid,"location_id":lid,"delta":12})[0],201)
                    self.assertEqual(call("api/locations/"+str(c["id"]))[1]["items"][0]["quantity"],12)
                    self.assertEqual(call("api/locations/resolve?token=tag5")[1]["items"][0]["full_path"],"Schrank 5 › Kiste 3")
                    # Regression: the versioned print script must actually be served.
                    base_url="http://127.0.0.1:"+str(http.server_port)+"/"
                    with urlopen(base_url+"index.html") as res:
                        html=res.read().decode()
                    import re
                    print_asset=re.search(r'src="\./(qr-print\.js\?v=\d+)"',html).group(1)
                    with urlopen(base_url+print_asset) as res:
                        self.assertEqual(res.status,200)
                        self.assertEqual(res.headers.get_content_type(),"application/javascript")
                        self.assertIn(b"function printLocationLabels",res.read())
                    with urlopen(base_url+"sw.js") as res:
                        shell=res.read().decode()
                    self.assertIn(print_asset,shell)
                    # Ensure every main HTML script is served as JavaScript and
                    # is in the matching PWA shell, including versioned assets.
                    for asset in re.findall(r'<script[^>]+src="\./([^"]+)"',html):
                        with self.subTest(asset=asset):
                            with urlopen(base_url+asset) as res:
                                self.assertEqual(res.status,200)
                                self.assertEqual(res.headers.get_content_type(),"application/javascript")
                            self.assertIn('"./'+asset+'"',shell)
                    with urlopen(base_url+"api/locations/"+str(lid)+"/qr.svg") as res:
                        self.assertEqual(res.headers.get_content_type(),"image/svg+xml")
                        self.assertIn(b"<svg",res.read())
                    self.assertEqual(call("api/search?q=M8")[1][0]["stock"],12)
                    self.assertEqual(call("api/stock/shopping")[1][0]["reorder"],18)
                    code,r=call("api/stock/correct",{"item_id":iid,"location_id":lid,"quantity":10,"expected":12,"confirmed":True});self.assertEqual(code,200)
                    self.assertEqual(call("api/stock/undo-preview?id="+r["operation_id"])[1][0]["before"],12)
                    self.assertEqual(call("api/stock/undo",{"operation_id":r["operation_id"],"confirmed":True})[0],200)
                    self.assertEqual(call("api/items/"+str(iid))[1]["locations"][0]["quantity"],12)
                    self.assertEqual(call("api/stock/undo",{"operation_id":r["operation_id"],"confirmed":True})[0],400)
                    self.assertEqual(call("api/stock/transfer",{"item_id":iid,"from_location_id":lid,"to_location_id":c["id"],"quantity":2})[0],201)
                    op=call("api/stock")[1][0]["operation_id"]
                    self.assertEqual(len(call("api/stock/undo-preview?id="+op)[1]),2)
                    self.assertEqual(call("api/stock/undo",{"operation_id":op,"confirmed":True})[0],200)
                    self.assertEqual(call("api/items/merge-preview",{"source_id":iid,"target_id":iid+1})[0],403)
                    self.assertEqual(call("api/projects/create",{"name":"Test","confirmed":True})[0],200)
                    self.assertEqual(call("api/projects/material",{"project_id":1,"item_id":iid,"required":5,"unit_cost":2,"confirmed":True})[0],200)
                    self.assertEqual(call("api/projects/reserve",{"material_id":1,"location_id":lid,"quantity":5,"confirmed":True})[0],200)
                    self.assertEqual(call("api/stock",{"item_id":iid,"location_id":lid,"delta":-8})[0],400)
                    self.assertEqual(call("api/projects/consume",{"material_id":1,"location_id":lid,"quantity":2,"confirmed":True})[0],200)
                    self.assertEqual(call("api/projects")[1][0]["materials"][0]["used"],2)
                    self.assertEqual(call("api/ha/status")[1]["projects_open"],1)
                    self.assertEqual(call("api/photo/visual",{"output":{"name":"Schraube"}})[0],403)
                    self.assertEqual(call("api/tools")[0],200)
                    self.assertEqual(call("api/admin/backups")[0],403)
                    self.assertEqual(call("api/smart/query",{"text":"Schraube"})[0],403)
                    self.assertEqual(call("api/enrichment/status")[0],403)
                    with urlopen("http://127.0.0.1:"+str(http.server_port)+"/smart.js") as r:self.assertIn(b"smartRun",r.read())
                    self.assertEqual(call("api/admin/snapshot",{"confirmed":True})[0],403)
                    self.assertEqual(call("api/warehouse")[0],200)
                    change={"kind":"transfer","location_id":lid,"target_id":c["id"],"rows":[{"item_id":iid,"quantity":2}]}
                    code,preview=call("api/warehouse/preview",change);self.assertEqual(code,200)
                    self.assertEqual(call("api/warehouse/commit",dict(change,confirmed=True,approval=preview["approval"]))[0],200)
                    self.assertEqual(call("api/warehouse/commit",dict(change,confirmed=True,approval=preview["approval"]))[0],400)
                    code,supplier=call("api/suppliers",{"name":"Testlieferant"});self.assertEqual(code,201)
                    self.assertEqual(call("api/purchasing/offer",{"confirmed":True,"item_id":iid,"supplier_id":supplier["id"],"pack_qty":10,"pack_price":20})[0],200)
                    offer=call("api/purchasing")[1]["offers"][0]["id"]
                    code,order=call("api/purchasing/order",{"confirmed":True,"supplier_id":supplier["id"],"reference":"TEST-123"});self.assertEqual(code,200)
                    self.assertEqual(call("api/purchasing/line",{"confirmed":True,"order_id":order["id"],"offer_id":offer,"packages":2})[0],200)
                    self.assertEqual(call("api/purchasing/status",{"confirmed":True,"order_id":order["id"],"status":"Bestellt"})[0],200)
                    line=call("api/purchasing")[1]["orders"][0]["lines"][0]["id"]
                    self.assertTrue(call("api/purchasing/receipt-preview",{"text":"TEST-123"})[1]["lines"])
                    receipt={"confirmed":True,"line_id":line,"location_id":lid,"quantity":5,"expected_received":0}
                    self.assertEqual(call("api/purchasing/receive",receipt)[0],200)
                    self.assertEqual(call("api/purchasing/receive",receipt)[0],400)
                    self.assertEqual(call("api/statistics?days=90")[1]["purchase_cost"],10)

                    self.assertEqual(call("api/sync/export")[0],403)
                    self.assertEqual(call("api/prices/preview",{"data":{}})[0],403)
                    self.assertEqual(call("api/sync/preview",{"changes":{}})[0],403)
                    trusted_ingress=True
                    code,snap=call("api/sync/export");self.assertEqual(code,200)
                    ik=snap["articles"][0]["item_key"];lk=next(x["location_key"] for x in snap["locations"] if x["name"]=="Kiste 3")
                    pair=next(x for x in snap["stocks"] if x["item_key"]==ik and x["location_key"]==lk)
                    changes={"format":"werkstattdb-changes-v1","dataset_id":snap["dataset_id"],"batch_id":str(uuid.uuid4()),"events":[{"kind":"stock","event_id":str(uuid.uuid4()),"item_key":ik,"location_key":lk,"expected_quantity":pair["quantity"],"expected_revision":pair["revision"],"delta":1,"unit":"Stück"}]}
                    code,preview=call("api/sync/preview",{"changes":changes});self.assertEqual(code,200)
                    self.assertEqual(call("api/sync/commit",{"changes":changes,"approval":preview["approval"],"confirmed":True})[0],200)
                    self.assertEqual(call("api/sync/preview",{"changes":changes})[0],400)
                    self.assertEqual(call("api/sync/history")[1][0]["event_count"],1)
                    prices={"format":"werkstattdb-preise-v1","import_id":str(uuid.uuid4()),"artikel":[{"name":"Schrauben M8 x 30","einheit":"Stück","item_key":ik,"einkaufspreis":1.5,"lieferant":"Altbestand","kaufdatum":"2020-01-01"}]}
                    code,preview=call("api/prices/preview",{"data":prices});self.assertEqual(code,200)
                    self.assertEqual(call("api/prices/commit",{"data":prices,"approval":preview["approval"],"confirmed":True})[0],200)
                    self.assertEqual(call("api/prices/preview",{"data":prices})[0],400)
                    self.assertEqual(call("api/items/"+str(iid))[1]["prices"][0]["pack_price"],1.5)
                    self.assertEqual(call("api/statistics?days=90")[1]["purchase_cost"],10)
                    trusted_ingress=False
                    with urlopen("http://127.0.0.1:"+str(http.server_port)+"/sync.js") as r:self.assertIn(b"sync-preview",r.read())
                    with urlopen("http://127.0.0.1:"+str(http.server_port)+"/management.js") as r:
                        self.assertIn(b"refreshManagement",r.read())
                finally:
                    http.shutdown();http.server_close();thread.join()
            finally:
                if old is None: os.environ.pop("WERKSTATTDB_DATA",None)
                else: os.environ["WERKSTATTDB_DATA"]=old

if __name__=="__main__":unittest.main()
