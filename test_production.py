"""Synthetic branch reports, OCR geometry and draft privacy."""
import unittest
from unittest.mock import patch
from PIL import Image

import ssm_overview
import ssm_stock_scan
import test_branches


class ProductionTests(unittest.TestCase):
    request = test_branches.BranchTests.request
    login = test_branches.BranchTests.login
    create = test_branches.BranchTests.create
    rule = test_branches.BranchTests.rule
    post = test_branches.BranchTests.post
    report = test_branches.BranchTests.report
    scope = test_branches.BranchTests.scope
    endpoint = test_branches.BranchTests.endpoint
    query = test_branches.BranchTests.query
    url = "/api/production"

    def setUp(self):
        test_branches.BranchTests.setUp(self)
        self.create()
        self.key = self.post("createBranch",name="North")["branch"]
        self.payload = self.scope | dict(action="save",tau=90,branch=self.key,complete=False,
            total=12,produced=[dict(resource="Tea",quantity=12)],used=[dict(resource="Leaf",quantity=18)],
            preview=ssm_stock_scan.preview(Image.new("RGB",(12,12))))
        self.listing = self.url+self.query+"&branch="+str(self.key)
        self.one = self.listing+"&tau=90"

    def test_review_permissions_and_cleanup(self):
        self.request(self.url+self.query,status=401)
        self.request(self.url+self.query,self.user,status=403)
        self.request("/demo"+self.url+self.query,self.host,status=403)
        self.rule("role:citizen","business",{"reports.view":"allow"})
        self.request(self.url,self.user,self.payload,403)
        self.request("/api/stockpiles/scan"+self.query+"&mode=production",self.user,b"x",403)
        saved = self.request(self.url,self.host,self.payload)
        self.assertEqual(self.request(self.listing,self.user)["history"],[])
        self.request(self.one,self.user,status=404)
        self.assertTrue(self.request(self.one,self.host)["preview"])
        self.rule("role:citizen","business",{"reports.view":"allow","business.stockpiles":"allow"})
        finished = self.payload | saved | dict(complete=True)
        self.request(self.url,self.user,finished|dict(total=11),400)
        self.request(self.url,self.user,finished|dict(used=[dict(resource="Leaf",quantity=False)]),400)
        self.request(self.url,self.user,finished|dict(used=self.payload["used"]*2),400)
        updated = self.request(self.url,self.user,finished)
        self.request(self.url,self.user,finished,409)
        self.request(self.url,self.host,self.payload|updated,400)
        self.rule("role:citizen","business",{"reports.view":"allow","business.stockpiles":"deny"})
        self.assertIsNone(self.request(self.one,self.user)["preview"])
        self.assertEqual(self.request(self.one,self.user)["total"],12)
        self.request(self.url,self.user,self.payload|updated|dict(action="delete"),403)
        self.request(self.url,self.host,self.payload|updated|dict(action="delete"))
        self.request(self.one,self.host,status=404)

    def test_separate_windows_and_branches(self):
        for day in (90,91):
            self.request(self.url,self.host,self.payload|dict(complete=True,tau=day))
        self.assertEqual([r["total"] for r in self.request(self.listing,self.host)["history"]],[12,12])
        self.assertEqual([r["tau"] for r in self.request(self.listing+"&start=2184",self.host)["history"]],[91])
        self.assertFalse(self.report()["combined"])
        other=self.post("createBranch",name="South")["branch"]
        self.request(self.listing.replace("branch="+str(self.key),"branch="+str(other))+"&tau=90",self.host,status=404)
        self.request("/api/admin/owners",self.host,{"entity":"Other","owner":self.uid})
        self.request(self.url,self.host,self.payload|dict(entity="Other"),404)
        north=next(b for b in self.report()["branches"] if b["id"]==self.key)
        self.post("deleteBranch",branch=self.key,revision=north["revision"],confirm="North")
        self.request(self.one,self.host,status=404)

    def test_inventory_mode_and_decimal_load(self):
        scan=self.endpoint+"/scan"+self.query+"&mode=inventory"
        with patch("ssm_stock_scan.scan",return_value={"containers":[]}) as scanner:
            self.request(scan,self.host,b"image")
            self.assertEqual(scanner.call_args.args[-1],"inventory")
        data=dict(branch=self.key,tau=22,containers=[dict(name="Box",items=[dict(resource="Tea",quantity=3)],
                  reported=20,load=2.5,capacity=12)])
        saved=self.post("saveCount",**data,complete=False)
        path=self.endpoint+"/count"+self.query+f"&branch={self.key}&tau=22"
        self.assertEqual(self.request(path,self.host)["containers"][0]["reported"],20)
        self.post("saveCount",**data,complete=True,revision=saved["revision"])
        self.assertNotIn("reported",self.request(path,self.host)["containers"][0])
        self.assertEqual(self.report()["combined"],{"Tea":3})


