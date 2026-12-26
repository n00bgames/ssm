"""End-to-end project checks using disposable accounts and reconciled test stock."""
from contextlib import closing
import json
import unittest

from seed_analytics import connect
import test_stockpiles


class Projects(unittest.TestCase):
    request = test_stockpiles.StockpileTests.request
    login = test_stockpiles.StockpileTests.login
    create = test_stockpiles.StockpileTests.create
    rule = test_stockpiles.StockpileTests.rule
    inventory = test_stockpiles.StockpileTests.inventory
    deletion = test_stockpiles.StockpileTests.deletion
    api = "/api/projects"

    def setUp(self):
        test_stockpiles.StockpileTests.setUp(self)
        self.create()
        self.inventory()
        self.order = dict(entity="Oak", title="Bakery", product="Bread", units=10,
                          action="create", tasks=[dict(title="Bake", units=10, owner=123, delivered=True)],
                          holds={"Grain": 45}, snapshot=self.board()["stock"]["snapshot"])

    def board(self, cookie=None):
        return self.request(self.api+"?entity=Oak", cookie or self.host)

    def action(self, action, **kwargs):
        p = self.board()["projects"][0]
        return dict(entity="Oak", id=p["id"], revision=p["revision"], action=action, **kwargs)

    def test_access(self):
        self.request(self.api, status=401)
        self.request("/demo"+self.api, status=403)
        self.request("/demo"+self.api, body=self.order, status=403)
        self.assertEqual(self.request(self.api, self.user), [])
        self.request(self.api+"?entity=Oak", self.user, status=403)
        self.request(self.api, self.user, self.order, 403)
        for role in ("guest", "leader", "citizen"):
            self.rule("role:"+role, "society", {"reports.view": "allow"})
        for role in ("guest", "leader"):
            self.request("/api/admin/accounts", self.host, self.member | dict(username=role,email="",role=role))
        guest, leader = self.login("guest"), self.login("leader")
        self.assertFalse(self.board(guest)["participate"])
        self.request(self.api, self.user, self.order, 403)
        self.request(self.api, leader, self.order)
        self.request(self.api, guest, self.action("claim", index=0, name="Bee"), 403)
        self.request(self.api, self.user, self.action("cancel"), 403)
        self.request(self.api, self.host, self.action("cancel") | {"entity":"Other"}, 403)
        self.rule("role:guest", "society", {"reports.view":"allow", "society.projects":"allow"})
        self.assertFalse(self.board(guest)["manage"])
        self.rule("role:citizen", "society", {"reports.view":"allow", "society.projects":"allow"})
        self.assertTrue(self.board(self.user)["manage"])
        self.rule("role:leader", "society", {"reports.view":"allow", "society.projects":"deny"})
        self.assertFalse(self.board(leader)["manage"])
        self.rule("role:leader","society",{"reports.view":"deny"})
        self.request(self.api, leader, self.action("cancel"), 403)

    def test_concurrent_claims_and_delivery(self):
        self.rule("role:citizen","society",{"reports.view":"allow"})
        self.request(self.api, self.host, self.order)
        with closing(connect(self.path)) as db, db:
            db.execute("INSERT INTO seedlings(owner,profile) VALUES(?,?)",
                       (self.uid,json.dumps(dict(name="Willow",cultivator="Private",skills=[]))))
        claim = self.action("claim", index=0, name="Willow")
        self.request(self.api, self.host, claim, 400)
        self.request(self.api, self.user, claim)
        self.request(self.api, self.user, claim, 409)
        task = self.board()["projects"][0]["tasks"][0]
        self.assertEqual(task, dict(title="Bake", units=10, mine=False, volunteer="Willow"))
        self.assertTrue(self.board(self.user)["projects"][0]["tasks"][0]["mine"])
        self.request(self.api, self.host, self.action("complete"), 400)
        self.request(self.api, self.user, self.action("release",index=0))
        self.request(self.api, self.user, self.action("claim",index=0,name="Willow"))
        self.request(self.api, self.user, self.action("deliver",index=0))
        self.request(self.api, self.user, self.action("undo",index=0))
        self.request(self.api, self.user, self.action("deliver",index=0))
        self.request(self.api, self.host, self.action("complete"))
        self.assertEqual(self.board()["projects"][0]["holds"], {})
        self.request(self.api, self.user, self.action("undo",index=0),409)

    def test_reservations_and_reconciliation(self):
        for bad in (False, -1, 0, 2.2):
            self.request(self.api, self.host, self.order | dict(units=bad), 400)
        self.request(self.api, self.host, self.order)
        self.request(self.api, self.host, self.order, 409)
        grain = next(i for i in self.board()["stock"]["items"] if i["resource"]=="Grain")
        self.assertEqual((grain["quantity"],grain["reserved"]), (60,45))
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE raw_resources SET count=32 WHERE resource='Grain' AND sim_hour=2400")
        b = self.board()
        self.assertNotEqual(b["stock"]["snapshot"], b["projects"][0]["snapshot"])
        self.assertFalse(b["projects"][0]["tasks"][0].get("delivered"))
        self.request(self.api, self.host, self.order | dict(holds={}), 409)
        self.request(self.api, self.host, self.action("review",snapshot=b["stock"]["snapshot"],holds={"Grain":32}))
        self.request(self.api, self.host, self.action("cancel"))
        self.assertTrue(all(i["reserved"] == 0 for i in self.board()["stock"]["items"]))

    def test_manual_and_delete(self):
        old = self.deletion(dict(action="entity",entity="Oak",kind="society"))
        self.request(self.api, self.host, self.order | dict(holds={}))
        self.request("/api/admin/delete", self.host, old, 409)
        self.request("/api/admin/delete", self.host, self.deletion(dict(action="entity",entity="Oak",kind="business")))
        self.assertEqual(len(self.board()["projects"]),1)
        self.request("/api/admin/delete", self.host, self.deletion(dict(action="entity",entity="Oak",kind="society")))
        with closing(connect(self.path)) as db:
            self.assertFalse(db.execute("SELECT 1 FROM society_projects").fetchone())
