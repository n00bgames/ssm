import sqlite3
import unittest
from unittest.mock import patch

import editorial_worker as worker
import ssm_editorial as ed
import ssm_newsroom


class EditorialTests(unittest.TestCase):
    @patch("editorial_worker.subprocess.CREATE_NO_WINDOW", 0x08000000, create=True)
    @patch("editorial_worker.subprocess.run")
    def test_headless_docker_poll(self, run):
        run.return_value.stdout = b"null"
        self.assertIsNone(worker.exchange({"action": "next"}))
        self.assertEqual(run.call_args.kwargs["creationflags"], 0x08000000)

    def setUp(self):
        db = self.db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        ssm_newsroom.initialize(db)
        ed.initialize(db)
        db.execute("INSERT INTO newsroom VALUES(1,'unn-newswire','1','2','3','4','now','edition',0)")
        for i, words in enumerate(("The first snow.", "A festival for all.", "New rain forecast.")):
            db.execute("INSERT INTO newsroom_pages VALUES(?,1,?,?)", (i+1,b"pic",words))
        db.commit()
        mock = patch("ssm_pitches.ideas", return_value=[])
        mock.start()
        self.addCleanup(mock.stop)

    def test_jobs_memory_and_duplicate_protection(self):
        db = self.db
        first = ed.next_job(db)
        self.assertEqual(first["reporter"], "kit")
        def file(job):
            return ed.file_story(db, dict(fingerprint=job["fingerprint"], headline="A story",
                                         body="The snow fell.", verdict="shortlist", reason="Timely.", model="mock"))
        self.assertEqual(file(first)["status"], "filed")
        self.assertFalse(ed.proof(db)["selected"])
        self.assertEqual(ed.proof(db)["stories"][0]["byline"], "Kit Vale")
        self.assertEqual(file(first)["status"], "duplicate")
        with db:
            ed.update(db, dict(id=1, decision="selected"))
            ed.update(db, dict(staff="kit", note="Watch the sky."))
        second = ed.next_job(db)
        self.assertEqual(second["reporter"], "pippa")
        self.assertFalse(second["writer"]["previous"])
        self.assertEqual(second["editor"]["previous"][0]["decision"], "selected")
        file(second)
        self.assertEqual([s["id"] for s in ed.proof(db)["stories"]], [1])
        third = ed.next_job(db)
        self.assertEqual(third["writer"]["note"], "Watch the sky.")
        self.assertEqual(len(third["writer"]["previous"]), 1)
        self.assertEqual(len(third["editor"]["previous"]), 2)
        db.execute("UPDATE newsroom SET archived=1")
        self.assertIsNone(ed.next_job(db))
        self.assertEqual(file(third)["status"], "withdrawn")
        self.assertEqual(len(ed.desk(db)["stories"]), 2)

    @patch("editorial_worker.chat")
    def test_unverified_details_force_hold(self, chat):
        chat.side_effect = [{"headline":"Fraud!", "body":"Discord says Tammy shipped 900 units."},
                            {"verdict":"shortlist","reason":"Interesting."}]
        result = worker.generate(ed.next_job(self.db))
        self.assertEqual(result["verdict"], "hold")
        for word in ("figures", "accusations", "character", "Tammy", "UNN"):
            self.assertIn(word,result["reason"])

    def test_cannot_publish_or_store_unknown_staff(self):
        for bad in ({"id": 1, "decision": "publish"}, {"staff":"outsider", "note":"x"}):
            with self.assertRaises(ValueError):
                ed.update(self.db,bad)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        ssm_newsroom.initialize(db)
        ed.initialize(db)
        db.executescript("""
          CREATE TABLE showcase(entity TEXT,kind TEXT,metrics TEXT);
          INSERT INTO showcase VALUES('Town','society','["AverageMood"]');
          CREATE TABLE stats(entity TEXT,entity_kind TEXT,sim_hour INTEGER,sim_day INTEGER,AverageMood REAL);
          INSERT INTO stats VALUES('Town','society',24,1,.4),('Town','society',48,2,.6);
          CREATE TABLE reports(end_day INTEGER,report_kind TEXT);
        """)
        self.assertEqual(self.file(ed.next_job(db)), "filed")
        self.old = ed.read_story(db, 1)
        self.request = dict(action="reanalyze", id=1)

    def file(self, job, **extra):
        data = dict(fingerprint=job["fingerprint"], headline="Mood report", body="The latest mood.",
                    verdict="shortlist", reason="Based on figures.", model="mock")
        return ed.file_story(self.db, dict(data, **extra))["status"]

    def submit(self, **changes):
        with self.db:
            return ed.update(self.db, dict(self.request, **changes))

    def test_priority_reversal_and_history(self):
        db = self.db
        self.assertIn("already match", self.submit()["message"])
        with db:
            ed.update(db, {"id":1, "decision":"selected"})
            db.execute("INSERT INTO newsroom VALUES(1,'news-tips','1','2','3','4','now','a tip',0)")
            db.execute("INSERT INTO stats VALUES('Town','society',72,3,.3)")
        ticket = self.submit()["story"]["refresh"]
        self.assertEqual(self.submit()["story"]["refresh"], ticket)
        job = ed.next_job(db)
        self.assertTrue(job["reanalysis"])
        self.assertIn("fell from 0.4 on Tau 1 to 0.3 on Tau 3", job["evidence"])
        self.assertEqual(ed.proof(db)["stories"][0]["headline"], self.old["headline"])
        with self.assertRaises(ValueError):
            ed.update(db, {"id":1, "decision":"hold"})
        with db:
            db.execute("INSERT INTO stats VALUES('Town','society',96,4,.4)")
        self.assertEqual(self.file(job), "superseded")
        newer = ed.next_job(db)
        self.assertIn("both Tau 1 and Tau 4", newer["evidence"])
        self.assertEqual(self.file(newer, headline="Mood returns to its starting point"), "updated")
        self.assertEqual(self.file(newer), "withdrawn")
        story = ed.read_story(db, 1, True)
        self.assertEqual(story["versions"], 1)
        self.assertEqual(story["history"][0]["decision"], "selected")
        self.assertEqual(story["history"][0]["evidence"], self.old["evidence"])
        self.assertEqual(story["decision"], "pending")
        self.assertFalse(ed.proof(db)["selected"])
        with self.assertRaises(ValueError):
            ed.update(db, {"id":1, "decision":"selected", "versions":0})
        self.assertEqual(ed.next_job(db)["reporter"], "mara")
        self.assertEqual(self.file(ed.next_job(db)), "filed")
        self.assertRaises(ValueError, self.submit, id=2)

    @patch("editorial_worker.chat")
    def test_reanalysis_uses_exact_figures_and_rejects_invented_filler(self, chat):
        self.db.execute("INSERT INTO stats VALUES('Town','society',72,3,.3)")
        self.submit()
        chat.side_effect = [{"headline":"Mood slips in Town", "question":"Everyone complained. Why?"},
                            {"verdict":"shortlist", "reason":"Verified."}]
        story = worker.generate(ed.next_job(self.db))
        self.assertEqual(chat.call_count, 2)
        self.assertTrue(story["body"].startswith("Average mood in Town fell from 0.4 on Tau 1 to 0.3 on Tau 3."))
        self.assertTrue(story["body"].endswith("?"))
        self.assertNotIn("complained", story["body"])

    def test_cancel_bad_response_and_withdrawal_preserve_draft(self):
        db = self.db
        db.execute("INSERT INTO stats VALUES('Town','society',72,3,.2)")
        ticket = self.submit()["story"]["refresh"]
        job = ed.next_job(db)
        self.submit(action="cancel", request=ticket["id"])
        self.submit()
        self.assertEqual(self.file(job), "withdrawn")
        self.assertEqual(self.file(ed.next_job(db), failed=True), "failed")
        self.submit()
        retry = ed.next_job(db)
        db.execute("DELETE FROM showcase")
        db.commit()
        self.assertEqual(self.file(retry), "withdrawn")
        self.assertIn("No current figures", self.submit()["message"])
        story = ed.read_story(db, 1)
        self.assertEqual(story["evidence"], self.old["evidence"])
        self.assertEqual(story["versions"], 0)

    def test_already_covered_and_automatic_deduplication(self):
        self.db.execute("INSERT INTO stats VALUES('Town','society',72,3,.8)")
        self.db.commit()
        self.submit()
        self.assertEqual(self.file(ed.next_job(self.db)), "updated")
        self.assertIsNone(ed.next_job(self.db))
        self.db.execute("INSERT INTO stats VALUES('Town','society',96,4,.3)")
        self.db.commit()
        self.assertEqual(self.file(ed.next_job(self.db)), "filed")
        self.assertIn("Draft #2", self.submit()["message"])
