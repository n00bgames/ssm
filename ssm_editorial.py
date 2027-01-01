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
      CREATE TABLE IF NOT EXISTS editorial_refresh (
        id INTEGER PRIMARY KEY, story INTEGER NOT NULL REFERENCES editorial_stories(id),
        requested TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, state TEXT NOT NULL DEFAULT 'queued',
        message TEXT NOT NULL DEFAULT '', previous TEXT
      );
      CREATE UNIQUE INDEX IF NOT EXISTS editorial_one_refresh ON editorial_refresh(story) WHERE state='queued';
      CREATE INDEX IF NOT EXISTS editorial_refresh_history ON editorial_refresh(story,id);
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


def prepare(db, job):
    for role, key in (("writer", job["reporter"]), ("editor", "editor")):
        name, beat, voice = STAFF[key]
        job[role] = dict(name=name, beat=beat, voice=voice, **memory(db, key))
    return job


def refreshed_assignment(db, story):
    lead = ssm_pitches.latest_lead(db, story["source"], story["evidence"])
    if not lead:
        return None, "No current figures for this topic. Check the report imports and showcase selection."
    evidence = lead["body"] + "\n" + lead["evidence"]
    if evidence == story["evidence"]:
        return None, "The latest figures already match this draft."
    fresh = assignment(story["reporter"], "SSM · " + lead["title"], evidence, "data")
    other = db.execute("SELECT id FROM editorial_stories WHERE fingerprint=?", (fresh["fingerprint"],)).fetchone()
    if other:
        return None, f"Draft #{other[0]} already covers the latest figures."
    return fresh, ""


def finish(db, request, state, message, previous=None):
    db.execute("UPDATE editorial_refresh SET state=?,message=?,previous=? WHERE id=? AND state='queued'",
               (state, message, previous, request))


def next_job(db):
    # Rebuild immediately before inference. A worker restart can pick up the same
    # request. Only the still-queued request and matching evidence can be filed.
    for request, sid in db.execute("SELECT id,story FROM editorial_refresh WHERE state='queued' ORDER BY id").fetchall():
        story = db.execute("SELECT * FROM editorial_stories WHERE id=?", (sid,)).fetchone()
        fresh, message = refreshed_assignment(db, story)
        if not fresh:
            with db:
                finish(db, request, "stopped", message)
            continue
        fresh["fingerprint"] = f"refresh:{request}:" + fresh["fingerprint"]
        fresh["reanalysis"] = True
        return prepare(db, fresh)
    for job in assignments(db):
        if db.execute("SELECT 1 FROM editorial_stories WHERE fingerprint=?", (job["fingerprint"],)).fetchone():
            continue
        return prepare(db, job)
    return None