class PanelTests(unittest.TestCase):
    def test_clock_requires_one_complete_avesta_date(self):
        def clock(x,day,year):
            return [(x,30,72,18,"Avesta"),(x-34,139,32,14,"Tau"),(x+3,139,19,14,str(day)),
                    (x+27,140,3,2,"·"),(x+37,139,37,14,"Year"),(x+80,139,30,14,str(year))]
        valid=clock(80,12,164)
        self.assertEqual(ssm_overview.avesta_clock(valid),dict(year=164,tau=12))
        self.assertIsNone(ssm_overview.avesta_clock(valid[1:]))
        self.assertIsNone(ssm_overview.avesta_clock(valid[:-1]))
        self.assertIsNone(ssm_overview.avesta_clock(valid+clock(640,13,164)))
        for day,year in [(0,1),(25,1),(1,99999999),("I2",1)]:
            self.assertIsNone(ssm_overview.avesta_clock(clock(80,day,year)))

    def test_full_screen_excludes_footer_and_surrounding_panels(self):
        tokens=[(410,200,44,10,"Produced"),(610,200,25,10,"Used"),
                (410,214,16,7,"Last"),(430,214,5,7,"7"),(439,214,18,7,"taus"),
                (730,154,16,16,"12"),(426,240,32,8,"Tea"),(562,240,12,8,"12"),
                (626,241,16,8,"Leaf"),(762,241,6,8,"9"),
                (425,380,80,8,"Chat"),(765,380,14,8,"45"),
                (80,70,72,18,"Avesta"),(45,179,32,14,"Tau"),(83,179,19,14,"24"),
                (105,180,3,2,"-"),(115,179,37,14,"Year"),(157,179,30,14,"100")]
        result=ssm_overview.production(tokens,Image.new("RGB",(1000,600)),lambda im:im.size)
        self.assertEqual(result["clock"],dict(year=100,tau=24))
        self.assertEqual(result["produced"],[dict(resource="Tea",quantity=12)])
        self.assertEqual(result["used"],[dict(resource="Leaf",quantity=9)])
        self.assertEqual(result["preview"],(395,129))

    def test_columns_and_split_total(self):
        tokens=[(10,100,44,10,"Produced"),(210,100,25,10,"Used"),
                (10,114,16,7,"Last"),(30,114,5,7,"7"),(39,114,18,7,"taus"),
                (330,54,9,16,"1"),(340,54,9,16,"2"),
                (26,140,30,8,"Tea"),(60,140,32,8,"(250ml)"),(162,140,12,8,"12"),
                (226,141,42,9,"Leaf"),(370,141,6,8,"9")]
        report=ssm_overview.production(tokens)
        self.assertEqual(report,dict(total=12,produced=[dict(resource="Tea (250ml)",quantity=12)],
                                     used=[dict(resource="Leaf",quantity=9)]))
        with self.assertRaises(ValueError):
            ssm_overview.production(tokens[:2])

    def test_same_titles_and_clipped_row(self):
        tokens=[(10,23,27,8,"Total"),(39,23,45,8,"Volume:")]
        for y in [90,240]:
            tokens.extend([(10,y-20,34,10,"Shelf"),(10,y,45,10,"Volume:"),(60,y,32,10,"3/50")])
        stacks=[dict(box=[40,y,60,y+18]) for y in [45,140,300]]
        result=ssm_overview.inventory(Image.new("RGB",(320,360)),tokens,stacks,lambda im:"preview")
        self.assertEqual(result["skipped"],1)
        self.assertEqual([(c["name"],c["load"],len(c["items"])) for c in result["containers"]],
                         [("Shelf",3,1),("Shelf",3,1)])
