"""Optional signed Discord interaction listener. No bot token or chat access."""
from contextlib import closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import time

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey
import ssm_commands as commands


def private(text):
    # Suppress embeds and mentions, including those in uploaded issue titles.
    text = text.replace("@", "@\u200b").replace("](", "] (").replace("\x00", "")
    if len(text.encode("utf-16-le")) > 3900:
        text = text.encode("utf-16-le")[:3800].decode("utf-16-le", errors="ignore") + "\n… See SSM for more."
    return 200, {"type": 4, "data": {"flags": 68, "content": text, "allowed_mentions": {"parse": []}}}


def signed(body, timestamp, signature, public_key):
    try:
        if not timestamp or not signature or abs(int(timestamp)-time.time()) > 300:
            return False
        public_key.verify(timestamp.encode("ascii")+body, bytes.fromhex(signature))
        return True
    except (BadSignatureError, TypeError, ValueError):
        return False


def interact(event, settings, path):
    if (event.get("application_id") != settings["app"] or event.get("guild_id") != settings["guild"]
            or event.get("type") != 2 or event.get("data", {}).get("name") != "ssm"):
        return 403, {}
    with closing(sqlite3.connect(path, timeout=.6)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        deadline = time.monotonic() + 1.5
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 5000)
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM discord_seen WHERE stamp<?", (int(time.time())-660,))
            if not db.execute("INSERT OR IGNORE INTO discord_seen VALUES(?,?)",
                              (event["id"], int(time.time()))).rowcount:
                return 409, {}
            try:
                return private(commands.execute(db, event, path.parent, settings["site"]))
            except commands.Notice as notice:
                return private(str(notice))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data):
        content = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"status": "ok"})
        self.reply(404, {})

    def do_POST(self):
        settings = self.server.settings
        if self.path != settings["route"]:
            return self.reply(404, {})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2*1024*1024 or self.headers.get("Transfer-Encoding"):
                return self.reply(413, {})
            self.connection.settimeout(4)
            body = self.rfile.read(length)
            stamp = self.headers.get("X-Signature-Timestamp")
            signature = self.headers.get("X-Signature-Ed25519")
            if not signed(body, stamp, signature, settings["key"]):
                return self.reply(401, {})
            event = json.loads(body)
            if event.get("type") == 1:
                return self.reply(200, {"type": 1})
            if event.get("type") == 2 and event.get("data", {}).get("name") == "ssm":
                return self.reply(*interact(event, settings, self.server.db_path))
            if not settings["upstream"]:
                return self.reply(404, {})
            # Preserve original signed bytes for existing commands. The destination
            # and path are operator configuration, never taken from user input.
            with closing(http.client.HTTPConnection(settings["upstream"], timeout=2.4)) as client:
                headers = {"Content-Type": "application/json", "X-Signature-Timestamp": stamp,
                           "X-Signature-Ed25519": signature, "Host": settings["host"],
                           "X-Forwarded-Proto": "https"}
                client.request("POST", settings["route"], body, headers)
                response = client.getresponse()
                payload = response.read()
                self.send_response(response.status)
                self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        except (sqlite3.Error, KeyError, ValueError, TypeError, OSError, http.client.HTTPException):
            self.reply(*private("Unable to complete the request. Check SSM and try again."))


if __name__ == "__main__":
    env = os.environ
    config = dict(key=VerifyKey(bytes.fromhex(env["DISCORD_PUBLIC_KEY"])), app=env["DISCORD_APPLICATION_ID"],
                  guild=env["DISCORD_GUILD_ID"], site=env["SSM_SITE"].rstrip("/"),
                  route=env.get("DISCORD_ROUTE", "/interactions"), upstream=env.get("DISCORD_UPSTREAM"),
                  host=env.get("DISCORD_HOST", "localhost"))
    server = ThreadingHTTPServer(("0.0.0.0", 28468), Handler)
    server.settings = config
    server.db_path = Path("/data/seed.sqlite3")
    server.serve_forever()
