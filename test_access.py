"""Black-box access checks with temporary accounts and synthetic reports."""
from contextlib import closing
import base64
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch

import ssm_auth as auth
import ssm_deploy as deploy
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

    def test_private_seedlings_and_pictures(self):
        self.create()
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        raw = base64.b64decode(png)
        self.request("/api/profiles", status=401)
        path = "/api/picture?type=avatar"
        self.request(path, self.user, b"<svg/>", 400)
        self.request(path, self.user, raw)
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
        self.assertTrue(self.request(logo, self.host).startswith(b"\x89PNG"))
        payload = {"name": "Sprout", "age": 25, "stage": "Adult", "jobs": [{"job": "Baker"}],
                   "perks": [{"perk": "Speed"}], "skills": [{"skill": "Cooking", "level": "5"}],
                   "preferences": [{"preference": "Pie"}], "relationships": [{"name": "Bud"}],
                   "schedules": [{"activity": "Work", "day": "Daily", "start": "8", "end": "16"}]}
        for invalid in ({"age": -1}, {"name": ""}, {"jobs": [{}]}, {"id": 3}, {"skills": "bad"}):
            self.request("/api/seedlings", self.user, {"profile": payload | invalid}, 400)
        sid = self.request("/api/seedlings", self.user, {"profile": payload, "portrait": png})["id"]
        url = f"/api/picture?type=seedling&id={sid}"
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
