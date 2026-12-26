"""Property permissions, assignments and independently counted storage."""
import unittest
from unittest.mock import patch

import test_branches


class PropertyTests(unittest.TestCase):
    setUp = test_branches.BranchTests.setUp
    request = test_branches.BranchTests.request
    login = test_branches.BranchTests.login
    create = test_branches.BranchTests.create
    rule = test_branches.BranchTests.rule
    path_api = "/api/properties"
    stock = path_api+"/stockpiles"

    def place(self,kind="lot",cookie=None,status=200,**fields):
        return self.request(self.path_api,cookie or self.host,
                            dict(action="save",kind=kind,name="Cottage")|fields,status)

    def directory(self,who):
        return {p["id"]:p for p in self.request(self.path_api,who)["properties"]}

    def count(self,key,units,who=None,status=200,tau=7,complete=True,**extra):
        return self.request(self.stock,who or self.host,dict(property=key,action="saveCount",tau=tau,
            complete=complete,containers=[{"name":"Box","items":[{"resource":"Clay","quantity":units}]}])|extra,status)

    def branch(self,name="South"):
        return self.request("/api/stockpiles",self.host,dict(entity="Oak",kind="business",
                action="createBranch",name=name))["branch"]

    def test_residence_and_assignments_are_private(self):
        self.create()
        sid=self.request("/api/seedlings",self.user,dict(profile={"name":"Robin","cultivator":"Fern"}))["id"]
        lot=self.place(cookie=self.user,seedling=sid,cultivator="Fern",society="Vale")["id"]
        building=self.place("building",self.user,lot=lot,seedling=sid,cultivator="Fern")["id"]
        self.assertEqual(self.directory(self.host),{})
        self.place("building",lot=lot,status=404)
        self.place(seedling=sid,status=400)
        self.count(building,5,self.user)
        self.count(building,9,status=404)
        for url in (self.stock+"?property=",self.stock+"/count?tau=7&property="):
            self.request(url+str(building),self.host,status=404)
        self.request(self.stock+"/scan?property="+str(lot),self.host,b"x",404)
        self.request("/api/cultivators",self.user,dict(previous="Fern",name="Leaf"))
        result=self.directory(self.user)
        self.assertEqual(result[building]["cultivator"],"Leaf")
        self.assertEqual(result[lot]["assigned"],"Robin")
        self.assertEqual(result[lot]["society"],"Vale")
        self.request(self.path_api,self.user,dict(id=lot,revision=result[lot]["revision"],
                     action="delete",confirm="Cottage"),400)
        self.request("/api/seedlings/delete",self.user,{"id":sid})
        self.assertIsNone(self.directory(self.user)[building]["seedling"])
        self.request(self.path_api,status=401)
        self.request("/demo"+self.path_api,status=403)

    def test_independent_counts_and_permissions(self):
        self.create()
        branch=self.branch()
        lot=self.place(usage="Business",branches=[branch])["id"]
        house=self.place("building",lot=lot)["id"]
        other=self.place("building",lot=lot,name="Depot")["id"]
        self.place(usage="Business",branches=[branch],status=400)
        self.assertEqual(self.directory(self.user),{})
        self.count(house,2)
        self.count(lot,20)
        self.count(other,29)
        self.count(house,10,tau=8,complete=False)
        self.rule("role:citizen","business",{"reports.view":"allow"})
        self.assertEqual(set(self.directory(self.user)),{lot,house,other})
        def read(key):
            return self.request(self.stock+"?property="+str(key),self.user)
        for key,qty in ((house,2),(lot,20),(other,29)):
            result=read(key)
            self.assertEqual(result["items"][0]["quantity"],qty)
            self.assertFalse(result["editable"])
            self.assertEqual(len(result["counts"]),1)
        self.request(self.stock+"/count?tau=8&property="+str(house),self.user,status=404)
        self.count(house,4,self.user,403,tau=9)
        self.request(self.stock+"/scan?property="+str(lot),self.user,b"x",403)
        self.place("building",self.user,403,lot=lot)
        self.rule("role:citizen","business",{"reports.view":"allow","business.stockpiles":"allow"})
        self.count(house,4,self.user,tau=9)
        self.count(house,4,self.user,409,tau=9)
        self.assertEqual(len(read(house)["counts"]),3)
        self.request(self.stock,self.user,dict(property=house,action="save",resource="Clay",minimum=5,target=11))
        self.assertEqual(read(house)["items"][0]["replenish"],7)
        self.assertIsNone(read(lot)["items"][0]["goal"])
        self.assertEqual(self.request("/api/stockpiles?entity=Oak&kind=business",self.host)["combined"],{})
        with patch("ssm_stock_scan.scan",return_value={"items":[]}) as scan:
            self.request(self.stock+"/scan?property="+str(lot),self.user,b"x")
            scan.assert_called_once()
        self.rule("role:citizen","business",{"reports.view":"deny"})
        self.request(self.stock+"?property="+str(lot),self.user,status=404)

    def test_revision_and_deletion(self):
        self.create()
        lot=self.place()["id"]
        building=self.place("building",lot=lot)["id"]
        record=self.directory(self.host)[building]
        self.count(building,12)
        self.place("building",status=409,id=building,revision=record["revision"],lot=lot)
        for key in (building,lot):
            remove=dict(id=key,action="delete",revision=self.directory(self.host)[key]["revision"])
            self.request(self.path_api,self.host,remove,400)
            self.request(self.path_api,self.host,remove|{"confirm":"Cottage"})
        self.assertFalse(self.directory(self.host))
        self.request(self.stock+"?property="+str(building),self.host,status=404)

    def test_branch_removal_preserves_counts_and_returns_storage_to_owners(self):
        self.create()
        a,b=self.branch(),self.branch("North")
        lot=self.place(usage="Business",branches=[a])["id"]
        self.rule("role:citizen","business",{"reports.view":"allow","business.stockpiles":"allow"})
        building=self.place("building",self.user,lot=lot)["id"]
        self.count(building,17,self.user)
        revision=self.directory(self.host)[lot]["revision"]
        self.place(status=400,id=lot,revision=revision)
        self.place(id=lot,revision=revision,usage="Business",branches=[a,b])
        for key in (a,b):
            branch=next(row for row in self.request("/api/stockpiles?entity=Oak&kind=business",
                        self.host)["branches"] if row["id"]==key)
            self.request("/api/stockpiles",self.host,dict(entity="Oak",kind="business",action="deleteBranch",
                         branch=key,revision=branch["revision"],confirm=branch["name"]))
            if key==a:
                self.assertEqual(self.directory(self.user)[building]["branches"],[b])
        self.assertNotIn(building,self.directory(self.host))
        self.assertNotIn(lot,self.directory(self.user))
        self.assertIsNone(self.directory(self.user)[building]["lot"])
        self.assertEqual(self.request(self.stock+"?property="+str(building),self.user)["items"][0]["quantity"],17)