def clean(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Invalid editorial text.")
    return value.strip()


def copy_fields(data):
    if data["verdict"] not in ("shortlist", "hold", "pass"):
        raise ValueError("Invalid editor verdict.")
    return (clean(data["headline"], 240), clean(data["body"], 8000), data["verdict"],
            clean(data["reason"], 1500), clean(data["model"], 100))


def file_refresh(db, request, digest, data):
    with db:
        db.execute("BEGIN IMMEDIATE")
        story = db.execute("""SELECT s.* FROM editorial_stories s JOIN editorial_refresh r ON r.story=s.id
                              WHERE r.id=? AND r.state='queued'""", (request,)).fetchone()
        if not story:
            return {"status": "withdrawn"}
        fresh, message = refreshed_assignment(db, story)
        if not fresh:
            finish(db, request, "stopped", message)
            return {"status": "withdrawn"}
        if fresh["fingerprint"] != digest:
            return {"status": "superseded"}  # Worker will retry against the new evidence.
        try:
            fields = copy_fields(data)
            if fields[0].startswith("Review needed · ") or data.get("failed"):
                raise ValueError("Incomplete draft.")
        except (KeyError, ValueError):
            finish(db, request, "failed", "The writer could not finish the update. Your draft is unchanged. Try again.")
            return {"status": "failed"}
        finish(db, request, "updated", "Updated with fresh figures. Review the new draft before selecting it.",
               json.dumps(dict(story)))
        db.execute("""UPDATE editorial_stories SET fingerprint=?,source=?,evidence=?,headline=?,body=?,
                      verdict=?,reason=?,model=?,written=CURRENT_TIMESTAMP,decision='pending' WHERE id=?""",
                   (digest, fresh["source"], fresh["evidence"], *fields, story["id"]))
        return {"status": "updated"}


def file_story(db, data):
    # Recheck that the source is still present and eligible after local inference.
    key = data["fingerprint"]
    if key.startswith("refresh:"):
        _, request, digest = key.split(":", 2)
        return file_refresh(db, int(request), digest, data)
    source = next((s for s in assignments(db) if s["fingerprint"] == key), None)
    if not source:
        return {"status": "withdrawn"}
    with db:
        saved = db.execute("""INSERT INTO editorial_stories
            (fingerprint,reporter,source,evidence,headline,body,verdict,reason,model)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING""",
            (key, source["reporter"], source["source"], source["evidence"], *copy_fields(data)))
    return {"status": "filed" if saved.rowcount else "duplicate"}


def story_details(db, row, history=False):
    story = dict(row)
    story["canRefresh"] = story["source"].startswith("SSM · ")
    latest = db.execute("""SELECT id,state,message,requested FROM editorial_refresh
                           WHERE story=? ORDER BY id DESC LIMIT 1""", (row["id"],)).fetchone()
    story["refresh"] = dict(latest) if latest else None
    story["versions"] = db.execute("SELECT COUNT(*) FROM editorial_refresh WHERE story=? AND previous IS NOT NULL",
                                   (row["id"],)).fetchone()[0]
    if history:
        story["history"] = [json.loads(r[0]) for r in db.execute("""SELECT previous FROM editorial_refresh
            WHERE story=? AND previous IS NOT NULL ORDER BY id DESC""", (row["id"],))]
    return story


def read_story(db, sid, history=False):
    row = db.execute("SELECT * FROM editorial_stories WHERE id=?", (sid,)).fetchone()
    if not row:
        raise ValueError("Draft unavailable.")
    return story_details(db, row, history)


def desk(db, offset=0):
    if offset < 0:
        raise ValueError("Invalid page.")
    team = [dict(id=k, name=v[0], beat=v[1], voice=v[2], **memory(db, k)) for k,v in STAFF.items()]
    rows = db.execute("""SELECT id,reporter,source,evidence,headline,body,verdict,reason,decision,written
                         FROM editorial_stories ORDER BY decision!='pending',
                         CASE verdict WHEN 'shortlist' THEN 1 WHEN 'hold' THEN 2 ELSE 3 END,
                         id DESC LIMIT 13 OFFSET ?""", (offset,)).fetchall()
    return {"staff": team, "stories": [story_details(db, row) for row in rows[:12]], "more": len(rows)>12}


def proof(db):
    # Never represent recommendations as Publisher selections.
    selected = db.execute("SELECT 1 FROM editorial_stories WHERE decision='selected' LIMIT 1").fetchone()
    where = "decision='selected'" if selected else "decision='pending' AND verdict='shortlist'"
    stories = db.execute(f"""SELECT id,headline,body,reporter FROM editorial_stories
                             WHERE {where} ORDER BY id DESC""")
    return {"selected": bool(selected), "stories": [dict(row, byline=STAFF[row["reporter"]][0],
             beat=STAFF[row["reporter"]][1]) for row in stories]}


def update(db, data):
    if data.get("action") in ("reanalyze", "cancel"):
        sid = int(data["id"])
        story = read_story(db, sid)
        if not story["canRefresh"]:
            raise ValueError("Only SSM data stories can be reanalyzed.")
        current = story["refresh"]
        if data["action"] == "cancel":
            db.execute("UPDATE editorial_refresh SET state='cancelled',message='Update cancelled.' "
                       "WHERE story=? AND id=? AND state='queued'", (sid, int(data["request"]),))
        elif not current or current["state"] != "queued":
            fresh, message = refreshed_assignment(db, story)
            if not fresh:
                return {"story": story, "message": message}
            db.execute("INSERT INTO editorial_refresh(story) VALUES(?)", (sid,))
        return {"story": read_story(db, sid)}
    if "staff" in data:
        staff, note = data["staff"], data["note"]
        if staff not in STAFF or not isinstance(note, str) or len(note)>1200:
            raise ValueError("Invalid notebook entry.")
        db.execute("INSERT OR REPLACE INTO editorial_notes VALUES(?,?)", (staff, note.strip()))
    else:
        decision = data["decision"]
        story = read_story(db, int(data["id"]))
        if story["refresh"] and story["refresh"]["state"] == "queued":
            raise ValueError("Wait for the update or cancel it before changing the decision.")
        if data.get("versions", 0) != story["versions"]:
            raise ValueError("The story changed. Refresh the desk and review it first.")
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
