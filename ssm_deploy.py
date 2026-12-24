"""Single-slot deployment requests. Docker and Git run only in host_update.py."""
from contextlib import closing
import os
import re
import sqlite3
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

from ssm_update import REPOSITORY, VERSION

MAIN = "https://api.github.com/repos/n00bgames/ssm/commits/main"
SHA = re.compile(r"[0-9a-f]{40}")
REVISION = os.environ.get("SSM_REVISION", "")
ACTIVE = {"queued", "fetching", "building", "backup", "starting"}
FINAL = {"success", "failed", "dirty", "changed", "rollback", "rollback_failed", "interrupted"}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS deployment(
          slot INTEGER PRIMARY KEY CHECK(slot=1), heartbeat INTEGER NOT NULL DEFAULT 0,
          target TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL DEFAULT 'idle',
          updated INTEGER NOT NULL DEFAULT 0);
        INSERT OR IGNORE INTO deployment(slot) VALUES(1);
    """)


def latest():
    request = Request(MAIN, headers={"User-Agent": "SSM-source-check",
                                    "Accept": "application/vnd.github.sha", "Cache-Control": "no-cache"})
    try:
        with urlopen(request, timeout=10) as response:
            sha = response.read(64).decode("ascii").strip()
        if SHA.fullmatch(sha):
            return sha
    except (OSError, URLError, UnicodeError):
        pass
    raise ValueError("Unable to verify GitHub main. Try again later.")


def status(db):
    heartbeat, target, stage, updated = db.execute(
        "SELECT heartbeat,target,stage,updated FROM deployment WHERE slot=1").fetchone()
    now = time.time()
    if stage in ACTIVE and now - updated > (90 if stage == "queued" else 1800):
        stage = "interrupted"
    return {"current": VERSION, "revision": REVISION if SHA.fullmatch(REVISION) else "",
            "online": now - heartbeat < 35, "stage": stage, "active": stage in ACTIVE,
            "target": target, "updated": updated}


def check(db):
    sha = latest()
    return {**status(db), "latest": sha, "available": sha != REVISION,
            "url": f"{REPOSITORY}/commit/{sha}"}


def enqueue(db, target):
    if not isinstance(target, str) or not SHA.fullmatch(target) or target == REVISION:
        raise ValueError("Check for a newer commit first.")
    if target != latest():
        raise ValueError("GitHub main changed. Check again before deploying.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        state = status(db)
        if state["active"]:
            raise ValueError("An update is already in progress.")
        if not state["online"]:
            raise ValueError("The host updater is offline.")
        db.execute("UPDATE deployment SET target=?,stage='queued',updated=? WHERE slot=1",
                   (target, int(time.time())))
    return status(db)


def claim(db):
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        updated = db.execute("""UPDATE deployment SET stage='fetching',updated=?
                              WHERE slot=1 AND stage='queued' AND updated>=?""", (now, now-90))
        if updated.rowcount:
            return db.execute("SELECT target FROM deployment WHERE slot=1").fetchone()[0]


def poll(db):
    # One Docker exec can wait for a minute. Avoid writes on every polling tick.
    for tick in range(60):
        if tick % 10 == 0:
            with db:
                db.execute("UPDATE deployment SET heartbeat=? WHERE slot=1", (int(time.time()),))
        if db.execute("SELECT stage FROM deployment WHERE slot=1").fetchone()[0] == "queued":
            target = claim(db)
            if target:
                print(target, flush=True)
                return
        time.sleep(1)


def report(db, target, stage):
    if not SHA.fullmatch(target) or stage not in ACTIVE | FINAL:
        raise ValueError("Invalid status.")
    with db:
        db.execute("UPDATE deployment SET stage=?,updated=?,heartbeat=? WHERE slot=1 AND target=?",
                   (stage, int(time.time()), int(time.time()), target))


if __name__ == "__main__":
    with closing(sqlite3.connect("/data/seed.sqlite3", timeout=10)) as connection:
        if sys.argv[1:] == ["poll"]:
            poll(connection)
        elif len(sys.argv) == 4 and sys.argv[1] == "report":
            report(connection, *sys.argv[2:])
        else:
            raise SystemExit("Expected poll or report.")
