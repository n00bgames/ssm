"""Private, durable newsroom assignments, editorial decisions and staff notebooks."""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
import sys

import ssm_pitches


STAFF = {
    "mara": ("Mara Venn", "Investigations", "An ex-storekeeper with a dry wit. Count crates, follow the paper trail, and ask one awkward question. Never assume a crime."),
    "ivo": ("Ivo Reed", "Trade & industry", "A practical machinist. Explain what a shipment means to the Seedling waiting at a workbench. Keep quantities exact."),
    "nell": ("Nell Sedge", "Civic affairs", "A patient neighbourhood organiser. Start with how a change touches ordinary Seedlings. Ask who benefits and who is still waiting."),
    "kit": ("Kit Vale", "Weather & field notes", "An amateur naturalist who notices small oddities. Prefer concrete details, curiosity and a deadpan last line."),
    "pippa": ("Pippa Moss", "Culture & community", "A warm, mischievous columnist. Find the ritual, the joke, or the small act that holds a settlement together."),
    "editor": ("Ruth Flint", "Managing editor", "A sceptical former typesetter. Value specific evidence and local consequences. Cut repetition, unsupported claims and puffery."),
}


def initialize(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS editorial_notes (
        staff TEXT PRIMARY KEY, note TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS editorial_stories (
        id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, reporter TEXT NOT NULL,
        source TEXT NOT NULL, evidence TEXT NOT NULL, headline TEXT NOT NULL, body TEXT NOT NULL,
        verdict TEXT NOT NULL, reason TEXT NOT NULL, decision TEXT NOT NULL DEFAULT 'pending',
        written TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, model TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS editorial_byline ON editorial_stories(reporter,id);
    """)


def assignment(staff, source, evidence, topic):
    digest = hashlib.sha256((topic + "\n" + evidence).encode()).hexdigest()
    return dict(fingerprint=digest, reporter=staff, source=source, evidence=evidence)


def assignments(db):
    for row in db.execute("""SELECT n.id,n.desk,n.body,p.id,p.transcript
                          FROM newsroom n LEFT JOIN newsroom_pages p ON p.item=n.id
                          WHERE n.archived=0 ORDER BY n.id,p.id"""):
        item, desk, text, page, scan = row
        if desk == "press-photos":
            continue
        evidence = "\n".join(filter(None, [text, scan])).strip()
        if not evidence:
            continue
        if desk == "unn-newswire":
            # Classify each newspaper page by its lead, keeping a credit for UNN.
            sample = (scan or text)[:1800].lower()
            staff = "pippa" if re.search(r"avestivus|tradition|festival|celebration", sample) else "kit" if re.search(
                r"weather|forecast|snow|storm|rainfall", sample) else "nell"
            label = "UNN Daily"
        else:
            staff = {"news-tips": "mara", "press-releases": "nell", "editorial-ideas": "pippa"}[desk]
            label = desk.replace("-", " ").title()
        label += f" · Source {item}" + (f" · Image {page}" if page else "")
        yield assignment(staff, label, evidence[:7000], desk)
    # Each input is already stripped of private counterparties. Preserve the underlying figures.
    for rank, lead in enumerate(ssm_pitches.ideas(db)):
        evidence = lead["body"] + "\n" + lead["evidence"]
        staff = "nell" if lead["evidence"].startswith("Selected") else (
            "mara" if rank < 2 and lead["evidence"].startswith("Export Tax") else "ivo")
        yield assignment(staff, "SSM · " + lead["title"], evidence, "data")


def memory(db, staff):
    note = db.execute("SELECT note FROM editorial_notes WHERE staff=?", (staff,)).fetchone()
    rows = db.execute("""SELECT id,headline,substr(body,1,240) AS excerpt,decision,verdict,reason
                         FROM editorial_stories WHERE reporter=? OR ?='editor'
                         ORDER BY id DESC LIMIT 6""", (staff, staff))
    return {"note": note[0] if note else "", "previous": [dict(row) for row in rows]}


def next_job(db):
    for job in assignments(db):
        if db.execute("SELECT 1 FROM editorial_stories WHERE fingerprint=?", (job["fingerprint"],)).fetchone():
            continue
        for role, key in (("writer", job["reporter"]), ("editor", "editor")):
            name, beat, voice = STAFF[key]
            job[role] = dict(name=name, beat=beat, voice=voice, **memory(db, key))
        return job
    return None


def clean(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Invalid editorial text.")
    return value.strip()


def file_story(db, data):
    # Recheck that the source is still present and eligible after local inference.
    key = data["fingerprint"]
    source = next((s for s in assignments(db) if s["fingerprint"] == key), None)
    if not source:
        return {"status": "withdrawn"}
    verdict = data["verdict"]
    if verdict not in ("shortlist", "hold", "pass"):
        raise ValueError("Invalid editor verdict.")
    with db:
        saved = db.execute("""INSERT INTO editorial_stories
            (fingerprint,reporter,source,evidence,headline,body,verdict,reason,model)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING""",
            (key, source["reporter"], source["source"], source["evidence"],
             clean(data["headline"], 240), clean(data["body"], 8000), verdict,
             clean(data["reason"], 1500), clean(data["model"], 100)))
    return {"status": "filed" if saved.rowcount else "duplicate"}


def desk(db, offset=0):
    if offset < 0:
        raise ValueError("Invalid page.")
    team = [dict(id=k, name=v[0], beat=v[1], voice=v[2], **memory(db, k)) for k,v in STAFF.items()]
    rows = db.execute("""SELECT id,reporter,source,evidence,headline,body,verdict,reason,decision,written
                         FROM editorial_stories ORDER BY decision!='pending',
                         CASE verdict WHEN 'shortlist' THEN 1 WHEN 'hold' THEN 2 ELSE 3 END,
                         id DESC LIMIT 13 OFFSET ?""", (offset,)).fetchall()
    return {"staff": team, "stories": [dict(row) for row in rows[:12]], "more": len(rows)>12}


def proof(db):
    # Never represent recommendations as Publisher selections.
    selected = db.execute("SELECT 1 FROM editorial_stories WHERE decision='selected' LIMIT 1").fetchone()
    where = "decision='selected'" if selected else "decision='pending' AND verdict='shortlist'"
    stories = db.execute(f"""SELECT id,headline,body,reporter FROM editorial_stories
                             WHERE {where} ORDER BY id DESC""")
    return {"selected": bool(selected), "stories": [dict(row, byline=STAFF[row["reporter"]][0],
             beat=STAFF[row["reporter"]][1]) for row in stories]}


def update(db, data):
    if "staff" in data:
        staff, note = data["staff"], data["note"]
        if staff not in STAFF or not isinstance(note, str) or len(note)>1200:
            raise ValueError("Invalid notebook entry.")
        db.execute("INSERT OR REPLACE INTO editorial_notes VALUES(?,?)", (staff, note.strip()))
    else:
        decision = data["decision"]
        if decision not in ("pending", "selected", "hold", "rejected"):
            raise ValueError("Unknown publisher decision.")
        if not db.execute("UPDATE editorial_stories SET decision=? WHERE id=?",
                          (decision, int(data["id"]))).rowcount:
            raise ValueError("Draft unavailable.")
    return {"ok": True}


if __name__ == "__main__":
    with closing(sqlite3.connect("/data/seed.sqlite3", timeout=15)) as db:
        db.row_factory = sqlite3.Row
        request = json.load(sys.stdin)
        print(json.dumps(next_job(db) if request["action"]=="next" else file_story(db, request)))
