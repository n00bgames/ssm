import json
import unittest
from urllib.error import HTTPError
from unittest.mock import patch
import ssm_update as s

class UpdateTests(unittest.TestCase):
    def test_release_version(self):
        r=s.discover(lambda _:json.dumps({"tag_name":"v1.10.0","prerelease":False,
                    "draft":False,"html_url":"https://untrusted.example/"}))
        self.assertTrue(r["available"]);self.assertEqual(r["ref"],"v1.10.0")
        self.assertTrue(r["url"].startswith(s.REPOSITORY))
    def test_no_release_uses_main_version(self):
        def fetch(url):
            if url==s.API:raise HTTPError(url,404,"Not Found",{},None)
            return "0.3.0\n"
        r=s.discover(fetch);self.assertEqual(r["channel"],"development")
        self.assertFalse(r["available"]);self.assertEqual(r["ref"],"main")
    def test_semver_numeric_order(self):
        self.assertGreater(s.version_tuple("v1.10.0"),s.version_tuple("1.9.9"))
        for bad in ("main; rm -rf /","v1.1.0-beta","https://example.com","v01.1.0"):
            with self.assertRaises(ValueError):s.version_tuple(bad)
    def test_prerelease_rejected(self):
        with self.assertRaises(ValueError):
            s.discover(lambda _:json.dumps({"tag_name":"v4.0.0","prerelease":True}))
    def test_error_status(self):
        with patch.object(s,"_cache",None),patch.object(s,"discover",side_effect=OSError("private")):
            self.assertEqual(s.check()["status"],"unavailable")
if __name__=="__main__":unittest.main()
