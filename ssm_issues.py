"""Public editions are explicit Host releases, separate from editorial sources."""
from datetime import datetime, timezone
from html import escape
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import threading

from ssm_auth import AuthError

LIMIT = 32 * 1024 * 1024
MAX_PAGES = 24
RENDER = threading.BoundedSemaphore(1)


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS newspaper_issues(
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, summary TEXT NOT NULL,
            created TEXT NOT NULL, published TEXT, pages INTEGER NOT NULL, cover BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS newspaper_pages(
            issue INTEGER NOT NULL REFERENCES newspaper_issues(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL, jpeg BLOB NOT NULL, PRIMARY KEY(issue, ordinal));
    """)


def render(data):
    """Run only in a short-lived subprocess. Never serve the original document."""
    from PIL import Image, ImageOps
    header, raw = data.split(b"\n", 1)
    sizes = json.loads(header)["sizes"]
    if not isinstance(sizes, list) or not 1 <= len(sizes) <= MAX_PAGES or any(
            type(n) is not int or n <= 0 for n in sizes) or sum(sizes) != len(raw):
        raise ValueError()
    total = 0

    def output(image, width, quality):
        nonlocal total
        image.thumbnail((width, width), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=quality, subsampling=0)
        total += buf.tell()
        if total > LIMIT * 2:
            raise ValueError()
        sys.stdout.buffer.write(buf.tell().to_bytes(4, "big"))
        sys.stdout.buffer.write(buf.getvalue())

    def page(image, first):
        if image.mode != "RGB":
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        output(image, 3200, 93)
        if first:
            output(image, 560, 85)

    if len(sizes) == 1 and raw.startswith(b"%PDF-"):
        import pypdfium2 as pdf
        with pdf.PdfDocument(raw) as doc:
            if not 1 <= len(doc) <= MAX_PAGES:
                raise ValueError()
            for i in range(len(doc)):
                p = doc[i]
                w, h = p.get_size()
                if not all(math.isfinite(x) and x > 0 for x in (w, h)):
                    raise ValueError()
                bitmap = p.render(scale=3200 / max(w, h))
                page(bitmap.to_pil(), i == 0)
                bitmap.close()
                p.close()
    else:
        start = 0
        for i, size in enumerate(sizes):
            with Image.open(io.BytesIO(raw[start:start+size]), formats=["PNG", "JPEG", "WEBP"]) as image:
                if image.width * image.height > 24_000_000 or getattr(image, "is_animated", False):
                    raise ValueError()
                page(ImageOps.exif_transpose(image), i == 0)
            start += size


def prepare(body):
    header = body[:4096].partition(b"\n")
    if not header[1]:
        raise ValueError("Missing issue details.")
    meta = json.loads(header[0])
    if not isinstance(meta, dict):
        raise ValueError("Invalid issue details.")
    title, summary = meta.get("title"), meta.get("summary", "")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120 or (
            not isinstance(summary, str) or len(summary) > 400):
        raise ValueError("Enter a title up to 120 characters and a description up to 400.")
    if not RENDER.acquire(blocking=False):
        raise ValueError("Another edition is processing. Try again shortly.")
    try:
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve())],
                              input=body, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=60, check=True)
    except subprocess.SubprocessError:
        raise ValueError("Could not read this issue. Use one unlocked PDF or up to 24 still images "
                         "(PNG, JPEG or WebP, 24 megapixels each).") from None
    finally:
        RENDER.release()
    stream = io.BytesIO(proc.stdout)
    images = []
    while size := int.from_bytes(stream.read(4), "big"):
        image = stream.read(size)
        if len(image) != size or not image.startswith(b"\xff\xd8"):
            raise ValueError("Incomplete page.")
        images.append(image)
    if not 2 <= len(images) <= MAX_PAGES + 1:
        raise ValueError("Incomplete issue.")
    return title.strip(), summary.strip(), images.pop(1), images


def save(db, upload):
    title, summary, cover, pages = upload
    key = db.execute("""INSERT INTO newspaper_issues(title,summary,created,pages,cover)
        VALUES(?,?,?,?,?)""", (title, summary, datetime.now(timezone.utc).isoformat(), len(pages), cover)).lastrowid
    db.executemany("INSERT INTO newspaper_pages VALUES(?,?,?)",
                   ((key, i, data) for i, data in enumerate(pages, 1)))
    return {"id": key}


def change(db, data):
    key = data.get("id")
    if type(key) is not int:
        raise ValueError("Select an issue.")
    action = data.get("action")
    if action == "publish":
        result = db.execute("UPDATE newspaper_issues SET published=? WHERE id=? AND published IS NULL",
                            (datetime.now(timezone.utc).isoformat(), key))
    elif action == "withdraw":
        result = db.execute("UPDATE newspaper_issues SET published=NULL WHERE id=? AND published IS NOT NULL", (key,))
    elif action == "delete":
        result = db.execute("DELETE FROM newspaper_issues WHERE id=? AND published IS NULL", (key,))
    else:
        raise ValueError("Unknown issue action.")
    if result.rowcount != 1:
        raise AuthError("This edition changed. Refresh and try again.", 409)
    return {"ok": True}


def listings(db, *, admin=False, latest=False, key=None):
    fields = "id,title,summary,pages,published" + (",created" if admin else "")
    where = "1" if admin else "published IS NOT NULL"
    query = f"SELECT {fields} FROM newspaper_issues WHERE {where}"
    if key is not None:
        query += " AND id=?"
    query += " ORDER BY published IS NULL DESC, published DESC, id DESC"
    if latest:
        query += " LIMIT 1"
    rows = db.execute(query, () if key is None else (key,))
    return [dict(row) for row in rows]


def image(db, key, number, *, admin=False):
    condition = "" if admin else " AND published IS NOT NULL"
    if number == 0:
        row = db.execute("SELECT cover FROM newspaper_issues WHERE id=?" + condition, (key,)).fetchone()
    else:
        row = db.execute("""SELECT jpeg FROM newspaper_issues JOIN newspaper_pages ON issue=id
                            WHERE id=? AND ordinal=?""" + condition, (key, number)).fetchone()
    if not row:
        raise AuthError("Page unavailable.", 404)
    return row[0]


def reader(db, key=None, *, admin=False):
    rows = listings(db, key=key, admin=admin)
    title = "Newspaper archive"
    base = "/api/admin/issues" if admin else "/api/issues"
    if key is not None:
        if not rows:
            raise AuthError("Issue unavailable.", 404)
        issue = rows[0]
        title = escape(issue["title"])
        status = "Private preview" if admin else "Published " + issue["published"][:10]
        body = f"""<small>{status} · {issue['pages']} pp.</small><h1>{title}</h1>
          <p>{escape(issue['summary'])}</p><div class="tools"><button id="zoom">Zoom in</button>
          <button onclick="window.print()">Print / Save PDF</button></div>"""
        body += "".join(f'<figure><img src="{base}/page?id={issue["id"]}&amp;page={i}" '
                        f'alt="Page {i} of {issue["pages"]}"><figcaption>{i} / {issue["pages"]}</figcaption></figure>'
                        for i in range(1, issue["pages"] + 1))
        body += """<script>const zoom=document.querySelector('#zoom');
          zoom.onclick=()=>zoom.textContent=document.body.classList.toggle('large')?'Fit width':'Zoom in';
          </script>"""
    else:
        body = '<small>SSM · Newsroom</small><h1>Newspaper archive</h1>'
        if not rows:
            body += '<p>No issues have been published yet.</p>'
        body += '<div class="editions">'
        for issue in rows:
            body += f"""<a href="/issues/{issue['id']}"><img loading="lazy" alt=""
                 src="{base}/page?id={issue['id']}&amp;page=0">
                 <small>{issue['published'][:10]} · {issue['pages']} pp.</small>
                 <h2>{escape(issue['title'])}</h2><p>{escape(issue['summary'])}</p></a>"""
        body += '</div>'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1">
      <title>{title} · SSM</title><link rel="icon" href="/favicon.ico">
      <link rel="stylesheet" href="/issues.css"></head><body class="paperReader">
      <header><a href="/"><img src="/brand/ssm.svg" alt="SSM home"></a>
      <a href="/issues">All issues</a></header><main>{body}</main>
      <footer>All SEED game images and data, including item information, are the property of Klang.</footer>
      </body></html>"""


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    render(sys.stdin.buffer.read(LIMIT + 4096))
