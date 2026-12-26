"""Inventory observations, permission boundaries and lifecycle using synthetic reports."""
from contextlib import closing
import unittest

from seed_analytics import connect
import ssm_stockpiles as stock
import test_access


class StockpileTests(unittest.TestCase):
    setUp = test_access.AccessTests.setUp
    request = test_access.AccessTests.request
    login = test_access.AccessTests.login
    create = test_access.AccessTests.create
    rule = test_access.AccessTests.rule
    deletion = test_access.AccessTests.deletion
    endpoint = "/api/stockpiles"
    path_api = endpoint + "?entity=Oak&kind=society"
    goal = dict(entity="Oak", kind="society", resource="Grain", action="save", minimum=70, target=150)

    def inventory(self):
        with closing(connect(self.path)) as db, db:
            key = db.execute("""INSERT INTO reports(entity,entity_kind,report_kind,filename,hash,start_hour,
                end_hour,end_day,archive) VALUES('Oak','society','statistics','stock.zip','stock',2256,
                2400,100,X'00')""").lastrowid
            rows = [(2256, "Grain", 120), (2280, "Grain", 110), (2304, "Grain", 100),
                    (2328, "Grain", 90), (2352, "Grain", 80), (2376, "Grain", 70),
                    (2400, "Grain", 60), (2399, "Water", 4), (2376, "Water", 15),
                    (2400, "Timber", 0), (2400, "Salt", 12)]
            db.executemany("INSERT INTO raw_resources VALUES(?,?,?,?,'stock',?,?)",
                           [(key, i, h, h//24, name, n) for i, (h, name, n) in enumerate(rows)])
            db.execute("INSERT INTO raw_resources VALUES(?,99,2390,99,'used','Grain',900)", (key,))
            return key

    def test_demo(self):
        path = "/demo/api/stockpiles?entity=Willow+Basin&kind=society"
        for window in (7, 30, 90):
            data = self.request(path + "&window=" + str(window))
            self.assertFalse(data["editable"])
            item = next(i for i in data["items"] if i["resource"] == "Cold Compress")
            self.assertEqual((len(item["history"]), item["replenish"], item["remaining"]), (window, 90, 15))
        self.request("/demo/api/stockpiles", body=self.goal, status=403)

    def test_planner_scopes_latest_only_and_demo(self):
        path = "/api/stockpiles/planning"
        query = path+"?entity=Oak&kind=society"
        self.create()
        self.inventory()
        self.request(path, status=401)
        self.assertEqual(self.request(path, self.user), [])
        self.request(query, self.user, status=403)
        self.rule("role:citizen", "society", {"reports.view": "allow"})
        self.request(self.endpoint, self.host, self.goal)
        self.assertEqual(self.request(path, self.user), [
            dict(entity="Oak", kind="society", branch=None, name=None)])
        data = self.request(query+"&end=2376", self.user)
        self.assertEqual(data["latest"], 2400)
        self.assertFalse(data["stale"])
        self.assertEqual({r["resource"]:(r["quantity"], r["minimum"]) for r in data["items"]},
                         {"Grain":(60,70), "Timber":(0,0), "Salt":(12,0)})
        self.request(query+"&branch=1", self.host, status=400)
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE reports SET end_hour=2448 WHERE entity_kind='society'")
        self.assertTrue(self.request(query, self.user)["stale"])
        self.rule("user:"+str(self.uid), "society", {"reports.view": "deny"})
        self.request(query, self.user, status=403)
        self.assertEqual(self.request(path, self.user), [])
        demo = self.request("/demo"+path, self.host)
        self.assertEqual({i["name"] for i in demo}, {None, "Market", "Riverside"})
        self.request("/demo"+query, self.host, status=403)

    def test_snapshots(self):
        self.create()
        self.inventory()
        self.request(self.endpoint, self.host, self.goal)
        self.request(self.path_api+"&window=8", self.host, status=400)
        data = self.request(self.path_api, self.host)
        by_name = {x["resource"]:x for x in data["items"]}
        item = by_name["Grain"]
        self.assertEqual((item["replenish"], item["quantity"], item["rate"], item["remaining"]), (90, 60, -10, 6))
        self.assertEqual(by_name["Water"]["status"], "missing")
        self.assertIsNone(by_name["Water"]["quantity"])
        self.assertEqual(by_name["Timber"]["status"], "empty")
        self.assertEqual(by_name["Salt"]["quantity"], 12)
        self.assertIsNone(by_name["Salt"]["remaining"])
        data = self.request(self.path_api+"&start=2352&end=2399", self.host)
        self.assertEqual(data["days"], 2)
        self.assertEqual(data["latest"], 2399)
        self.assertIsNone(next(x for x in data["items"] if x["resource"]=="Grain")["quantity"])
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE reports SET end_hour=2448 WHERE entity_kind='society' AND report_kind='finance'")
        data = self.request(self.path_api, self.host)
        self.assertTrue(data["stale"])
        for item in data["items"]:
            self.assertIsNone(item["replenish"])
            self.assertIsNone(item["remaining"])

    def test_permissions_and_conflict(self):
        self.create()
        self.inventory()
        self.request(self.path_api, status=401)
        self.request(self.endpoint, body=self.goal, status=401)
        self.rule("role:citizen", "business", {"society.stockpiles":"allow"}, status=400)
        self.rule("role:citizen", "society", {"society.stockpiles":"allow"})
        self.request(self.path_api, self.user, status=403)
        self.request(self.endpoint, self.user, self.goal, 403)
        self.rule("role:citizen", "society", {"reports.view":"allow"})
        self.request(self.endpoint, self.user, self.goal)
        self.request(self.endpoint, self.user, self.goal, 409)
        item = self.request(self.path_api, self.user)["items"][0]
        edit = self.goal | {"revision":item["goal"]["revision"]}
        for changed in ({"minimum":-1},{"target":1},{"target":1.5},{"minimum":True},{"kind":"business"}):
            self.request(self.endpoint, self.host, edit | changed, 400)
        self.request(self.endpoint, self.host, self.goal | {"resource":"Unknown"}, 400)
        self.request(self.endpoint, self.user, self.goal | {"entity":"Elsewhere"}, 403)
        self.rule("user:"+str(self.uid), "society", {"society.stockpiles":"deny"})
        self.assertFalse(self.request(self.path_api, self.user)["editable"])
        self.request(self.endpoint, self.user, edit, 403)
        self.request(self.endpoint, self.host, edit | {"action":"remove"})
        self.assertIsNone(self.request(self.path_api, self.user)["items"][0]["goal"])

    def test_delete_lifecycle(self):
        self.create()
        key = self.inventory()
        deletion = dict(entity="Oak", kind="society", action="entity")
        old = self.deletion(deletion)
        self.request(self.endpoint, self.host, self.goal)
        self.request("/api/admin/delete", self.host, old, 409)
        report = self.deletion(deletion | {"action":"report", "id":key})
        self.request("/api/admin/delete", self.host, report)
        item = self.request(self.path_api, self.host)["items"][0]
        self.assertEqual(item["status"], "missing")
        self.assertEqual(item["goal"]["target"], 150)
        self.request("/api/admin/delete", self.host, self.deletion(deletion))
        self.assertEqual(self.request(self.path_api, self.host)["items"], [])

    def test_sparse_or_growing_supply(self):
        for points in ([(0, 20), (144, 12)], [(0, 20), (96, 14), (144, 13)],
                       [(0, 9), (24, 9), (48, 10), (144, 15)]):
            self.assertIsNone(stock.assess(points, 144, 7, False, None)["remaining"])
