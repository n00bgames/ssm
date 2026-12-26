"""Branch stock controls with fictional supplies and disposable accounts."""
import io
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
import test_access


class BranchTests(unittest.TestCase):
    setUp = test_access.AccessTests.setUp
    request = test_access.AccessTests.request
    login = test_access.AccessTests.login
    create = test_access.AccessTests.create
    rule = test_access.AccessTests.rule
    deletion = test_access.AccessTests.deletion
    endpoint = "/api/stockpiles"
    scope = {"entity":"Oak","kind":"business"}
    query = "?entity=Oak&kind=business"

    def post(self, action, status=200, cookie=None, **fields):
        return self.request(self.endpoint, cookie or self.host, self.scope | {"action":action} | fields, status)

    def report(self, extra="", cookie=None):
        return self.request(self.endpoint+self.query+extra, cookie or self.host)

    @staticmethod
    def containers(units):
        return [{"name":"Shelf A","items":[{"resource":"Tea","quantity":units}]},
                {"name":"Shelf B","items":[{"resource":"Tea","quantity":7}]}]

    def test_planner_uses_one_finished_branch_and_checks_access(self):
        self.create()
        directory = self.endpoint+"/planning"
        query = directory+self.query
        a = self.post("createBranch", name="Harbor")["branch"]
        b = self.post("createBranch", name="Hill")["branch"]
        self.post("saveCount", branch=a, tau=98, containers=self.containers(3), complete=True)
        self.post("saveCount", branch=a, tau=100, containers=self.containers(80), complete=False)
        self.post("saveCount", branch=b, tau=100, containers=self.containers(13), complete=True)
        self.assertEqual(self.request(directory, self.user), [])
        self.request(query+f"&branch={a}", self.user, status=403)
        self.rule("role:citizen", "business", {"reports.view":"allow"})
        self.assertEqual([r["branch"] for r in self.request(directory, self.user)], [a, b])
        self.request(query, self.user, status=400)
        self.request(query+"&branch=9999", self.user, status=404)
        first = self.request(query+f"&branch={a}", self.user)
        self.assertEqual(first["items"], [dict(resource="Tea", quantity=10, minimum=0)])
        self.assertEqual(first["latest"], 98*24)
        self.assertTrue(first["stale"])
        self.assertNotIn("combined", first)
        self.assertNotIn("counts", first)
        self.assertEqual(self.request(query+f"&branch={b}", self.user)["items"][0]["quantity"], 20)
        self.request("/api/admin/owners",self.host,{"entity":"Other","owner":self.uid})
        other = self.post("createBranch",entity="Other",name="Hill")["branch"]
        self.request(query+f"&branch={other}",self.host,status=404)
        empty = self.request(directory+f"?kind=business&entity=Other&branch={other}",self.host)
        self.assertIsNone(empty["latest"])
        self.assertEqual(empty["items"], [])

    def test_scoped_totals_and_revisions(self):
        self.create()
        a = self.post("createBranch", name="Harbor")["branch"]
        b = self.post("createBranch", name="Hill")["branch"]
        self.post("createBranch", name="harbor", status=400)
        self.post("saveCount",branch=a,tau=100,containers=self.containers(8),complete=False)
        self.assertFalse(self.report()["items"])
        count_path = self.endpoint+"/count"+self.query+f"&branch={a}&tau=100"
        draft = self.request(count_path,self.host)
        self.assertFalse(draft["complete"])
        self.post("saveCount",branch=a,tau=100,containers=self.containers(8),complete=True,status=409)
        self.post("saveCount",branch=a,tau=100,containers=self.containers(8),complete=True,revision=draft["revision"])
        self.post("saveCount",branch=b,tau=100,containers=self.containers(3),complete=True)
        self.post("saveCount",branch=a,tau=99,containers=self.containers(9),complete=True)
        self.post("save",branch=a,resource="Tea",minimum=20,target=50)
        report = self.report()
        self.assertEqual(report["combined"],{"Tea":25})
        self.assertEqual(report["items"][0]["replenish"],35)
        self.assertIsNone(self.report("&branch="+str(b))["items"][0]["goal"])
        self.assertEqual(self.report("&end=2399")["combined"],{"Tea":16})
        self.assertFalse(self.request(self.endpoint+"?entity=Oak&kind=society",self.host)["items"])
        self.post("deleteCount",branch=a,tau=100,revision=draft["revision"],status=409)
        self.post("deleteCount",branch=a,tau=100,revision=self.request(count_path,self.host)["revision"])
        self.assertEqual(self.report()["combined"],{"Tea":26})
        old = self.deletion(self.scope | {"action":"entity"})
        self.post("deleteBranch",branch=b,revision=report["branches"][1]["revision"],confirm="Hill")
        self.request("/api/admin/delete",self.host,old,409)
        self.assertEqual(self.report()["combined"],{"Tea":16})
        self.request("/api/admin/delete",self.host,self.deletion(self.scope | {"action":"entity"}))
        self.request(count_path,self.host,status=404)

    def test_permissions(self):
        self.create()
        self.request(self.endpoint+self.query,status=401)
        self.request(self.endpoint+self.query,self.user,status=403)
        self.rule("role:citizen","business",{"business.stockpiles":"allow"})
        self.post("createBranch",cookie=self.user,name="West",status=403)
        self.rule("role:citizen","business",{"reports.view":"allow"})
        key = self.post("createBranch",cookie=self.user,name="West")["branch"]
        self.post("saveCount",branch=key,tau=100,containers=self.containers(1),complete=False,cookie=self.user)
        self.post("deleteBranch",branch=key,confirm="West",cookie=self.user,status=403)
        self.rule("user:"+str(self.uid),"business",{"business.stockpiles":"deny"})
        self.assertFalse(self.report(cookie=self.user)["editable"])
        self.assertFalse(self.report(cookie=self.user)["counts"])
        self.request(self.endpoint+"/count"+self.query+f"&branch={key}&tau=100",self.user,status=403)
        self.request(self.endpoint+"/scan"+self.query,self.user,b"invalid",403)
        self.post("createBranch",cookie=self.user,name="Center",status=403)
        self.post("saveCount",branch=key,tau=99,containers=self.containers(-4),complete=True,status=400)
        self.post("saveCount",branch=key,tau=99,containers=self.containers(3)*2,complete=True,status=400)
        self.request("/api/admin/owners", self.host, {"entity":"Other","owner":self.uid})
        self.post("editBranch",branch=key,name="Center",entity="Other",status=404)
        self.request(self.endpoint+"?entity=Other&kind=business",self.user,status=403)
        self.post("createBranch",entity="Other",name="Studio")
        self.assertEqual(len(self.request(self.endpoint+"?entity=Other&kind=business",self.host)["branches"]),1)

    def test_demo_and_scan(self):
        self.create()
        demo="/demo/api/stockpiles?entity=Fern+%26+Field+Apothecary&kind=business"
        self.assertEqual(self.request(demo)["combined"]["Bandage"],90)
        self.request("/demo/api/stockpiles",self.host,self.scope,403)
        self.request("/demo/api/stockpiles/scan",self.host,b"invalid",403)
        url=self.endpoint+"/scan"+self.query
        self.request(url,self.host,b"invalid",400)
        img=Image.new("RGB",(230,150),"#404040")
        draw=ImageDraw.Draw(img)
        draw.rounded_rectangle((80,75,114,99),radius=4,fill="black")
        draw.rectangle((96,81,100,94),fill="white")
        buf=io.BytesIO()
        img.save(buf,"PNG")
        with patch("ssm_stock_scan.digits",return_value={0:1}):
            scan=self.request(url,self.host,buf.getvalue())
            self.assertEqual([(r["quantity"],r["matches"]) for r in scan["items"]],[(1,[])])
        self.assertEqual(self.report()["branches"],[])
        self.assertIsNone(scan["capacity"])
        key=self.post("createBranch",name="Harbor")["branch"]
        parts=[dict(name="East",load=40,capacity=50,previews=[scan["preview"]],
                    items=[dict(resource="",quantity=None,choices=["Tea","Water"])])]
        data=dict(branch=key,tau=240,containers=parts)
        saved=self.post("saveCount",complete=False,**data)
        link=self.endpoint+"/count"+self.query+f"&branch={key}&tau=240"
        self.assertEqual(self.request(link,self.host)["containers"],parts)
        self.assertEqual(self.report()["combined"],{})
        data["revision"]=saved["revision"]
        self.post("saveCount",complete=True,status=400,**data)
        parts[0]["items"][0].update(resource="Water",quantity=5)
        for load,capacity in [(51,50),(-1,50),(0,0),(False,1)]:
            parts[0].update(load=load,capacity=capacity)
            self.post("saveCount",complete=True,status=400,**data)
        parts[0].update(load=11,capacity=99)
        self.post("saveCount",complete=True,**data)
        self.assertEqual(self.request(link,self.host)["containers"],[
            dict(name="East",load=11,capacity=99,items=[dict(resource="Water",quantity=5)])])
        self.assertEqual(self.report()["combined"],{"Water":5})
