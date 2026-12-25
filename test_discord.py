"""Synthetic guild, signed requests and permission changes. No network required."""
from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest

from nacl.signing import SigningKey
import ssm_commands as commands
import ssm_demo
import ssm_discord as bot
import ssm_issues


class DiscordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"test.sqlite3"
        with closing(ssm_demo.open_demo()) as source:
            self.path.write_bytes(source.serialize())
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        commands.initialize(self.db)
        ssm_issues.initialize(self.db)
        self.db.execute("UPDATE accounts SET enabled=1")
        self.path.with_name("crafting-catalog.json").write_text(json.dumps(ssm_demo.crafting()))
        self.seq = 0
        self.settings = dict(app="a", guild="g", site="https://ssm.example.org")
        self.code = commands.pair(self.db, 1, "code")["code"]
        self.db.commit()

    def call(self, cmd, **args):
        self.seq += 1
        parts = cmd.split()
        op = dict(name=parts[-1], options=[dict(name=k, value=v) for k,v in args.items()])
        if len(parts)>1:
            op = dict(name=parts[0], options=[op])
        self.event = dict(id=str(self.seq), type=2, application_id="a", guild_id="g",
                          member=dict(user=dict(id="u")), data=dict(name="ssm", options=[op]))
        status, result = bot.interact(self.event, self.settings, self.path)
        self.assertEqual(status, 200)
        self.assertTrue(result["data"]["flags"] & 64)
        self.assertFalse(result["data"]["allowed_mentions"]["parse"])
        return result["data"]["content"]

    def test_access(self):
        self.assertIn("Public", self.call("help"))
        self.assertIn("Link your", self.call("reports"))
        self.assertIn("Link your", self.call("item", name="tea"))
        self.assertIn("Invalid", self.call("link", code="no"))
        self.assertIn("Linked", self.call("link", code=self.code))
        self.assertEqual(bot.interact(self.event, self.settings, self.path)[0], 409)
        self.event.update(guild_id="other")
        self.assertEqual(bot.interact(self.event, self.settings, self.path)[0], 403)
        self.assertIn(ssm_demo.TOWN, self.call("reports"))
        for name in commands.REPORTS:
            text = self.call(name, entity=ssm_demo.TOWN, tau=7)
            self.assertIn(ssm_demo.TOWN, text)
            self.assertNotIn("Sender", text)
        self.assertIn("sold", self.call("healthcare", entity=ssm_demo.TOWN))
        self.assertIn("Cold Compress · 60 in stock · 90 to target", self.call("alerts", entity=ssm_demo.TOWN))
        self.assertIn("Bandage · 30 in stock · 20 to target", self.call("alerts", entity=ssm_demo.SHOP))
        with self.db:
            self.db.execute("DELETE FROM access_rules")
        self.assertNotIn("Cold Compress", self.call("alerts", entity=ssm_demo.TOWN))
        self.assertNotIn(ssm_demo.TOWN, self.call("economy", entity=ssm_demo.TOWN))
        self.assertIn("disconnected", self.call("unlink"))
        self.assertIn("Invalid", self.call("link", code=self.code))
        with self.db:
            code = commands.pair(self.db, 1, "code")["code"]
            self.db.execute("UPDATE discord_links SET expires=0")
        self.assertIn("Invalid", self.call("link", code=code))

    def test_skills(self):
        self.call("link", code=self.code)
        self.assertIn("#1", self.call("seedlings"))
        for name in commands.LOOKUPS:
            item = {"progression": "Brewing", "machine": "Tea Kettle"}.get(name, "Basin Tea")
            self.assertIn("TacoSeed", self.call(name, name=item))
        self.assertIn("12 × Willow Bud", self.call("materials", name="Basin Tea", quantity=3))
        self.assertIn("Skills ready", self.call("craftable", name="Basin Tea"))
        self.assertIn("own Seedlings", self.call("skill set", seedling=500, skill="Brewing", level=9))
        start = self.call("skill list", seedling=1)
        change = self.call("skill set", seedling=1, skill="Brewing", level=9)
        self.assertEqual(start, self.call("skill list", seedling=1))
        code = change.split("code:")[1]
        self.assertIn("Updated", self.call("skill confirm", code=code))
        self.assertIn("expired", self.call("skill confirm", code=code))
        self.assertIn("Brewing · L9", self.call("skill list", seedling=1))
        undo = self.call("skill undo", seedling=1)
        self.call("skill confirm", code=undo.split("code:")[1])
        self.assertEqual(start, self.call("skill list", seedling=1))
        with self.db:
            self.db.execute("UPDATE accounts SET enabled=0")
        self.assertIsNone(commands.pair_status(self.db, 1)["discord"])
        self.assertIn("Link your", self.call("seedlings"))

    def test_news(self):
        with self.db:
            ssm_issues.save(self.db, ("Test edition", "News", b"", [b""]))
        self.assertNotIn("Test edition", self.call("news", issue=1))
        with self.db:
            ssm_issues.change(self.db, {"action":"publish", "id":1})
        self.assertIn("/issues/1", self.call("news"))
        with self.db:
            ssm_issues.change(self.db, {"action":"withdraw", "id":1})
        self.assertNotIn("Test edition", self.call("news"))

    def test_gateway(self):
        seen = []

        class OtherBot(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(204)
                self.end_headers()

        def serve(handler):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            worker = threading.Thread(target=server.serve_forever, args=(0.03,), daemon=True)
            worker.start()
            self.addCleanup(server.server_close)
            self.addCleanup(worker.join)
            self.addCleanup(server.shutdown)
            return server

        key = SigningKey.generate()
        upstream = serve(OtherBot)
        gateway = serve(bot.Handler)
        gateway.settings = dict(self.settings, key=key.verify_key, route="/interactions",
                                upstream=f"127.0.0.1:{upstream.server_port}", host="localhost")
        gateway.db_path = self.path

        def send(body, status, valid=True):
            stamp = str(int(time.time()))
            signature = key.sign(stamp.encode()+body).signature.hex()
            with closing(HTTPConnection("127.0.0.1", gateway.server_port, timeout=4)) as client:
                client.request("POST", "/interactions", body, {"X-Signature-Timestamp": stamp,
                               "X-Signature-Ed25519": signature if valid else "bad"})
                response = client.getresponse()
                self.assertEqual(response.status, status)
                return response.read()

        send(b'{"type":1}', 401, False)
        self.assertEqual(json.loads(send(b'{"type":1}', 200)), {"type":1})
        self.call("news")
        self.event["id"] = "new"
        self.assertIn(b"Archive", send(json.dumps(self.event).encode(), 200))
        other = b'{"type":2, "data":{"name":"other"}}'
        send(other, 204)
        self.assertEqual(seen, [("/interactions", other)])

    def test_signature(self):
        signing = SigningKey.generate()
        now = str(int(time.time()))
        signature = signing.sign(now.encode()+b"payload").signature.hex()
        self.assertTrue(bot.signed(b"payload", now, signature, signing.verify_key))
        self.assertFalse(bot.signed(b"different", now, signature, signing.verify_key))
        self.assertFalse(bot.signed(b"payload", "1", signature, signing.verify_key))
