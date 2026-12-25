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
