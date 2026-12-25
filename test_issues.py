"""Publication boundary and rendering with disposable files and accounts."""
import io
import json

from PIL import Image
import unittest
import test_access


class IssueTests(unittest.TestCase):
    setUp = test_access.AccessTests.setUp
    request = test_access.AccessTests.request
    login = test_access.AccessTests.login
    create = test_access.AccessTests.create
    path_api = "/api/admin/issues"

    @staticmethod
    def payload(*files):
        header = {"title": "First <edition>", "summary": "A & B", "sizes": list(map(len, files))}
        return json.dumps(header).encode() + b"\n" + b"".join(files)

    def test_release(self):
        self.create()
        admin = self.path_api
        files = []
        for color in ("red", "green"):
            data = io.BytesIO()
            Image.new("RGB", (120, 80), color).save(data, "PNG")
            files.append(data.getvalue())
        upload = self.payload(*files)
        for cookie, code in (("", 401), (self.user, 403)):
            self.request(admin + "/upload", cookie, upload, code)
            self.request(admin, cookie, status=code)
            self.request(admin + "/preview?id=1", cookie, status=code)
            self.request(admin + "/page?id=1&page=1", cookie, status=code)
            self.request(admin, cookie, {"action": "publish", "id": 1}, code)
        self.request("/demo/api/issues", status=403)
        self.request(admin + "/upload", self.host, self.payload(b"BAD"), 400)
        self.request(admin + "/upload", self.host, upload)
        self.assertIn(b"Private preview", self.request(admin + "/preview?id=1", self.host))
        self.assertEqual(self.request(admin, self.host)[0]["pages"], 2)

        def hidden():
            self.assertEqual(self.request("/api/issues"), [])
            self.assertNotIn(b"First", self.request("/issues"))
            self.request("/issues/1", status=404)
            for i in range(3):
                self.request("/api/issues/page?id=1&page=" + str(i), self.user, status=404)

        hidden()
        self.request(admin, self.host, {"action": "publish", "id": 1})
        self.assertIn(b"First &lt;edition&gt;", self.request("/issues/1"))
        self.assertIn(b"/issues/1", self.request("/issues"))
        self.assertEqual(self.request("/api/issues?latest=1")[0]["pages"], 2)
        for i in range(3):
            image = Image.open(io.BytesIO(self.request("/api/issues/page?id=1&page=" + str(i))))
            self.assertEqual(image.format, "JPEG")
            self.assertGreater(image.getpixel((0, 0))[int(i == 2)], 110)
        self.request(admin, self.host, {"action": "delete", "id": 1}, 409)
        self.request(admin, self.host, {"action": "withdraw", "id": 1})
        hidden()
        self.request(admin, self.host, {"action": "delete", "id": 1})
        self.assertEqual(self.request(admin, self.host), [])
        self.request(admin + "/page?id=1&page=1", self.host, status=404)

    def test_pdf(self):
        self.create()
        pdf = io.BytesIO()
        page = Image.new("RGB", (120, 80), "navy")
        page.save(pdf, "PDF", save_all=True, append_images=[page], title="SECRET")
        self.request(self.path_api + "/upload", self.host, self.payload(pdf.getvalue()))
        self.assertEqual(self.request(self.path_api, self.host)[0]["pages"], 2)
        self.assertNotIn(b"SECRET", self.request(self.path_api + "/page?id=1&page=2", self.host))
