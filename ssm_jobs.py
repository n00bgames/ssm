"""Private job schedules. Keep the original SEED text, including decimal spellings."""
import json
import re

import ssm_auth as auth
from ssm_profiles import field, validate_priorities


WEEK = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS personal_jobs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        title TEXT NOT NULL, business TEXT NOT NULL, shifts TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1)""")
    db.execute("CREATE INDEX IF NOT EXISTS personal_jobs_owner ON personal_jobs(owner)")


def read(db, uid, key=None):
    if key is None:
        return [dict(row) for row in db.execute(
            """SELECT id,title,business,revision FROM personal_jobs WHERE owner=?
               ORDER BY title COLLATE NOCASE,business COLLATE NOCASE,id""", (uid,))]
    row = db.execute("SELECT id,title,business,revision,shifts FROM personal_jobs WHERE owner=? AND id=?",
                     (uid, int(key))).fetchone()
    if not row:
        raise auth.AuthError("Job unavailable.", 404)
    return dict(row, shifts=json.loads(row["shifts"]))


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Remove duplicate JSON keys.")
    return result


def validate(shifts):
    if not isinstance(shifts, list) or not 1 <= len(shifts) <= 200:
        raise ValueError("Add 1 to 200 shifts.")
    for shift in shifts:
        if (not isinstance(shift, dict) or set(shift) != {"day", "start", "end", "json"}
                or not all(isinstance(v, str) for v in shift.values())):
            raise ValueError("Invalid shift.")
        day, start, end = shift["day"], shift["start"], shift["end"]
        if day != "Daily" and (not day or day != ", ".join(d for d in WEEK if d in day.split(", "))):
            raise ValueError("Choose the days for each shift.")
        if not (re.fullmatch(r"(?:[01]\d|2[0-3]):00", start)
                and re.fullmatch(r"(?:[01]\d|2[0-4]):00", end) and start < end):
            raise ValueError("Choose a start and a later end hour for each shift.")
        raw = shift["json"]
        if len(raw.encode()) > 128 * 1024:
            raise ValueError("Use a block up to 128 KiB.")
        block = json.loads(raw, object_pairs_hook=unique_keys)
        if not isinstance(block, dict) or set(block) != {"priorities"}:
            raise ValueError("Paste one SEED priorities block per shift.")
        validate_priorities(block["priorities"])
    return json.dumps(shifts, ensure_ascii=False)


def change(db, uid, data):
    action = data["action"]
    if action not in ("save", "delete"):
        raise ValueError("Unknown job action.")
    key = data.get("id")
    if key is not None or action == "delete":
        if type(key) is not int or type(data.get("revision")) is not int:
            raise ValueError("Select a saved job.")
        if read(db, uid, key)["revision"] != data["revision"]:
            raise auth.AuthError("This job changed in another window. Reload before saving.", 409)
    if action == "delete":
        db.execute("DELETE FROM personal_jobs WHERE id=? AND owner=?", (key, uid))
        return {"deleted": True}
    title = field(data["title"], 160, True)
    business = field(data["business"], 256, True)
    shifts = validate(data["shifts"])
    if key is None:
        key = db.execute("INSERT INTO personal_jobs(owner,title,business,shifts) VALUES(?,?,?,?)",
                         (uid, title, business, shifts)).lastrowid
    else:
        db.execute("""UPDATE personal_jobs SET title=?,business=?,shifts=?,revision=revision+1
                      WHERE id=? AND owner=?""", (title, business, shifts, key, uid))
    return read(db, uid, key)
