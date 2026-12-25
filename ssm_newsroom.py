"""Host-only newsroom inbox. The trusted local relay passes Discord events on stdin."""
from contextlib import closing
import http.client
import io
import json
import re
import sqlite3
import subprocess
import sys
from urllib.parse import urlsplit

from PIL import Image, ImageOps


DESKS = ("unn-newswire", "news-tips", "press-photos", "press-releases", "editorial-ideas")
MAX_FILE = 16 * 1024 * 1024


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS newsroom (
            id INTEGER PRIMARY KEY, desk TEXT NOT NULL, guild TEXT NOT NULL,
            channel TEXT NOT NULL, message TEXT NOT NULL UNIQUE, source TEXT NOT NULL,
            sent TEXT NOT NULL, body TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
            UNIQUE(desk,source)
        );
        CREATE TABLE IF NOT EXISTS newsroom_pages (
            id INTEGER PRIMARY KEY, item INTEGER NOT NULL REFERENCES newsroom(id) ON DELETE CASCADE,
            picture BLOB NOT NULL, transcript TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS newsroom_cursor (
            channel TEXT PRIMARY KEY, message TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS newsroom_retry (
            channel TEXT NOT NULL, message TEXT PRIMARY KEY, due INTEGER, tries INTEGER DEFAULT 1
        );
    """)


def snowflake(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", value):
        raise ValueError("Invalid Discord ID")
    return value


def download(url):
    # Never fetch linked sites, proxies supplied by users, or redirects.
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc != "cdn.discordapp.com"
            or not re.fullmatch(r"/attachments/[0-9]+/[0-9]+/[^/]+", parts.path)):
        raise ValueError("Not a Discord attachment")
    with closing(http.client.HTTPSConnection(parts.hostname, timeout=20)) as client:
        client.request("GET", parts.path + ("?" + parts.query if parts.query else ""))
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Attachment unavailable")
        data = response.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ValueError("Attachment exceeds limit")
        return data


def page(data, scan):
    with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as original:
        if original.width * original.height > 24000000:
            raise ValueError("Image exceeds pixel limit")
        image = ImageOps.exif_transpose(original).convert("RGBA")
        canvas = Image.new("RGB", image.size, "white")
        canvas.paste(image, mask=image.getchannel("A"))
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=94, subsampling=0)
    transcript = ""
    if scan:
        try:
            result = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "3"],
                                    input=out.getvalue(), capture_output=True, timeout=45, check=True)
            transcript = result.stdout.decode("utf-8", "replace").strip()[:50000]
        except (OSError, subprocess.SubprocessError):
            pass  # Keep the page for manual review even if OCR fails.
    return out.getvalue(), transcript


def checkpoint(db, channel, mid):
    db.execute("""INSERT INTO newsroom_cursor VALUES(?,?) ON CONFLICT(channel) DO UPDATE
                SET message=excluded.message WHERE length(message)<length(excluded.message)
                OR (length(message)=length(excluded.message) AND message<excluded.message)""",
               (channel, mid))


def ingest(db, guild, desk, event):
    """An edition and its cursor commit together. Retry redacted or incomplete events."""
    if desk not in DESKS:
        raise ValueError("Unknown desk")
    guild = snowflake(guild)
    channel, mid = snowflake(event["channel_id"]), snowflake(event["id"])
    ref = event.get("message_reference", {})
    forwarded = ref.get("type") == 1
    source = snowflake(ref["message_id"]) if forwarded else mid
    if event.get("author", {}).get("bot") or event.get("type", 0) not in (0, 19):
        status = "ignored"
    elif db.execute("SELECT 1 FROM newsroom WHERE message=? OR (desk=? AND source=?)",
                    (mid, desk, source)).fetchone():
        status = "duplicate"
    else:
        parts = [event]
        if forwarded:
            parts.append(event["message_snapshots"][0]["message"])
        text = []
        images = {}
        for part in parts:
            if part.get("content"):
                text.append(part["content"])
            for embed in part.get("embeds", []):
                for key in ("title", "description"):
                    if embed.get(key):
                        text.append(embed[key])
                image = embed.get("image", {}).get("url", "")
                if image.startswith("https://cdn.discordapp.com/attachments/"):
                    images[urlsplit(image).path] = image
            for file in part.get("attachments", []):
                url = file["url"]
                if (file.get("size", 0) > MAX_FILE or file.get("content_type", "").split(";")[0]
                        not in ("image/png", "image/jpeg", "image/webp", "")):
                    raise ValueError("Unsupported attachment")
                images[urlsplit(url).path] = url
        body = "\n\n".join(text).strip()[:20000]
        if len(images) > 10 or (not images and (not body or desk == "press-photos")):
            raise ValueError("Missing content or unsupported media")
        pages = []
        for url in images.values():
            pages.append(page(download(url), desk != "press-photos"))
            if sum(len(p[0]) for p in pages) > 48 * 1024 * 1024:
                raise ValueError("Edition too large")
        status = "imported"
    with db:
        if status == "imported":
            item = db.execute("""INSERT INTO newsroom(desk,guild,channel,message,source,sent,body)
                               VALUES(?,?,?,?,?,?,?)""",
                              (desk, guild, channel, mid, source, event["timestamp"], body)).lastrowid
            db.executemany("INSERT INTO newsroom_pages(item,picture,transcript) VALUES(?,?,?)",
                           [(item, pic, words) for pic, words in pages])
        db.execute("DELETE FROM newsroom_retry WHERE message=?", (mid,))
        checkpoint(db, channel, mid)
    return status


def inbox(db, archived, before):
    rows = db.execute("""SELECT id,desk,guild,channel,message,sent,body,source!=message AS forwarded
                       FROM newsroom WHERE archived=? AND id<? ORDER BY id DESC LIMIT 13""",
                      (archived, before)).fetchall()
    items = []
    for row in rows[:12]:
        pages = db.execute("SELECT id,transcript FROM newsroom_pages WHERE item=? ORDER BY id",
                           (row["id"],))
        items.append(dict(row, pages=[dict(p) for p in pages]))
    return {"items": items, "more": len(rows) > 12}


def relay(db, data):
    if data.get("action") == "cursor":
        return {"after": dict(db.execute("SELECT channel,message FROM newsroom_cursor")),
                "retry": list(db.execute("""SELECT channel,message FROM newsroom_retry
                                           WHERE due<=unixepoch() ORDER BY due LIMIT 5"""))}
    results = {}
    for entry in data["entries"]:
        event = entry["event"]
        channel, mid = snowflake(event["channel_id"]), snowflake(event["id"])
        try:
            results[mid] = ingest(db, data["guild"], entry["desk"], event)
        except (KeyError, IndexError, TypeError, ValueError, OSError, http.client.HTTPException,
                Image.DecompressionBombError):
            # Keep only IDs, never signed URLs. One invalid upload must not block later news.
            with db:
                db.execute("""INSERT INTO newsroom_retry(channel,message,due) VALUES(?,?,unixepoch()+120)
                           ON CONFLICT(message) DO UPDATE SET tries=tries+1,
                           due=CASE WHEN tries<5 THEN unixepoch()+120*tries*tries END""", (channel, mid))
                checkpoint(db, channel, mid)
            results[mid] = "retry"
    return results


if __name__ == "__main__":
    with closing(sqlite3.connect("/data/seed.sqlite3", timeout=15)) as db:
        print(json.dumps(relay(db, json.load(sys.stdin))))
