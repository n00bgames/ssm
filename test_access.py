"""Black-box access checks with temporary accounts and synthetic reports."""
from contextlib import closing
import base64
import csv
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image

import ssm_auth as auth
import ssm_deploy as deploy
import ssm_profiles as profiles
from seed_analytics import connect, import_zip
from seed_web import make_server
from test_seed_analytics import STATISTICS, archive, finance, later


class AccessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "db.sqlite3"
        self.password = secrets.token_urlsafe(24)
        with closing(connect(self.path)) as db:
            import_zip(db, finance(100), "a-day100.zip", "Oak", "business")
            import_zip(db, finance(100), "b-day100.zip", "Oak", "society")
        self.server = make_server(self.path, 0)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.03,), daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, cookie="", body=None, status=200, **extra):
        port = self.server.server_port
        headers = {"Cookie": cookie, "Content-Type": "application/json",
                   "X-SSM-Request": "1", "Origin": f"http://127.0.0.1:{port}",
                   "X-Forwarded-Proto": "https", **extra}
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        with closing(HTTPConnection("127.0.0.1", port, timeout=20)) as client:
            client.request("GET" if body is None else "POST", path, body, headers)
            response = client.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, (path, data[:120]))
            self.cookie_header = response.getheader("Set-Cookie", "")
            return json.loads(data) if response.getheader("Content-Type") == "application/json" else data

    def login(self, name, password=None):
        self.request("/api/login", body={"identity": name, "password": password or self.password})
        for flag in ("__Host-ssm=", "HttpOnly", "Secure", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, self.cookie_header)
        return self.cookie_header.split(";")[0]

    def create(self):
        with closing(connect(self.path)) as db:
            auth.setup_host(db, "Owner", self.password)
        self.host = self.login("OWNER")
        self.member = {"username": "Bee", "email": "bee@example.org", "role": "citizen",
                       "password": self.password}
        self.uid = self.request("/api/admin/accounts", self.host, self.member)["id"]
        self.user = self.login("BEE@example.org")

    def rule(self, subject, kind, settings, name="Oak", status=200):
        return self.request("/api/admin/rules", self.host, {"subject": subject, "kind": kind,
                            "entity": name, "settings": settings}, status)

    def approve_one(self, kind):
        queue = self.request("/api/admin/images", self.host)
        self.assertEqual([r["kind"] for r in queue], [kind])
        rid = queue[0]["id"]
        self.assertTrue(self.request(f"/api/admin/image?id={rid}", self.host).startswith(b"\x89PNG"))
        self.request("/api/admin/images", self.host, {"id": rid, "decision": "approve"})

    def test_newsroom_is_private(self):
        self.create()
        path = "/api/admin/newsroom"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO newsroom VALUES(1,'news-tips','1','2','3','4','now','private',0)")
            db.execute("INSERT INTO newsroom_pages VALUES(1,1,?,'words')", (b'picture',))
        for url in (path, path + '/page?id=1'):
            self.request(url, status=401)
            self.request(url, self.user, status=403)
            self.request('/demo'+url, self.host, status=403)
        self.assertEqual(self.request(path+'/page?id=1', self.host), b'picture')
        self.assertEqual(self.request(path, self.host)['items'][0]['pages'][0]['transcript'], 'words')
        change = {'id': 1, 'archive': True}
        self.request(path, self.user, change, 403)
        self.request(path, self.host, change)
        self.assertFalse(self.request(path, self.host)['items'])
        self.assertEqual(self.request(path+'?archive=1', self.host)['items'][0]['body'], 'private')

    def test_editorial_is_private(self):
        self.create()
        path = "/api/admin/editorial"
        memo = {"staff":"mara", "note":"Track the copper."}
        self.request(path, status=401)
        self.request(path, self.user, status=403)
        self.request(path, self.user, memo, 403)
        self.request("/demo"+path, self.host, status=403)
        self.request(path+"/proof", self.user, status=403)
        self.request(path+"?story=1&history=1", self.user, status=403)
        self.request(path, self.user, {"action":"reanalyze", "id":1}, 403)
        self.request(path, self.host, {"action":"reanalyze", "id":999}, 400)
        self.request("/demo"+path+"?story=1", self.host, status=403)
        self.request("/demo"+path+"/proof", self.host, status=403)
        self.request(path, self.host, memo)
        team = self.request(path, self.host)["staff"]
        self.assertEqual(next(p["note"] for p in team if p["id"]=="mara"), memo["note"])
        self.request(path, self.host, {"decision":"publish", "id":1}, 400)

    def test_reviewed_interest_notes_are_host_only_and_survive_catalog_refresh(self):
        self.create()
        url = "/api/admin/interests"
        source = self.path.with_name("crafting-catalog.json")
        source.write_text(json.dumps({"version": "example", "interests": {"Baking": {"perks": {}}}}))
        body = dict(name="Paper", revision=0, skills=[], perks=[
            dict(name="Tiny Folds", effect="Smaller sheets", description="Fine pleats.")],
            activities=[dict(name="Produce Sheet", count=2)])
        self.request(url, self.user, body, 403)
        self.request(url+"/scan", self.user, b"bad", 403)
        self.request(url+"/scan", self.host, b"bad", 400)
        self.assertNotIn("Paper", self.request("/api/crafting", self.user)["interests"])
        self.assertEqual(self.request(url, self.host, body)["revision"], 1)
        self.request(url, self.host, body, 400)
        body["revision"] = 1
        self.request(url, self.host, dict(body, name="paper"), 400)
        self.request(url, self.host, dict(body, activities=body["activities"]*2), 400)
        self.request(url, self.host, dict(body, activities=[dict(name="Fold", count=False)]), 400)
        self.request(url, self.host, dict(body, perks=[], activities=[]), 400)
        first = self.request("/api/crafting", self.user)
        self.assertIn("Baking", first["interests"])
        source.write_text(json.dumps({"version": "example2"}))
        updated = self.request("/api/crafting", self.user)
        self.assertEqual(updated["interestRevisions"]["Paper"], 1)
        group = updated["interests"]["Paper"]
        self.assertEqual(group["descriptions"]["Tiny Folds"], "Fine pleats.")
        self.assertEqual(group["variants"]["Produce Sheet"], 2)
        self.assertNotIn("Paper", self.request("/demo/api/crafting").get("interests", {}))
        self.assertEqual(self.request(url, self.host, body)["revision"], 2)

    def test_crafting_access_and_demo_isolation(self):
        self.create()
        self.request("/api/crafting", status=401)
        self.assertIsNone(self.request("/api/crafting", self.user))
        local = {"version": "local-only"}
        self.path.with_name("crafting-catalog.json").write_text(json.dumps(local))
        self.assertEqual(self.request("/api/crafting", self.user), local)
        demo = self.request("/demo/api/crafting", self.host)
        self.assertTrue(demo["recipes"])
        for item in demo["items"].values():
            self.assertIn(b"<svg", self.request("/demo/api/crafting/icon?id="+item["icon"]))
        self.assertNotEqual(demo["version"], "local-only")
        self.request("/demo/api/crafting", self.host, {}, 403)
        self.request("/demo/crafting.js")
        self.request("/crafting.js", self.user)
        self.request("/demo/progressions.js")
        self.request("/progressions.js", self.user)
        icon = "/api/crafting/icon?id="
        self.request(icon+"tea.svg", status=401)
        self.request(icon+"tea.svg", self.user, status=404)
        self.assertIn(b"<svg", self.request("/demo"+icon+"tea.svg"))
        folder = self.path.parent / "crafting-icons"
        folder.mkdir()
        key = "3"*64+".svg"
        (folder / key).write_bytes(b"local-only")
        self.assertEqual(self.request(icon+key, self.user), b"local-only")
        self.request("/demo"+icon+key, self.host, status=404)
        self.request(icon+"..%2Fdb.sqlite3", self.user, status=404)

    def test_private_scan_read_only(self):
        self.create()
        route = "/api/scan?kind=skills"
        self.request(route, body=b"image", status=401)
        self.request("/demo"+route, self.user, b"image", 403)
        self.request(route, self.user, b"not an image", 400)
        self.request("/api/scan?kind=other", self.user, b"image", 400)
        before = self.request("/api/profiles", self.user)
        with patch("ssm_scan.scan", return_value=[{"skill": "Brewing", "level": 8}]) as scan:
            self.assertEqual(self.request(route, self.user, b"image"), [{"skill": "Brewing", "level": 8}])
            scan.assert_called_once_with("skills", b"image")
        self.assertEqual(self.request("/api/profiles", self.user), before)

    def test_upgrade_cultivator_levels(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE cultivators(owner INTEGER, name TEXT, PRIMARY KEY(owner,name))")
            db.execute("INSERT INTO cultivators VALUES(1,'Fern')")
            profiles.initialize(db)
            self.assertEqual(profiles.cultivator_levels(db, 1), {"Fern": None})
            profiles.edit_cultivator(db, 1, {"previous": "Fern", "name": "Fern", "level": 8})
            profiles.initialize(db)
            self.assertEqual(profiles.cultivator_levels(db, 1), {"Fern": 8})

    def test_cultivator_levels_shared_only_within_account(self):
        self.create()
        route = "/api/cultivators"
        self.request(route, self.user, {"name": "Fern", "level": 0})
        self.request(route, self.host, {"name": "Fern", "level": 9})
        def levels():
            return self.request("/api/profiles", self.user)["cultivatorLevels"]
        self.assertEqual(levels(), {"Fern": 0})
        for invalid in (True, -1, 3.5, "12", 2**53):
            self.request(route, self.user, {"previous": "Fern", "name": "Bud", "level": invalid}, 400)
        self.assertEqual(levels(), {"Fern": 0})
        self.request("/api/seedlings", self.user, {"profile": {"name": "A"}, "cultivatorLevel": 1}, 400)
        self.request("/api/seedlings", self.user, {"profile": {"name": "A", "cultivator": "fern"},
                                                  "cultivatorLevel": 11})
        self.request("/api/seedlings", self.user, {"profile": {"name": "B", "cultivator": "Fern"}})
        self.request(route, self.user, {"previous": "Fern", "name": "Bud"})
        self.assertEqual(levels(), {"Bud": 11})
        people = self.request("/api/profiles", self.user)["seedlings"]
        self.assertEqual([s["profile"]["cultivator"] for s in people], ["Bud", "Bud"])
        self.request(route, self.user, {"previous": "Bud", "name": "Bud", "level": None})
        self.assertEqual(levels(), {"Bud": None})
        self.assertEqual(self.request("/api/profiles", self.host)["cultivatorLevels"], {"Fern": 9})

    def test_private_cultivators_and_assignments(self):
        self.create()
        route = "/api/cultivators"
        self.request(route, body={"name": "Fern"}, status=401)
        self.request("/demo"+route, self.user, {"name": "Fern"}, 403)
        self.request(route, self.user, {"name": " Fern "})
        self.request(route, self.user, {"name": "fern"}, 400)
        self.request(route, self.user, {"name": "A\nB"}, 400)
        self.request(route, self.user, {"name": "x"*101}, 400)
        self.request(route, self.host, {"name": "Fern"})
        for name in ("fern", "Fern", "Spring", "Autumn", ""):
            self.request("/api/seedlings", self.user, {"profile": {"name": "Bud", "cultivator": name}})
        self.request(route, self.user, {"previous": "Fern", "name": "Spring"}, 400)
        self.request(route, self.user, {"previous": "Fern", "name": "", "remove": True}, 400)
        self.request(route, self.user, {"previous": "Fern", "name": "Winter"})
        data = self.request("/api/profiles", self.user)
        self.assertEqual(data["cultivators"], ["Autumn", "Spring", "Winter"])
        self.assertEqual(self.request("/api/profiles", self.host)["cultivators"], ["Fern"])
        people = self.request("/api/profiles?view=skills", self.user)
        self.assertCountEqual([p["cultivator"] for p in people], ["Winter", "Winter", "Autumn", "Spring", ""])
        sprout = next(s for s in data["seedlings"] if s["profile"]["cultivator"] == "Spring")
        self.request("/api/seedlings", self.user, {"id": sprout["id"], "profile": {"name": "Bud"}})
        self.request(route, self.user, {"previous": "Spring", "name": "", "remove": True})
        self.assertEqual(self.request("/api/profiles", self.user)["cultivators"], ["Autumn", "Winter"])

    def test_optional_skill_progress(self):
        self.create()
        skill = {"skill": "Gardening", "level": "4", "skillKey": "garden"}
        for invalid in (-1, 101, True, 20.5, "3"):
            bad = {"name": "Ivy", "skills": [skill | {"progress": invalid}]}
            self.request("/api/seedlings", self.user, {"profile": bad}, 400)
        entries = [skill | {"progress": 0}, {"skill": "Custom", "level": "2", "progress": 99}]
        self.request("/api/seedlings", self.user, {"profile": {"name": "Ivy", "skills": entries}})
        self.assertEqual(self.request("/api/profiles", self.user)["seedlings"][0]["profile"]["skills"], entries)

    def test_skill_roster_private_and_demo_separate(self):
        self.create()
        url = "/api/profiles?view=skills"
        self.request(url, status=401)
        skills = [{"skill": "Legacy", "level": "beginner"},
                  {"skill": "Gardening", "level": "0", "skillKey": "green"}]
        profile = {"name": "Fern", "skills": skills, "notes": "Do not include"}
        self.request("/api/seedlings", self.user, {"profile": profile})
        self.assertEqual(self.request(url, self.user), [{"name": "Fern", "skills": skills, "cultivator": ""}])
        self.assertEqual(self.request(url, self.host), [])
        self.assertEqual(self.request("/api/profiles", self.user)["seedlings"][0]["profile"]["skills"], skills)
        demo = self.request("/demo"+url, self.user)
        self.assertEqual({p["name"] for p in demo}, {"Mira Vale", "Sage Reed"})
        self.assertEqual({s["level"] for p in demo for s in p["skills"]
                          if s.get("skillKey") == "brew"}, {"2", "6"})
        for invalid in ("", "-2", "2.5", "high"):
            bad = {"name": "Test", "skills": [skills[1] | {"level": invalid}]}
            self.request("/api/seedlings", self.user, {"profile": bad}, 400)

    def test_hospital_stock_links_snapshots_and_privacy(self):
        self.create()
        url = "/api/hospital-stock"
        get = url+"?entity=Oak"
        self.request(get, self.user, status=403)
        self.request(get, status=401)
        self.request("/demo"+get, status=403)
        self.rule("role:citizen", "society", {"reports.view":"allow"})
        with closing(connect(self.path)) as db, db:
            db.execute("INSERT INTO cultivators(owner,name) VALUES(?,'Pine')", (self.uid,))
            sid = db.execute("INSERT INTO seedlings(owner,profile) VALUES(?,?)",
                             (self.uid, json.dumps({"name":"Sprout"}))).lastrowid
            bid = db.execute("""INSERT INTO properties(owner,kind,name,usage,location,cultivator,society,revision)
                VALUES(?,'building','Clinic','Residential','','','Oak','r')""", (self.uid,)).lastrowid
        data = self.request(get, self.user)
        self.assertEqual({c["kind"] for c in data["links"]}, {"society","building","cultivator","seedling"})
        self.assertFalse(data["link"]["editable"])
        csv_text = '\ufeffSupply,Type,On hand,Status\r\n"Test, kit","Equipment",7,In stock\r\nGel,First Aid,0,Missing\r\n'
        def payload(view, **extra):
            target = view["link"]
            return dict(dict(entity="Oak", link=target, kind=target["kind"], key=target["key"],
                             revision=view["revision"], action="import", csv=csv_text), **extra)
        self.request(url, self.user, payload(data), 403)
        self.rule("role:citizen", "society", {"society.stockpiles":"allow"})
        self.rule("role:citizen", "business", {"reports.view":"allow", "business.stockpiles":"allow"})
        data = self.request(get, self.user)
        self.assertEqual(len(data["links"]), 5)
        for text in ["", "Supply,Type,On hand,Status\n", csv_text+"gel,Medication,4,In stock\n",
                     csv_text.replace(",7,", ",-1,"), csv_text.replace(",7,", ",1.2,"),
                     csv_text.replace("Missing","In stock"), csv_text.replace("Equipment","Tools")]:
            self.request(url, self.user, payload(data, csv=text), 400)
        for link in data["links"]:
            query = get+f'&kind={link["kind"]}&key={link["key"]}'
            view = self.request(query, self.user)
            self.assertEqual(view["rows"], [])
            preview = self.request(url, self.user, payload(view, action="preview"))
            self.assertEqual([r["count"] for r in preview["rows"]], [0, 7])
            self.assertFalse(self.request(query, self.user)["history"])
            self.request(url, self.user, payload(view))
            self.request(url, self.user, payload(view), 409)
            saved = self.request(query, self.user)
            self.assertEqual(saved["rows"], preview["rows"])
            self.request(url, self.user, payload(saved))
            self.assertEqual(len(self.request(query, self.user)["history"]), 1)
            if link["private"]:
                self.request(query, self.host, status=403)
        saved = self.request(get, self.user)
        self.request(url, self.user, payload(saved, csv=csv_text.replace(",7,", ",15,")))
        previous = self.request(get+f'&snapshot={saved["revision"]}', self.user)
        self.assertEqual(previous["rows"][1]["count"], 7)
        self.request(get+f'&kind=business&key=Oak&snapshot={saved["revision"]}', self.user, status=404)
        current = self.request(get, self.user)
        self.assertEqual(current["rows"][1]["count"], 15)
        self.request(url, self.user, payload(current, action="remove"))
        self.assertEqual(self.request(get, self.user)["revision"], saved["revision"])
        self.rule("role:citizen", "business", {"reports.view":"deny"})
        self.request(get+"&kind=business&key=Oak", self.user, status=403)
        with closing(connect(self.path)) as db, db:
            db.execute("UPDATE cultivators SET name='Ash' WHERE owner=?", (self.uid,))
            db.execute("DELETE FROM properties WHERE id=?", (bid,))
            db.execute("DELETE FROM seedlings WHERE id=?", (sid,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM hospital_stock").fetchone()[0], 3)
        self.assertEqual(self.request(get+"&kind=cultivator&key=Ash", self.user)["rows"], saved["rows"])

    def test_branch_inventory_csv_review(self):
        self.create()
        path = "/api/stockpiles"
        scope = dict(entity="Oak", kind="business")
        self.request(path, self.host, dict(**scope, action="createBranch", name="Clinic"))
        with closing(connect(self.path)) as db:
            branch = db.execute("SELECT id FROM stock_branches WHERE entity='Oak'").fetchone()[0]
        data = dict(scope, branch=branch, csv='\ufeffLocation,Container,Load,Capacity,Supply,Quantity\r\n'
                    'North,"Box, 1",3.5,40,Tiles,4\r\nNorth,"Box, 1",3.5,40,Tiles,5\r\nNorth,Box 2,,,Pipes,2\r\n')
        self.rule("role:citizen", "business", {"reports.view":"allow"})
        self.request(path+"/csv", self.user, data, 403)
        self.rule("role:citizen", "business", {"business.stockpiles":"allow"})
        self.request(path+"/csv", self.user, dict(data, branch=branch+1), 404)
        for text in ["", "Supply,Type,On hand,Status\nGel,Medication,3,In stock",
                     data["csv"].replace("Pipes,2","Pipes,-1"), data["csv"].replace("North,Box","South,Box"),
                     data["csv"].replace("40,Tiles,4","50,Tiles,4")]:
            self.request(path+"/csv", self.user, dict(data, csv=text), 400)
        preview = self.request(path+"/csv", self.user, data)
        with closing(connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM branch_stocktakes").fetchone()[0], 0)
        self.assertEqual(len(preview["containers"]), 2)
        self.assertEqual(preview["containers"][0]["load"], 3.5)
        count = dict(scope, branch=branch, tau=100, containers=preview["containers"], action="saveCount", complete=True)
        self.request(path, self.user, count)
        self.request(path, self.user, count, 409)
        summary = self.request(path+f"?entity=Oak&kind=business&branch={branch}", self.user)
        self.assertEqual(summary["combined"], {"Tiles":9, "Pipes":2})

    def test_shared_market_upload_grants_and_history(self):
        self.create()
        url = "/api/market?entity=Oak"
        head = b"Category,Item,Market,Side,Price,Quantity,Society,CapturedAt\n"
        sample = (head+b"Food,Bread,Local,Buy,2,10,Oak,2026-02-01T12:00:00Z\n"
                  b"Food,Bread,Local,Sell,6,1,Oak,2026-02-01T12:00:00Z\n"
                  b"Food,Bread,Global,Buy,1,3,Oak,2026-02-01T12:00:00Z\n")
        self.request(url, status=401)
        self.request("/demo"+url, status=403)
        self.request(url, self.user, sample, 403)
        self.rule("role:citizen","society",{"society.market":"allow"})
        self.assertTrue(self.request("/api/market",self.user)[0]["upload"])
        self.request(url,self.user,sample)
        self.assertEqual(self.request(url,self.user,sample)["status"],"Already imported")
        self.request(url,self.user,head+b"Food,Bread,Local,Buy,3,2,Oak,2026-02-02T12:00:00Z\n"
                     b"Food,Bread,Local,Buy,4,3,Oak,2026-02-02T12:00:00Z\n")
        self.request(url,self.user,sample.replace(b",Oak,",b",Pine,"),400)
        self.request(url,self.user,sample.replace(b",2,",b",NaN,"),400)
        self.rule("user:"+str(self.uid),"society",{"society.market":"deny"})
        self.request(url,self.user,sample,403)
        self.assertFalse(self.request("/api/market",self.user)[0]["upload"])
        books = {r["market"]: r for r in self.request(url,self.user)}
        self.assertEqual(books["Global"]["best_buy"],1)
        self.assertEqual(books["Local"]["best_buy"],4)
        self.assertEqual(books["Local"]["best_sell"],6)
        self.assertEqual(books["Local"]["orders"],3)
        rows = self.request(url+"&category=Food&item=Bread",self.user)
        self.assertEqual([r["price"] for r in rows if r["sequence"]==2],[2])
        self.assertEqual(self.request("/api/government",self.user),[])

    def test_government_departments_assignments_jobs_and_finance(self):
        self.create()
        url = "/api/government"
        get = url+"?entity=Oak"
        self.request(url, status=401)
        self.request("/demo"+url, status=403)
        def change(action, cookie=self.host, status=200, **data):
            return self.request(url, cookie, dict(entity="Oak", action=action, **data), status)
        self.rule("role:citizen", "society", {"reports.view": "allow"})
        change("type", self.user, 403, type="Council")
        self.request("/api/admin/accounts", self.host, dict(self.member, username="Lark", email="", role="leader"))
        leader = self.login("Lark")
        change("type", leader, 403, type="Council")
        self.rule("role:leader", "society", {"reports.view": "allow"})
        change("type", leader, type="Council")
        pos = change("position", leader, title="Minister", duties="Review plans")["id"]
        dept = change("department", name="Works")["id"]
        other = change("department", name="Food")["id"]
        change("department", self.user, 403, name="Transit")
        sid = self.request("/api/seedlings", self.user, dict(profile=dict(name="Leaf",cultivator="Tree")))["id"]
        member = change("assign", leader, owner=self.uid, seedling=sid, department=dept, position=pos)["id"]
        change("assign", leader, 400, owner=self.uid, seedling=sid, department=dept)
        raw = '{"priorities":[{"activityTagId":1,"skillId":0,"interestId":0,"needId":0,"resourceId":0,"threshold":-1}]}'
        job = self.request("/api/jobs", self.user, dict(action="save", title="Joiner", business="Shop",
            shifts=[dict(day="Monday", start="02:00", end="04:00", json=raw)]))["id"]
        change("link", self.host, 403, id=member, job=job)
        change("link", self.user, id=member, job=job)
        directory = self.request(get, leader)
        self.assertNotIn("activityTagId",json.dumps(directory))
        self.assertIn("Joiner",json.dumps(directory))
        upload = url+"/finance?entity=Oak&filename=test-day100.zip&department="
        self.request(upload+str(other), self.user, finance(100), 403)
        report = self.request(upload+str(dept), self.user, finance(100))
        self.assertEqual(self.request(upload+str(dept), self.user, finance(100))["id"], report["id"])
        query = get+"&finance="+str(dept)
        data = self.request(query, self.user)
        self.assertEqual((data["income"],data["balance"],data["count"]), (10,110,2))
        self.assertNotIn("sender",data["transactions"][0])
        self.assertEqual(len(self.request(query, leader)["reports"]),1)
        self.request(get+"&finance="+str(other), self.user, status=403)
        change("removeMember", id=member)
        self.request(query, self.user, status=403)
        self.assertEqual(len(self.request("/api/jobs", self.user)),1)
        change("assign", owner=self.uid, cultivator="Tree", department=dept)
        self.assertEqual(self.request(query,self.user)["count"],2)
        change("removeDepartment", status=400, id=dept)
        change("removePosition", id=pos)
        change("removeDepartment", id=other)

    def test_department_positions_and_delegated_management(self):
        self.create()
        url = "/api/government"

        def change(action, cookie=self.host, status=200, **fields):
            return self.request(url, cookie, dict(action=action, entity="Oak", **fields), status)

        def directory():
            return self.request(url+"?entity=Oak", self.user)

        self.request("/api/admin/accounts", self.host, dict(self.member, username="Elm", email="", role="leader"))
        leader = self.login("Elm")
        change("type", type="Council")
        works = change("department", name="Works")["id"]
        food = change("department", name="Food")["id"]
        post = change("position", title="Minister", duties="Report to council")["id"]
        sid = self.request("/api/seedlings", self.user, dict(profile=dict(name="Leaf", cultivator="Tree")))["id"]
        member = change("assign", owner=self.uid, seedling=sid, department=works, position=post)["id"]
        other = change("departmentPosition", department=food, title="Manager")["id"]
        change("assign", status=400, owner=self.uid, cultivator="Tree", department=works, departmentPosition=other)
        self.assertEqual(len(directory()["departments"][1]["members"]), 1)
        role = change("departmentPosition", department=works, title="Manager")["id"]
        change("appointDepartment", id=member, department=works, departmentPosition=role)
        change("departmentPosition", self.user, 403, department=works, title="Inspector")
        change("manager", self.user, 403, id=member, department=works, enabled=True)
        change("manager", leader, 403, id=member, department=works, enabled=True)
        self.rule("role:leader", "society", {"reports.view": "allow"})
        change("manager", leader, 404, id=member, department=food, enabled=True)
        change("manager", leader, id=member, department=works, enabled=True)
        data = directory()
        self.assertFalse(data["manage"])
        self.assertEqual(data["candidates"], [])
        self.assertEqual([d["managePositions"] for d in data["departments"]], [False, True])
        self.assertEqual(data["departments"][1]["members"][0]["manager"], 1)
        change("manager", self.user, 403, id=member, department=works, enabled=False)
        change("position", self.user, 403, title="Secretary", duties="Keep records")
        change("appoint", self.user, 403, id=member, position=None)
        change("removeMember", self.user, 403, id=member)
        change("departmentPosition", self.user, 403, department=food, title="Cook")
        change("departmentPosition", self.user, 404, department=works, id=other, title="Cook")
        change("removeDepartmentPosition", self.user, 404, department=works, id=other)
        change("appointDepartment", self.user, 400, department=works, id=member, departmentPosition=other)
        change("departmentPosition", self.user, 400, department=works, title="manager")
        change("departmentPosition", self.user, 400, department=works, title="  ")
        target = dict(action="entity", entity="Oak", kind="society")
        preview = self.deletion(target)
        local = change("departmentPosition", self.user, department=works, title="Clerk")["id"]
        self.request("/api/admin/delete", self.host, preview, 409)
        change("departmentPosition", self.user, department=works, id=local, title="Inspector", duties="Check roads")
        change("appointDepartment", self.user, department=works, id=member, departmentPosition=local)
        change("assign", department=works, owner=self.uid, cultivator="Tree", departmentPosition=local)
        dept = directory()["departments"][1]
        self.assertEqual(dept["positions"][0]["duties"], "Check roads")
        self.assertEqual([m["departmentPosition"] for m in dept["members"]], [local, local])
        change("removeDepartmentPosition", self.user, department=works, id=local)
        dept = directory()["departments"][1]
        self.assertTrue(all(m["departmentPosition"] is None for m in dept["members"]))
        self.assertEqual(dept["members"][0]["position"], post)
        change("manager", id=member, department=works, enabled=False)
        change("departmentPosition", self.user, 403, department=works, title="Clerk")
        change("manager", id=member, department=works, enabled=True)
        change("removeMember", id=member)
        change("departmentPosition", self.user, 403, department=works, title="Clerk")
        change("removeDepartment", status=400, id=food)
        self.request("/api/admin/delete", self.host, self.deletion(target))
        with closing(connect(self.path)) as db:
            for table in ("department_positions", "department_appointments", "department_managers"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0], 0)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_jobs_are_private_and_keep_schedule_text(self):
        self.create()
        url = "/api/jobs"
        raw = ('{\n    "priorities": [{"activityTagId": 21, "skillId": 0, "interestId": 0, '
               '"needId": 0, "resourceId": 0, "threshold": 0.1234567890123456789}]\n}')
        shift = dict(day="Monday, Friday", start="00:00", end="09:00", json=raw)
        payload = dict(action="save", owner=1, title="Carpenter", business="Independent",
                       shifts=[shift, dict(shift, day="Daily", start="12:00", end="24:00")])
        self.request(url, status=401)
        self.request(url, body=payload, status=401)
        self.request("/demo"+url, self.user, status=403)
        self.request("/jobs.js", status=401)
        saved = self.request(url, self.user, payload)
        detail = url+"?id="+str(saved["id"])
        self.assertEqual(self.request(detail, self.user)["shifts"], payload["shifts"])
        self.assertEqual(self.request(url, self.host), [])
        self.request(detail, self.host, status=404)
        self.assertNotIn("shifts", self.request(url, self.user)[0])
        self.assertEqual(self.request("/api/profiles", self.user)["seedlings"], [])
        change = dict(payload, id=saved["id"], revision=saved["revision"], title="Joiner")
        self.request(url, self.host, change, 404)
        self.request(url, self.host, dict(change, action="delete"), 404)
        updated = self.request(url, self.user, change)
        self.request(url, self.user, change, 409)
        self.request(url, self.user, dict(change, action="delete"), 409)
        self.assertEqual(self.request(detail, self.user)["title"], "Joiner")
        self.request(url, self.user, dict(updated, action="delete"))
        self.assertEqual(self.request(url, self.user), [])

    def test_invalid_job_schedules(self):
        self.create()
        shift = dict(day="Daily", start="08:00", end="12:00", json=(
            '{"priorities":[{"activityTagId":1,"skillId":2,"interestId":3,"needId":0,'
            '"resourceId":0,"threshold":-1.0}]}'))
        payload = dict(action="save", title="Chef", business="Oak", shifts=[shift])
        for wrong in (dict(title=" "), dict(business=""), dict(shifts=[]), dict(action="delete")):
            self.request("/api/jobs", self.user, payload | wrong, 400)
        for wrong in (dict(day="Never"), dict(start="14:00"), dict(end="25:00"), dict(start="08:30"),
                      dict(json="{}"), dict(json="[]"), dict(json='{"priorities":[{}]}'),
                      dict(json=shift["json"].replace("-1.0", "NaN")),
                      dict(json=shift["json"].replace('"skillId":2', '"skillId":3,"skillId":2'))):
            self.request("/api/jobs", self.user, dict(payload, shifts=[shift, shift | wrong]), 400)
        self.assertEqual(self.request("/api/jobs", self.user), [])

    def test_shared_scheduler_dictionary_and_private_blocks(self):
        self.create()
        p = dict(activityTagId=21, skillId=21, needId=0, interestId=0, resourceId=9, threshold=-1)
        block = dict(activity="Training", day="Monday", start="01:00", end="04:00",
                     location="Private workshop", color="violet",
                     priorities=[p, p | {"resourceId": 29, "threshold": 0.20000000298023225}, p])
        profile = {"name": "Bud", "schedules": [block]}
        changes = [{"kind": k, "id": p[k], "name": v, "previous": ""} for k, v in
                   [("activityTagId", "Study"), ("skillId", "Botany"), ("resourceId", "Leaf")]]
        url = "/api/seedlings"
        self.request("/scheduler.js", status=401)
        self.request(url, body={"profile": profile, "scheduleNames": changes}, status=401)
        sid = self.request(url, self.user, {"profile": profile, "scheduleNames": changes})["id"]
        saved = self.request("/api/profiles", self.user)
        self.assertEqual(saved["seedlings"][0]["profile"]["schedules"], [block])
        other = self.request("/api/profiles", self.host)
        self.assertEqual(other["seedlings"], [])
        self.assertEqual(other["scheduleNames"], {"activityTagId:21": "Study", "skillId:21": "Botany",
                                                  "resourceId:9": "Leaf"})
        edit = changes[2] | {"previous": "Leaf", "name": "Leaves"}
        self.request(url, self.host, {"profile": profile, "scheduleNames": [edit]})
        self.request(url, self.user, {"id": sid, "profile": {"name": "Stale", "schedules": [block]},
                                     "scheduleNames": [edit | {"name": "Plant"}]}, 409)
        saved = self.request("/api/profiles", self.user)
        self.assertEqual(saved["seedlings"][0]["profile"]["name"], "Bud")
        self.assertEqual(saved["scheduleNames"]["resourceId:9"], "Leaves")
        self.request(url, self.user, {"id": sid, "profile": profile,
                                     "scheduleNames": [edit | {"name": "", "previous": "Leaves"}]})
        self.assertNotIn("resourceId:9", self.request("/api/profiles", self.host)["scheduleNames"])

    def test_reject_invalid_scheduler_data(self):
        self.create()
        p = dict(activityTagId=15, skillId=0, needId=0, interestId=0, resourceId=9, threshold=-1)
        block = dict(activity="Test", priorities=[p])
        def save(candidate, changes):
            self.request("/api/seedlings", self.user, {"profile": {"name": "Bud", "schedules": [candidate]},
                                                       "scheduleNames": changes}, 400)
        for invalid in ([], [p]*201, [None], [{}], [p | {"skillId": True}], [p | {"needId": 2**53}],
                        [p | {"threshold": "bad"}], [p | {"extra": "unknown"}]):
            save(block | {"priorities": invalid}, [])
        for kind, gid in [("needId", 0), ("resourceId", 15), ("unknown", 9)]:
            save(block, [{"kind": kind, "id": gid, "name": "Invalid", "previous": ""}])
        self.assertEqual(self.request("/api/profiles", self.user)["seedlings"], [])
        self.assertEqual(self.request("/api/profiles", self.user)["scheduleNames"], {})

    def test_private_seedlings_and_pictures(self):
        self.create()
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        raw = base64.b64decode(png)
        self.request("/api/profiles", status=401)
        path = "/api/picture?type=avatar"
        self.request(path, self.user, b"<svg/>", 400)
        self.request(path, self.user, raw)
        self.request(path, self.user, status=404)
        self.approve_one("avatar")
        self.assertTrue(self.request(path, self.user).startswith(b"\x89PNG"))
        self.request(path, self.host, status=404)
        self.request("/api/picture/remove?type=avatar", self.user, {})
        self.request(path, self.user, status=404)
        logo = "/api/picture?type=society&entity=Oak"
        self.rule("role:citizen", "business", {"society.logo": "allow"}, status=400)
        self.rule("role:citizen", "society", {"reports.post": "allow"})
        self.request(logo, self.user, raw, 403)
        self.rule("role:citizen", "society", {"society.logo": "allow"})
        self.request(logo, self.user, raw)
        self.request(logo, status=401)
        self.request(logo, self.host, status=404)
        self.approve_one("society")
        self.assertTrue(self.request(logo, self.host).startswith(b"\x89PNG"))
        payload = {"name": "Sprout", "age": 25, "stage": "Adult", "jobs": [{"job": "Baker"}],
                   "perks": [{"perk": "Speed"}], "skills": [{"skill": "Cooking", "level": "5"}],
                   "preferences": [{"preference": "Pie"}], "relationships": [{"name": "Bud"}],
                   "schedules": [{"activity": "Work", "day": "Daily", "start": "8", "end": "16"}]}
        for invalid in ({"age": -1}, {"name": ""}, {"jobs": [{}]}, {"id": 3}, {"skills": "bad"}):
            self.request("/api/seedlings", self.user, {"profile": payload | invalid}, 400)
        sid = self.request("/api/seedlings", self.user, {"profile": payload, "portrait": png})["id"]
        url = f"/api/picture?type=seedling&id={sid}"
        self.request(url, self.user, status=404)
        self.approve_one("seedling")
        self.request(url, self.host, status=404)
        self.assertEqual(self.request("/api/profiles", self.host)["seedlings"], [])
        data = {"id": sid, "profile": payload | {"name": "New sprout"}}
        self.request("/api/seedlings", self.host, data, 404)
        self.request("/api/seedlings/delete", self.host, data, 404)
        self.request("/api/seedlings", self.user, data)
        self.request(url, self.user)
        record = self.request("/api/profiles", self.user)["seedlings"][0]
        self.assertEqual(record["profile"]["name"], "New sprout")
        self.assertEqual(record["profile"]["schedules"], payload["schedules"])
        self.request("/api/seedlings", self.user, data | {"portrait": None})
        self.request(url, self.user, status=404)
        self.request("/api/seedlings/delete", self.user, data)
        self.assertEqual(self.request("/api/profiles", self.user)["seedlings"], [])

    def test_review_is_host_only_pinned_and_rechecks_access(self):
        self.create()
        queue = "/api/admin/images"
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        raw = base64.b64decode(png)
        logo = "/api/picture?type=society&entity=Oak"
        self.request(logo, self.host, raw)
        self.request(logo, self.host, status=404)
        self.approve_one("society")
        original = self.request(logo, self.host)
        self.rule("role:citizen", "society", {"society.logo": "allow"})
        self.request(logo, self.user, raw)
        first = self.request(queue, self.host)[0]
        path = "/api/admin/image?id="+str(first["id"])
        for url in (path, queue):
            self.request(url, status=401)
            self.request(url, self.user, status=403)
        decision = {"id": first["id"], "decision": "approve"}
        self.request(queue, self.user, decision, 403)
        self.request(logo, self.user, raw)
        self.request(queue, self.host, decision, 404)
        self.request(path, self.host, status=404)
        decision["id"] = self.request(queue, self.host)[0]["id"]
        self.rule("role:citizen", "society", {"society.logo": "deny"})
        self.request(queue, self.host, decision, 403)
        self.request(queue, self.host, decision | {"decision": "reject"})
        self.assertEqual(self.request(logo, self.host), original)
        self.assertEqual(self.request(queue, self.host), [])
        self.assertFalse(self.request("/api/profiles", self.user)["submissions"][0]["pending"])
        profile = {"name": "Private", "notes": "Keep private"}
        sid = self.request("/api/seedlings", self.user, {"profile": profile, "portrait": png})["id"]
        self.assertNotIn("Private", json.dumps(self.request(queue, self.host)))
        self.request("/api/seedlings/delete", self.user, {"id": sid})
        self.assertEqual(self.request(queue, self.host), [])

    def test_owner_and_seedling_links_are_separate_from_reports(self):
        self.create()
        admin = "/api/admin/owners"
        owner = {"entity": "Oak", "owner": self.uid}
        assign = {"entity": "Oak", "society": "Oak"}
        data = {"profile": {"name": "Leaf", "businesses": [{"business": "Oak", "role": "Manager"}]}}
        self.request(admin, self.user, status=403)
        self.request(admin, self.user, owner, 403)
        self.request("/api/seedlings", self.user, data, 400)
        self.request("/api/business/society", self.user, assign, 403)
        self.request(admin, self.host, owner)
        self.request("/api/business/society", self.user, assign, 400)
        self.rule("role:citizen", "society", {"society.link": "allow"})
        self.request("/api/business/society", self.user, assign)
        data["id"] = self.request("/api/seedlings", self.user, data)["id"]
        business = self.request("/api/profiles", self.user)["businesses"][0]
        self.assertTrue(business["mine"])
        self.assertEqual(business["society"], "Oak")
        self.assertEqual(self.request("/api/entities", self.user), [])
        self.request("/api/analytics?entity=Oak&kind=business", self.user, status=403)
        self.request(admin, self.host, owner | {"owner": None})
        self.request("/api/business/society", self.user, assign, 403)
        self.request("/api/seedlings", self.user, data)
        self.assertEqual(self.request("/api/profiles", self.user)["businesses"], [])

    def test_entity_profiles_all_roles_and_exact_showcase_scope(self):
        self.create()
        society = "/api/entity-profile?kind=society&entity=Oak"
        business = society.replace("society", "business")
        self.request(society, status=401)
        self.request(business, status=401)
        self.request(society.replace("Oak", "Absent"), self.user, status=404)
        self.rule("role:leader", "society", {"reports.post": "allow"}, "Future")
        self.request(society.replace("Oak", "Future"), self.user, status=404)
        self.assertEqual(self.request("/api/profiles", self.user)["directory"], [
            {"entity": "Oak", "kind": kind, "logo": False} for kind in ("business", "society")])
        settings = "/api/admin/showcase"
        target = {"entity": "Oak", "kind": "business"}
        self.request(settings, self.host, target | {"metrics": ["income"]})
        selected = self.request("/api/showcase")
        self.assertEqual(selected, target | {"metrics": [{"label": "Total income", "value": 10}]})
        users = [self.host, self.user]
        for role in ("guest", "leader", "parliament"):
            account = {"username": "Test"+role, "password": self.password, "role": role}
            self.request("/api/admin/accounts", self.host, account)
            users.append(self.login(account["username"]))
        for cookie in users:
            self.assertEqual(self.request(business+"&metrics=balance&metrics=transactions", cookie), selected)
            self.assertEqual(self.request(society, cookie), {"entity": "Oak", "kind": "society", "metrics": []})
            if cookie != self.host:
                self.request("/api/analytics?kind=business&entity=Oak", cookie, status=403)
        self.request(settings, self.host, target | {"metrics": []})
        self.assertEqual(self.request(business, users[2]), target | {"metrics": []})
        self.request(settings, self.host, target | {"kind": "society", "metrics": ["balance"]})
        self.assertEqual(self.request(society, users[2]), self.request("/api/showcase"))
        self.assertEqual(self.request(business, users[2])["metrics"], [])

    def test_business_logos_require_review_and_current_rights(self):
        self.create()
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        url = "/api/picture?type=business&entity=Oak"
        profile = "/api/entity-profile?kind=business&entity=Oak"
        owner = "/api/admin/owners"
        queue = "/api/admin/images"
        self.request(url, status=401)
        self.request(url, self.user, png, 403)
        self.request(url.replace("Oak", "Missing"), self.host, png, 404)
        self.rule("role:citizen", "society", {"business.logo": "allow"}, status=400)
        self.request(owner, self.host, {"entity": "Oak", "owner": self.uid})
        self.request(url, self.user, png)
        self.request(url, self.user, status=404)
        rid = self.request(queue, self.host)[0]["id"]
        decision = {"id": rid, "decision": "approve"}
        self.request(queue, self.user, decision, 403)
        self.request(owner, self.host, {"entity": "Oak", "owner": None})
        self.request(queue, self.host, decision, 403)
        self.rule("role:citizen", "business", {"business.logo": "allow"})
        self.request(url, self.user, png)
        self.request(queue, self.host, decision, 404)
        self.approve_one("business")
        approved = self.request(url, self.user)
        self.assertTrue(approved.startswith(b"\x89PNG"))
        self.assertNotIn("logo", self.request(profile, self.user))
        self.request("/api/admin/showcase", self.host, {"entity": "Oak", "kind": "business", "metrics": ["income"]})
        self.assertTrue(self.request(profile, self.user)["logo"])
        self.assertEqual(base64.b64decode(self.request("/api/showcase")["logo"]), approved)
        self.request(url, self.user, png)
        self.assertEqual(self.request(url, self.user), approved)
        rid = self.request(queue, self.host)[0]["id"]
        self.rule("user:"+str(self.uid), "business", {"business.logo": "deny"})
        self.request(queue, self.host, {"id": rid, "decision": "approve"}, 403)
        self.request(queue, self.host, {"id": rid, "decision": "reject"})
        self.assertEqual(self.request(url, self.user), approved)
        self.request(url, self.user, png, 403)
        self.request("/api/analytics?kind=business&entity=Oak", self.user, status=403)
        self.request(url, self.host, png)
        deletion = self.deletion({"action": "entity", "entity": "Oak", "kind": "business"})
        self.request("/api/admin/delete", self.host, deletion)
        self.assertEqual(self.request(queue, self.host), [])
        self.request(url, self.user, status=404)
        self.request(profile, self.user, status=404)

    def test_showcase_logo_follows_selected_kind_and_approval(self):
        self.create()
        path = "/api/admin/showcase"
        target = {"entity": "Oak", "kind": "society"}
        picture = "/api/picture?type=society&entity=Oak"
        public = "/api/showcase?kind=business&entity=Oak"

        def upload(color):
            data = io.BytesIO()
            Image.new("RGBA", (400, 200), color).save(data, "PNG")
            self.request(picture, self.host, data.getvalue())

        def preview():
            png = base64.b64decode(self.request(public)["logo"])
            with Image.open(io.BytesIO(png)) as img:
                self.assertEqual(img.size, (160, 80))
                return img.getpixel((0, 0))

        upload("red")
        self.request(path, self.host, target | {"metrics": ["income"]})
        self.assertNotIn("logo", self.request(public))
        self.approve_one("society")
        self.assertEqual(preview(), (255, 0, 0, 255))
        self.request(picture, status=401)
        upload("blue")
        self.assertEqual(preview(), (255, 0, 0, 255))
        self.approve_one("society")
        self.assertEqual(preview(), (0, 0, 255, 255))
        self.request(path, self.host, target | {"metrics": []})
        self.assertEqual(self.request(public), {})
        self.request(path, self.host, target | {"kind": "business", "metrics": ["income"]})
        self.assertNotIn("logo", self.request(public))

    def test_showcase_only_exposes_selected_numeric_values(self):
        self.create()
        path = "/api/admin/showcase"
        data = {"entity": "Oak", "kind": "business", "metrics": ["income"]}
        self.assertEqual(self.request("/api/showcase"), {})
        self.request(path, status=401)
        self.request(path, self.user, status=403)
        self.request(path, self.user, data, 403)
        self.assertEqual(len(self.request(path, self.host)["choices"]), 2)
        for key in ("filename", "sender", "PopulationCount"):
            self.request(path, self.host, data | {"metrics": [key]}, 400)
        self.request(path, self.host, data)
        expected = data | {"metrics": [{"label": "Total income", "value": 10}]}
        self.assertEqual(self.request("/api/showcase?kind=society&metrics=balance"), expected)
        self.request("/api/import?entity=Oak&kind=business&filename=next-day101.zip", self.host, later(101, 100))
        # The later report revises the previous terminal hour and includes a tax payment.
        expected["metrics"][0]["value"] = 13
        self.assertEqual(self.request("/api/showcase"), expected)
        tables = {k: [] for k in STATISTICS}
        tables["stats"] = [(2400, 100, 1, .5, 1, .4, 1, 2, 10, 5, "", "", 1, 2, 3)]
        self.request("/api/import?entity=Oak&kind=society&filename=stats-day100.zip", self.host, archive(tables))
        society = data | {"kind": "society", "metrics": ["balance", "PopulationCount"]}
        self.request(path, self.host, society)
        other = society | {"metrics": [{"label": "Latest balance", "value": 110},
                                        {"label": "Population", "value": 5}]}
        self.assertIn(self.request("/api/showcase"), (expected, other))
        self.request(path, self.host, data | {"metrics": []})
        self.assertEqual(self.request("/api/showcase"), other)
        self.request(path, self.host, society | {"metrics": []})
        self.assertEqual(self.request("/api/showcase"), {})

    def deletion(self, target):
        info = self.request("/api/admin/delete/preview", self.host, target)
        return target | {"revision": info["revision"], "confirm": info["confirm"]}

    def test_host_delete_is_scoped_confirmed_and_atomic(self):
        self.create()
        url = "/api/admin/delete"
        target = {"action": "entity", "entity": "Oak", "kind": "society"}
        business = target | {"kind": "business"}
        self.request("/api/admin/owners", self.host, {"entity": "Oak", "owner": self.uid})
        self.rule("role:citizen", "society", {"reports.view": "allow"})
        self.rule("role:citizen", "business", {"reports.view": "allow"})
        self.request("/api/business/society", self.user, {"entity": "Oak", "society": "Oak"})
        self.request("/api/seedlings", self.user, {"profile": {"name": "Elm",
                     "businesses": [{"business": "Oak", "role": "Cashier"}]}})
        for endpoint in (url, url+"/preview"):
            self.request(endpoint, body=target, status=401)
            self.request(endpoint, self.user, target, 403)
        self.request("/api/admin/showcase", self.host, target | {"metrics": ["balance"]})
        body = self.deletion(target)
        self.request(url, self.host, body | {"confirm": "oak"}, 400)
        self.request(url, self.host, body | {"kind": "business"}, 409)
        self.request(url, self.host, body | {"id": 1}, 400)
        self.request("/api/import?entity=Oak&kind=society&filename=next-day101.zip", self.host, later(101, 100))
        self.request(url, self.host, body, 409)
        self.assertEqual(len(self.request("/api/entities", self.user)), 2)
        body = self.deletion(target)
        self.request(url, self.host, body)
        self.request(url, self.host, body, 404)
        self.assertEqual(self.request("/api/showcase"), {})
        self.assertEqual(self.request("/api/profiles", self.host)["societies"], [])
        profile = self.request("/api/profiles", self.user)
        self.assertTrue(profile["businesses"][0]["mine"])
        self.assertIsNone(profile["businesses"][0]["society"])
        self.assertFalse(profile["businesses"][0]["restricted"])
        self.assertEqual(self.request("/api/entities", self.user)[0]["entity_kind"], "business")
        self.assertEqual([r["kind"] for r in self.request("/api/admin", self.host)["rules"]], ["business"])
        self.request(url, self.host, self.deletion(business))
        self.assertEqual(self.request("/api/profiles", self.user)["seedlings"], profile["seedlings"])
        self.assertEqual(self.request("/api/profiles", self.host)["businesses"], [])
        self.assertEqual(self.request("/api/admin", self.host)["rules"], [])
        with closing(connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM raw_transactions").fetchone()[0], 0)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_delete_import_refreshes_older_metrics_and_preserves_parent(self):
        self.create()
        url = "/api/admin/delete"
        target = {"action": "report", "entity": "Oak", "kind": "business"}
        info = self.request("/api/analytics?entity=Oak&kind=business", self.host)
        first = target | {"id": info["coverage"][0]["id"]}
        self.request(url+"/preview", self.host, first | {"kind": "society"}, 404)
        self.request(url+"/preview", self.host, target, 400)
        newer = self.request("/api/import?entity=Oak&kind=business&filename=b-day200.zip", self.host, finance(200))
        self.request("/api/admin/showcase", self.host, target | {"metrics": ["income"]})
        self.assertEqual(self.request("/api/showcase")["metrics"][0]["value"], 20)
        body = self.deletion(first)
        self.assertEqual(body["confirm"], "a-day100.zip")
        self.request(url, self.host, body | {"confirm": "Oak"}, 400)
        self.request(url, self.user, body, 403)
        self.request(url, self.host, body)
        self.assertEqual(self.request("/api/showcase")["metrics"][0]["value"], 10)
        self.request(url, self.host, self.deletion(target | {"id": newer["id"]}))
        self.assertEqual(self.request("/api/showcase"), {})
        self.assertEqual(self.request("/api/profiles", self.host)["businesses"][0]["name"], "Oak")
        self.assertEqual(len(self.request("/api/entities", self.host)), 1)
        self.request(url, self.host, self.deletion(target | {"action": "entity"}))
        self.assertEqual(self.request("/api/profiles", self.host)["businesses"], [])

    def test_delete_logo_only_society_and_rollback_failure(self):
        self.create()
        url = "/api/admin/delete"
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.request("/api/picture?type=society&entity=Mistake", self.host, base64.b64decode(png))
        self.approve_one("society")
        self.request("/api/picture?type=society&entity=Mistake", self.host, base64.b64decode(png))
        target = {"action": "entity", "entity": "Mistake", "kind": "society"}
        self.request(url, self.host, self.deletion(target))
        self.request("/api/picture?type=society&entity=Mistake", self.host, status=404)
        self.assertEqual(self.request("/api/admin/images", self.host), [])
        with closing(connect(self.path)) as db:
            db.execute("""CREATE TRIGGER fail_delete BEFORE DELETE ON reports
                          BEGIN SELECT RAISE(ABORT,'Test rollback'); END""")
        self.request(url, self.host, self.deletion(target | {"entity": "Oak"}), 500)
        info = self.request("/api/analytics?entity=Oak&kind=society", self.host)
        self.assertEqual(info["finance"]["income"], 10)

    def test_setup_locked_and_host_recovery(self):
        self.assertFalse(self.request("/api/session")["ready"])
        for path in ("/api/entities", "/api/rows", "/api/export", "/api/analytics", "/api/admin",
                     "/api/update", "/download/install.sh"):
            self.request(path, status=401)
        self.request("/api/import", body=b"", status=401)
        self.request("/api/admin/accounts", body={}, status=401)
        self.request("/api/login", body={}, status=503)
        self.assertIn(b"Host setup required", self.request("/"))
        self.create()
        self.assertEqual(len(self.request("/api/entities", self.host)), 2)
        self.assertIn(b"Manage access", self.request("/", self.host))
        with closing(connect(self.path)) as db:
            with self.assertRaises(ValueError):
                auth.setup_host(db, "Other", self.password)
            auth.setup_host(db, "Owner", secrets.token_urlsafe(24), reset=True)
        self.request("/api/entities", self.host, status=401)

    def test_logo_home_links(self):
        self.assertIn(b'href="/" aria-label="SSM home"><img src="/brand/ssm.svg"', self.request("/"))
        self.create()
        self.assertIn(b'href="/" aria-label="SSM home"><img src="/brand/ssm.svg"', self.request("/", self.host))

    @patch.object(deploy, "latest", return_value="a"*40)
    @patch.object(deploy, "REVISION", "b"*40)
    def test_deployment_is_host_only_pinned_and_single_use(self, latest):
        self.create()
        url = "/api/deployment"
        body = {"target": "a"*40}
        self.request(url, body=body, status=401)
        self.request(url, self.user, status=403)
        self.request(url+"/status", self.user, status=403)
        self.request(url, self.user, body, 403)
        self.request(url, self.host, body, 403, Origin="https://unrelated.invalid")
        latest.assert_not_called()
        details = self.request(url, self.host)
        self.assertTrue(details["available"])
        self.assertFalse(details["online"])
        self.request(url, self.host, body, 400)
        with closing(connect(self.path)) as db:
            with db:
                db.execute("UPDATE deployment SET heartbeat=unixepoch()")
            self.request(url, self.host, {"target": "main"}, 400)
            self.request(url, self.host, {"target": "c"*40}, 400)
            self.assertEqual(self.request(url, self.host, body, 202)["stage"], "queued")
            self.request(url, self.host, body, 400)
            self.assertEqual(deploy.claim(db), body["target"])
            self.assertIsNone(deploy.claim(db))
            deploy.report(db, body["target"], "success")
            self.assertFalse(self.request(url+"/status", self.host)["active"])
            latest.return_value = "b"*40
            self.assertFalse(self.request(url, self.host)["available"])
            self.request(url, self.host, {"target": "b"*40}, 400)

    def test_public_demo_never_uses_a_live_session(self):
        self.create()
        self.assertIn(b'href="/demo/">Explore demo', self.request("/"))
        self.request("/demo", status=302)
        page = self.request("/demo/")
        for asset in ("sections.css", "charts.js", "healthcare.js", "scheduler.js", "sections.js"):
            self.assertIn(f'="{asset}"'.encode(), page)
            self.assertTrue(self.request("/demo/"+asset))
            self.request("/"+asset, status=401)
        with patch.object(auth, "current", side_effect=AssertionError("Demo consulted live auth")):
            player = self.request("/demo/api/session")
            self.assertEqual(self.cookie_header, "")
            self.assertEqual(player["user"]["role"], "guest")
            self.assertEqual(self.request("/demo/api/session", self.host), player)
            self.assertEqual(len(self.request("/demo/api/profiles")["seedlings"]), 2)
            self.assertEqual(len(self.request("/demo/api/entities")), 2)
            self.request("/demo/api/analytics?entity=Oak&kind=business", status=403)
            self.request("/demo/api/login", body={}, status=403)
            self.request("/demo/api/logout", self.host, {}, 403)
            self.request("/demo/api/seedlings", body={}, status=403)
            self.request("/demo/api/admin/backups", status=403)
            self.request("/demo/api/admin/backups/download", self.host, {}, 403)
            self.request("/demo/api/admin", self.host, status=403)
        self.assertIsNone(self.request("/api/session")["user"])
        self.assertEqual(self.request("/api/session", self.host)["user"]["role"], "host")
        for route in ("profiles", "entities", "analytics", "admin/backups"):
            self.request("/api/"+route, status=401)
        self.request("/api/admin/backups/download", body={}, status=401)

    def test_isolated_example_world(self):
        self.create()
        guest = self.member | {"role": "guest", "username": "Visitor", "email": ""}
        self.request("/api/admin/accounts", self.host, guest)
        cookie = self.login("Visitor")
        self.assertEqual(self.request("/api/entities", cookie), [])
        player = self.request("/demo/api/session", cookie)
        self.assertEqual(player["user"]["role"], "guest")
        self.assertEqual(player["postTargets"], [])
        self.assertEqual(self.request("/demo/api/session", self.host), player)
        self.assertEqual(self.request("/demo/api/session"), player)
        self.assertEqual(self.request("/api/session", cookie)["user"]["username"], "Visitor")
        data = self.request("/demo/api/profiles", cookie)
        self.assertEqual(self.request("/demo/api/profiles"), data)
        self.assertEqual(len(data["seedlings"]), 2)
        self.assertFalse(data["businesses"][0]["editLogo"])
        self.assertFalse(data["businesses"][0]["edit"])
        self.assertEqual(len(data["seedlings"][0]["profile"]["schedules"]), 7)
        self.assertEqual(len(data["directory"]), 2)
        self.assertNotIn("Oak", json.dumps(data))
        town = "?entity=Willow+Basin&kind=society"
        shop = "?entity=Fern+%26+Field+Apothecary&kind=business"
        self.assertEqual(len(self.request("/demo/api/analytics"+town)["society"]["series"]), 90)
        self.assertTrue(self.request("/demo/api/healthcare"+town)["supplies"])
        self.assertTrue(self.request("/demo/api/entity-profile"+shop)["metrics"])
        self.assertEqual(self.request("/demo/api/chart-transactions"+shop+"&day=200&metric=net")["count"], 5)
        self.assertIn(b"Local Delivery", self.request("/demo/api/export"+shop+"&table=transactions"))
        self.assertEqual(len(self.request("/demo/api/rows"+shop+"&table=transactions&category=Business+Tax")), 90)
        self.request("/demo/api/analytics?entity=Oak&kind=society", self.host, status=403)
        self.request("/api/analytics"+shop, cookie, status=403)
        self.request("/demo/api/admin/backups", self.host, status=403)
        for path in ("seedlings", "import", "password", "admin/backups", "admin/accounts"):
            self.request("/demo/api/"+path, self.host, {}, status=403)
        self.assertEqual(self.request("/api/profiles", cookie)["seedlings"], [])
        self.assertEqual({e["entity"] for e in self.request("/api/entities", self.host)}, {"Oak"})

    def test_database_backup_is_host_only_verified_and_restorable(self):
        self.create()
        url = "/api/admin/backups"
        download = url + "/download"
        self.request(url, status=401)
        self.request(url, self.user, status=403)
        self.request(url, self.user, {}, 403)
        self.request(url, self.host, {}, 403, Origin="https://other.example")
        self.assertEqual(self.request(url, self.host), [])
        self.request("/api/seedlings", self.user, {"profile": {"name": "Fern"}})
        info = self.request(url, self.host, {})
        self.assertEqual(self.request(url, self.host), [info])
        self.assertGreater(info["size"], 0)
        payload = {"name": info["name"], "password": self.password}
        self.request(download, self.user, payload, 403)
        self.request(download, self.host, payload | {"password": "incorrect"}, 403)
        for invalid in ("../db.sqlite3", "pre-deploy-20261225T071544996442Z.sqlite3", "../"+info["name"]):
            self.request(download, self.host, payload | {"name": invalid}, 400)
        self.request("/api/seedlings", self.user, {"profile": {"name": "After"}})
        contents = self.request(download, self.host, payload)
        self.assertEqual(len(contents), info["size"])
        restored = self.path.parent / "restore.sqlite3"
        restored.write_bytes(contents)
        with closing(sqlite3.connect(restored)) as copy:
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(copy.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
            self.assertEqual(copy.execute("SELECT count(*) FROM deployment").fetchone()[0], 0)
            self.assertEqual(copy.execute("SELECT count(*) FROM reports").fetchone()[0], 2)
            self.assertEqual(copy.execute("SELECT count(*) FROM seedlings").fetchone()[0], 1)
            self.assertEqual(copy.execute("SELECT count(*) FROM accounts").fetchone()[0], 2)
            deploy.initialize(copy)
            self.assertFalse(deploy.status(copy)["active"])
        self.assertEqual(len(self.request("/api/profiles", self.user)["seedlings"]), 2)

    def test_transaction_permissions_follow_entity_role_and_account(self):
        self.create()
        role, person = "role:citizen", f"user:{self.uid}"
        sender, recipient = "transactions.sender", "transactions.recipient"
        self.rule(role, "business", {sender: "allow", recipient: "allow"})
        self.assertEqual(self.request("/api/profiles", self.user)["businesses"], [])
        self.assertEqual(self.request("/api/entities", self.user), [])
        base = "?entity=Oak&kind=business"
        raw = base + "&table=transactions"
        point = base + "&day=100&metric=net"
        for path in ("/api/analytics"+base, "/api/rows"+raw, "/api/export"+raw,
                     "/api/chart-transactions"+point):
            self.request(path, self.user, status=403)

        self.request("/api/import?entity=Oak&kind=business&filename=next-day101.zip",
                     self.host, later(101, 100))
        self.rule(role, "society", {"reports.view": "allow"})
        self.rule(role, "business", {"reports.view": "allow"})

        def check(cookie, fields, kind="business"):
            def get(url):
                return self.request(url.replace("kind=business", "kind="+kind), cookie)
            rows = get("/api/rows"+raw+"&sender=true&recipient=true")
            chart = get("/api/chart-transactions"+point)["items"]
            export = csv.DictReader(get("/api/export"+raw).decode().splitlines())
            allowed = set(fields)
            keys = {"sender", "recipient"}
            self.assertEqual(set(export.fieldnames) & keys, allowed)
            self.assertEqual(len(rows), 4 if kind == "business" else 2)
            for row in [*rows, *chart, *export]:
                self.assertEqual(row.keys() & keys, allowed)
            for field, value in (("sender", "Buyer"), ("recipient", "Shop")):
                self.assertEqual(chart[0].get(field), value if field in allowed else None)
            empty = get("/api/export"+raw+"&start=999999").decode().splitlines()
            self.assertEqual(len(empty), 1)
            self.assertEqual(set(empty[0].split(",")) & keys, allowed)
            data = get("/api/analytics"+base)["finance"]
            expected = {0: set(), 1: {fields[0]+"s"} if fields else set(), 2: {"counterparties"}}
            self.assertEqual(data.keys() & {"senders", "recipients", "counterparties"}, expected[len(fields)])
            if kind == "business":
                self.assertEqual((data["income"], data["expenditure"]), (13, 4))
            for field, value in (("sender", "Buyer"), ("recipient", "Worker")):
                if value == "Worker" and kind != "business":
                    continue
                matches = get("/api/rows"+raw+"&q="+value.lower())
                csv_lines = get("/api/export"+raw+"&q="+value).decode().splitlines()
                self.assertEqual(bool(matches), field in allowed)
                self.assertEqual(len(csv_lines)-1, len(matches))
                if field not in allowed:
                    self.assertNotIn(value, json.dumps([data, rows, chart]))
            return data

        check(self.user, (), "society")
        check(self.user, ("sender", "recipient"))
        self.rule(person, "business", {recipient: "deny"})
        self.assertEqual(check(self.user, ("sender",))["senders"], [
            {"sender": "Buyer", "events": 3, "income": 13}])
        self.rule(person, "business", {sender: "deny", recipient: "inherit"})
        self.assertEqual(check(self.user, ("recipient",))["recipients"], [
            {"recipient": "Worker", "events": 1, "expenditure": 4}])
        self.rule(role, "business", {recipient: "deny"})
        check(self.user, ())
        check(self.host, ("sender", "recipient"))
        self.rule(person, "business", {recipient: "allow"})
        check(self.user, ("recipient",))
        self.rule(person, "business", {"reports.view": "deny"})
        self.request("/api/export"+raw, self.user, status=403)

    def test_category_filters_match_search_csv_and_chart_pages(self):
        self.create()
        self.rule("role:citizen", "business", {"reports.view": "allow", "transactions.sender": "allow"})
        tx = [(4800, 200, "in", 5, "Sale", "Buyer", "Private", "Widget", 1, "completed")]*26
        tx += [(4800, 200, "out", 4, "Sale Tax", "Shop", "Private", "", "", "completed"),
               (4800, 200, "out", 3, "Fees & Tax", "Shop", "Private", "", "", "completed"),
               (4800, 200, "in", 1, "", "Buyer", "Private", "", "", "completed")]
        data = archive({"transactions": tx, "balance": [(4800, 200, 124, 131, 7)],
                        "categories": [("Sale", 130, 0), ("Sale Tax", 0, 4), ("Fees & Tax", 0, 3), ("", 1, 0)]})
        self.request("/api/import?entity=Oak&kind=business&filename=filters-day200.zip", self.host, data)
        scope = "?entity=Oak&kind=business"
        raw = scope + "&table=transactions&start=4800&end=4800"
        rows = "/api/rows" + raw
        chart = "/api/chart-transactions" + scope + "&day=200&metric=net"
        selected = "&category=Sale&category=Fees+%26+Tax"
        self.request(rows.replace("business", "society")+selected, self.user, status=403)
        self.request(rows.replace("transactions", "balance")+selected, self.user, status=400)
        self.assertEqual(len(self.request(rows, self.user)), 29)
        self.assertEqual(len(self.request(rows+"&category=Sale", self.user)), 26)
        self.assertEqual(len(self.request(rows+"&category=", self.user)), 1)
        self.assertEqual(self.request(rows+"&category=Tax", self.user), [])
        self.assertEqual(self.request(rows+selected+"&q=Private", self.user), [])
        filtered = self.request(rows+selected, self.user)
        self.assertEqual(len(filtered), 27)
        self.assertEqual(self.request(rows+selected+"&limit=5&offset=25", self.user), filtered[25:])
        self.assertEqual(self.request(rows+selected+"&q=Shop", self.user), [filtered[-1]])
        exported = self.request("/api/export"+raw+selected+"&q=Shop", self.user)
        csv_rows = list(csv.DictReader(exported.decode().splitlines()))
        self.assertEqual([r["category"] for r in csv_rows], ["Fees & Tax"])
        self.assertNotIn("recipient", csv_rows[0])
        self.assertEqual(set(self.request(chart, self.user)["categories"]), {"", "Sale", "Sale Tax", "Fees & Tax"})
        page = self.request(chart+selected, self.user)
        self.assertEqual((page["count"], page["income"], page["expenditure"]), (27, 130, 3))
        self.assertEqual(len(page["items"]), 25)
        tail = self.request(chart+selected+"&offset=25", self.user)
        self.assertEqual([r["category"] for r in tail["items"]], ["Sale", "Fees & Tax"])
        self.assertNotIn("recipient", tail["items"][0])
        self.assertEqual(self.request(chart.replace("net", "expenditure")+selected, self.user)["count"], 1)
        self.assertEqual(self.request(chart+"&category=Missing", self.user)["count"], 0)

    def test_chart_transactions_scope_and_reconciliation(self):
        self.create()
        base = "/api/chart-transactions?entity=Oak&kind=business&day=100&metric="
        self.request(base+"income", status=401)
        self.request("/charts.js", status=401)
        self.assertIn(b"dayTicks", self.request("/charts.js", self.user))
        self.rule("role:citizen", "business", {"reports.post": "allow"})
        self.request(base+"net", self.user, status=403)
        self.rule("role:citizen", "business", {"reports.view": "allow"})
        self.request(base.replace("business", "society")+"net", self.user, status=403)
        self.request(base+"unknown", self.host, status=400)
        self.request(base+"income&offset=-1", self.host, status=400)
        self.request(base.replace("day=100", "day=-1")+"net", self.host, status=400)
        self.request("/api/import?entity=Oak&kind=business&filename=next-day101.zip",
                     self.host, later(101, 100))
        # Two identical sales and a revision at the older export's last hour.
        for metric in ("income", "events", "net", "closing_balance"):
            result = self.request(base+metric, self.user)
            self.assertEqual((result["count"], result["income"], result["expenditure"]), (3, 13, 0))
            self.assertEqual([r["amount"] for r in result["items"]], [5, 5, 3])
            self.assertEqual(result["items"][0]["resource"], "Widget")
        self.assertEqual(self.request(base+"expenditure", self.user)["items"], [])
        next_day = base.replace("day=100", "day=101")
        self.assertEqual(self.request(next_day+"income", self.user)["count"], 0)
        wage = self.request(next_day+"expenditure", self.user)
        self.assertEqual(wage["expenditure"], 4)
        self.assertNotIn("recipient", wage["items"][0])
        self.rule("role:citizen", "business", {"transactions.recipient": "allow"})
        wage = self.request(next_day+"expenditure", self.user)
        self.assertEqual(wage["items"][0]["recipient"], "Worker")
        self.rule("role:citizen", "business", {"reports.view": "deny"})
        self.request(next_day+"income", self.user, status=403)

    def test_chart_day_boundaries_and_paging(self):
        self.create()
        amounts = list(range(1, 29))
        tx = [(4823, 200, "in", n, "Sale", "Buyer", "Shop", "", "", "completed") for n in amounts]
        tx += [(4800, 200, "out", 10, "Wage", "Shop", "Clerk", "", "", "completed"),
               (4824, 201, "in", 8, "Sale", "Buyer", "Shop", "", "", "completed")]
        data = archive({"transactions": tx, "categories": [("Wage", 0, 10), ("Sale", sum(amounts)+8, 0)],
                        "balance": [(4800, 200, 90, 0, 10), (4823, 200, 496, 406, 0), (4824, 201, 504, 8, 0)]})
        self.request("/api/import?entity=Oak&kind=society&filename=page-day201.zip", self.host, data)
        path = "/api/chart-transactions?entity=Oak&kind=society&day=200&metric="
        first = self.request(path+"closing_balance", self.host)
        second = self.request(path+"closing_balance&offset=25", self.host)
        self.assertEqual((first["count"], first["income"], first["expenditure"]), (29, 406, 10))
        self.assertEqual(len(first["items"]), 25)
        self.assertEqual([r["amount"] for r in first["items"]+second["items"]],
                         sorted(amounts+[10], reverse=True))
        self.assertEqual(self.request(path+"expenditure", self.host)["count"], 1)
        self.assertEqual(self.request(path+"income", self.host)["count"], 28)

    def test_healthcare_last_snapshots_and_daily_flows(self):
        self.create()
        tables = {k: [] for k in STATISTICS}
        tables["needs"] = [(2400, 100, "Food", .3, 4), (2400, 100, "Rest", .6, 0),
                           (2405, 100, "Food", .45, 1), (2424, 101, "Rest", .65, 0)]
        tables["resources"] = [(2400, 100, "stock", "Bandage", 90),
                               (2401, 100, "stock", "Bandage", 7),
                               (2402, 100, "made", "Bandage", 8),
                               (2403, 100, "used", "Bandage", 3),
                               (2403, 100, "used", "Bandage", 3),
                               (2404, 100, "used", "Treated Wood", 1000),
                               (2424, 101, "stock", "Oxygen Mask", 4),
                               (2426, 101, "decayed", "Bandage", 2)]
        tables["skills"] = [(2400, 100, "Medicine", 5, 1, 3),
                            (2424, 101, "First Aid", 7, 3, 5), (2424, 101, "Cooking", 30, 2, 6)]
        tables["mood_reasons"] = [(2400, 100, "CharacterHealth", -5, 9),
                                  (2401, 100, "CharacterHealth", -2.5, 4),
                                  (2424, 101, "Activities", -1, 1)]
        self.request("/api/import?entity=Oak&kind=society&filename=stats-day101.zip", self.host, archive(tables))
        url = "/api/healthcare?entity=Oak&kind=society"
        self.request(url, status=401)
        self.request("/healthcare.js", status=401)
        self.rule("role:citizen", "society", {"reports.post": "allow"})
        self.request(url, self.user, status=403)
        self.rule("role:citizen", "society", {"reports.view": "allow"})
        data = self.request(url, self.user)
        self.assertEqual(data["stock_hour"], 2424)
        self.assertEqual(data["supplies"], [{"Supply": "Bandage", "Used": 6, "Made": 8, "Decayed": 2},
                                            {"Supply": "Oxygen Mask", "Stock": 4}])
        self.assertEqual(data["days"][0]["items"]["Bandage"]["Stock"], 7)
        self.assertEqual(data["days"][0]["used"], {"Bandage": 6, "Treated Wood": 1000})
        self.assertEqual(data["days"][1]["used"], {})
        self.assertEqual(data["days"][0]["activity_hours"], 3)
        self.assertEqual(data["days"][1]["activity_hours"], 1)
        self.assertEqual(data["days"][0]["needs_hour"], 2405)
        self.assertEqual(data["days"][0]["needs"], {"Food": {"satisfaction": .45, "crises": 1}})
        self.assertEqual(data["days"][1]["needs"], {"Rest": {"satisfaction": .65, "crises": 0}})
        partial = self.request(url+"&start=2400&end=2402", self.user)["days"]
        self.assertEqual(partial[0]["needs"]["Food"]["crises"], 4)
        self.assertEqual(partial[0]["used"], {})
        self.assertEqual(data["days"][0]["MoodImpact"], -2.5)
        self.assertEqual(data["days"][0]["HealthThoughts"], 4)
        self.assertIsNone(data["days"][1]["MoodImpact"])
        self.assertEqual([s["skill"] for s in data["skills"]], ["First Aid"])
        first = self.request(url+"&end=2423", self.user)
        self.assertEqual(first["stock_hour"], 2401)
        self.assertEqual(first["supplies"][0]["Stock"], 7)
        self.assertEqual(first["skills"][0]["skill"], "Medicine")
        empty = self.request(url+"&start=2500", self.user)
        self.assertEqual(empty["days"], [])
        self.assertEqual(empty["sellers"], [])
        self.request(url+"&start=2500&end=2400", self.user, status=400)

    def test_healthcare_gross_units_by_authorized_seller(self):
        self.create()
        url = "/api/healthcare?entity=Oak&kind=society"
        business = url.replace("society", "business")
        # Repeated purchases are real occurrences. Shipping, tax, cancellation,
        # non-medical sales and outgoing purchases do not increase units sold.
        tx = [(4800, 200, "in", 10, "Item Purchase", "A", "B", "Bandage", 7, "completed")]*2
        tx += [(4800, 200, "in", 12, "Item Purchase", "A", "B", "Cold Compress", "", "completed"),
               (4800, 200, "out", 6, "Item Purchase", "A", "B", "Antibiotics", 2, "completed"),
               (4800, 200, "in", 2, "Export Tax", "A", "B", "Bandage", 7, "completed"),
               (4800, 200, "in", 2, "Local Delivery", "A", "B", "Bandage", 7, "completed"),
               (4800, 200, "in", 5, "Item Purchase", "A", "B", "First Aid Manual", 3, "completed"),
               (4800, 200, "in", 4, "Item Purchase", "A", "B", "Bandage", 7, "cancelled")]
        payload = archive({"transactions": tx, "categories": [("Item Purchase", 41, 6),
                           ("Export Tax", 2, 0), ("Local Delivery", 2, 0)],
                           "balance": [(4800, 200, 139, 45, 6)]})
        path = "/api/import?entity=Oak&kind=business&filename=finance-day200.zip"
        self.request(path, self.host, payload)
        self.request(path, self.host, payload)
        self.request("/api/business/society", self.host, {"entity": "Oak", "society": "Oak"})
        self.rule("role:citizen", "society", {"reports.view": "allow"})
        self.rule("role:citizen", "business", {"reports.post": "allow"})
        restricted = self.request(url, self.user)
        self.assertEqual(len(restricted["sellers"]), 1)
        self.assertEqual(restricted["sellers"][0]["Sold"], 0)
        self.assertEqual(restricted["supplies"], [])
        self.assertTrue(restricted["days"][0]["finance"])
        self.assertEqual(restricted["days"][0]["sales"], [])
        self.request(business, self.user, status=403)
        self.rule("role:citizen", "business", {"reports.view": "allow"})
        visible = self.request(url, self.user)
        seller = visible["sellers"][1]
        self.assertEqual((seller["Sold"], seller["Sales"], seller["Revenue"], seller["MissingQty"]),
                         (14, 3, 32, 1))
        self.assertEqual([s["Supply"] for s in visible["supplies"]], ["Bandage", "Cold Compress"])
        self.assertEqual(visible["days"][-1]["items"]["Bandage"]["Sold"], 14)
        self.assertNotIn("Sold", visible["supplies"][1])
        self.assertEqual(self.request(business, self.user)["sellers"], [seller])
        self.assertEqual(self.request(business+"&end=4799", self.user)["supplies"], [])
        self.assertEqual(self.request(business+"&start=4800", self.user)["sellers"][0]["Sold"], 14)
        self.request("/api/business/society", self.host, {"entity": "Oak", "society": None})
        self.assertEqual(self.request(url, self.user)["supplies"], [])

    def test_view_scope_and_overrides(self):
        self.create()
        self.assertEqual(self.request("/api/entities", self.user), [])
        self.rule("role:citizen", "society", {"reports.view": "allow"})
        self.assertEqual([r["entity_kind"] for r in self.request("/api/entities", self.user)], ["society"])
        for api in ("analytics", "rows", "export"):
            url = f"/api/{api}?entity=Oak&table=transactions&kind="
            self.request(url+"society", self.user)
            self.request(url+"business", self.user, status=403)
        self.request("/api/import?entity=Oak&kind=society", self.user, finance(101), 403)
        personal = f"user:{self.uid}"
        self.rule(personal, "society", {"reports.view": "deny"})
        self.assertEqual(self.request("/api/entities", self.user), [])
        self.rule(personal, "society", {"reports.view": "inherit"})
        self.assertEqual(len(self.request("/api/entities", self.user)), 1)
        self.rule(personal, "business", {"reports.view": "allow"})
        self.assertEqual(len(self.request("/api/entities", self.user)), 2)
        self.rule(personal, "business", {"reports.view": "deny", "unknown": "allow"}, status=400)
        self.assertEqual(len(self.request("/api/entities", self.user)), 2)

    def test_post_only_and_preapproval(self):
        self.create()
        self.rule("role:citizen", "business", {"reports.post": "allow"}, "Harbor")
        url = "/api/import?filename=z-day100.zip&entity=Harbor&kind="
        self.request(url+"society", self.user, finance(100), 403)
        self.assertEqual(self.request(url+"business", self.user, finance(100)), {"status": "accepted"})
        self.assertEqual(self.request("/api/entities", self.user), [])
        self.assertEqual(len(self.request("/api/entities", self.host)), 3)
        self.request("/api/analytics?entity=Harbor&kind=business", self.user, status=403)
        self.rule(f"user:{self.uid}", "business", {"reports.post": "deny"}, "Harbor")
        self.request(url+"business", self.user, finance(100), 403)
        self.rule(f"user:{self.uid}", "society", {"reports.post": "allow"}, "Harbor")
        self.request(url+"society", self.user, finance(100))

    def test_host_boundary_and_disable(self):
        self.create()
        self.request("/api/admin", self.user, status=403)
        for path in ("rules", "accounts"):
            self.request("/api/admin/"+path, self.user, {}, 403)
        self.request("/api/admin/accounts", self.host, dict(self.member, role="host"), 400)
        self.request("/api/admin/accounts", self.host, dict(self.member, username="Other"), 400)
        admin = self.request("/api/admin", self.host)
        self.assertEqual(admin["roles"], list(auth.ROLES))
        self.assertNotIn("password", json.dumps(admin))
        self.request("/api/admin/accounts", self.host, dict(self.member, password="", id=self.uid, enabled=False))
        self.request("/api/entities", self.user, status=401)
        self.request("/api/login", body={"identity": "Bee", "password": self.password}, status=401)

    def test_session_and_origin(self):
        self.create()
        self.request("/api/logout", self.host, {}, 403, Origin="https://other.invalid")
        self.request("/api/logout", self.host, {}, 403, **{"X-SSM-Request": ""})
        self.request("/api/logout", self.host, {})
        self.request("/api/admin", self.host, status=401)
        new = secrets.token_urlsafe(24)
        self.request("/api/password", self.user, {"current": self.password, "password": new})
        self.request("/api/entities", self.user, status=401)
        self.login("bee", new)
        limiter = auth.LoginLimiter()
        for _ in range(10):
            limiter.check("local", "bee")
        with self.assertRaises(auth.AuthError) as caught:
            limiter.check("local", "bee")
        self.assertEqual(caught.exception.status, 429)
