import io
import sqlite3
import unittest
from unittest.mock import patch

from PIL import Image
import ssm_newsroom as wire
import ssm_pitches
from seed_analytics import connect


def event(mid="100"):
    return {"channel_id": "12", "id": mid, "timestamp": "2026-12-25T12:00:00Z",
            "content": "a note", "attachments": [], "message_reference": {"type": 1, "message_id": "51"},
            "message_snapshots": [{"message": {"content": "wire story",
                "attachments": [{"url": f"https://cdn.discordapp.com/attachments/1/{n}/news.png"}
                                for n in (1, 2)]}}]}


class NewsroomTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        wire.initialize(self.db)
        buf = io.BytesIO()
        Image.new("RGB", (6, 5), "red").save(buf, "PNG")
        self.picture = buf.getvalue()

    def send(self, *events):
        return wire.relay(self.db, {"guild": "8", "entries": [
            {"desk": "unn-newswire", "event": e} for e in events]})

    @patch("ssm_newsroom.subprocess.run")
    @patch("ssm_newsroom.download")
    def test_forward_and_replay(self, download, run):
        download.return_value = self.picture
        run.return_value.stdout = b"Front page"
        self.assertEqual(self.send(event()), {"100": "imported"})
        self.assertEqual(self.send(event(), event("101")), {"100": "duplicate", "101": "duplicate"})
        self.assertEqual(download.call_count, 2)
        self.assertEqual(self.db.execute("SELECT body FROM newsroom").fetchall(), [("a note\n\nwire story",)])
        self.assertEqual(self.db.execute("SELECT transcript FROM newsroom_pages").fetchall(),
                         [("Front page",)] * 2)
        self.assertEqual(wire.relay(self.db, {"action": "cursor"})["after"], {"12": "101"})

    @patch("ssm_newsroom.subprocess.run", side_effect=OSError)
    @patch("ssm_newsroom.download")
    def test_incomplete_edition_retries_without_stalling(self, download, run):
        download.side_effect = [self.picture, OSError(), self.picture, self.picture]
        tip = {"id": "101", "channel_id": "12", "content": "direct", "timestamp": "now"}
        self.assertEqual(self.send(event(), tip), {"100": "retry", "101": "imported"})
        self.assertFalse(self.db.execute("SELECT * FROM newsroom_pages").fetchall())
        self.db.execute("UPDATE newsroom_retry SET due=0")
        self.assertEqual(wire.relay(self.db, {"action": "cursor"})["retry"], [("12", "100")])
        self.assertEqual(self.send(event()), {"100": "imported"})
        self.assertEqual(wire.relay(self.db, {"action": "cursor"}), {"after": {"12": "101"}, "retry": []})

    def test_untrusted_url_and_redacted_snapshot(self):
        bad = event()
        bad["message_snapshots"][0]["message"]["attachments"][0]["url"] = "http://localhost/private"
        self.assertEqual(self.send(bad), {"100": "retry"})
        bad["content"] = ""
        bad["message_snapshots"] = [{"message": {}}]
        self.assertEqual(self.send(bad), {"100": "retry"})
        self.assertFalse(self.db.execute("SELECT * FROM newsroom").fetchall())


class PitchTests(unittest.TestCase):
    def test_anonymous_trade_and_selected_metrics(self):
        db = connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS showcase(entity TEXT,kind TEXT,metrics TEXT);
            INSERT INTO showcase VALUES('Town','society','["PopulationCount"]');
            INSERT INTO reports VALUES(1,'Hidden','society','finance','file','hash',264,2400,100,'now',X'00');
            INSERT INTO reports VALUES(2,'Town','society','statistics','file','hash','264',2400,100,'now',X'00');
            INSERT INTO raw_stats(report_id,ordinal,sim_hour,sim_day,PopulationCount,BusinessCount)
            VALUES(2,1,2352,98,52,81),(2,2,2376,99,57,89);
        """)
        for i, (category, amount, status, day, resource) in enumerate([
                ("Export Tax", 100, "completed", 99, "Copper Pipe"),
                ("Export Tax", 245, "completed", 98, "Copper Pipe"),
                ("Export Tax", 700, "failed", 99, "Copper Pipe"),
                ("Export Tax", 700, "completed", 10, "Copper Pipe"),
                ("Item Purchase", 999, "completed", 98, "Gold"),
                ("Global Shipping", 50, "completed", 97, "Glass")]):
            db.execute("INSERT INTO raw_transactions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (1,i,day*24,day,"out" if category=="Global Shipping" else "in",
                        17,category,"Private sender","  ",resource,amount,status))
        db.commit()
        stories = ssm_pitches.ideas(db)
        self.assertEqual(stories, ssm_pitches.ideas(db))
        self.assertEqual(len(stories), 3)
        self.assertIn("345 units", stories[0]["body"])
        self.assertIn("Tau 98", stories[2]["body"])
        self.assertIn("57", stories[2]["body"])
        self.assertEqual(sum("Tammy" in s["body"] for s in stories), 1)
        for private in ("Private sender", "Hidden", "Gold", "BusinessCount", "89 on Tau"):
            self.assertNotIn(private, str(stories))
        shipping = next(s for s in stories if s["evidence"].startswith("Global Shipping"))
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE raw_transactions SET resource_amount=12 WHERE resource='Glass'")
            updated = ssm_pitches.latest_lead(db, "SSM · "+shipping["title"], shipping["evidence"])
            self.assertTrue(db.in_transaction)
            self.assertIn("Glass to the tune of 12 units", updated["title"])
