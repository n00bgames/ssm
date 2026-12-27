"""Account-owned Seedlings, portraits and reviewed society and business logos."""
import base64
import io
import json
import math
import threading

from PIL import Image, ImageOps

import ssm_auth as auth

MAX_IMAGE = 5 * 1024 * 1024
MAX_PROFILE = 128 * 1024
IMAGE_SLOTS = threading.BoundedSemaphore(2)
MAX_SCREENSHOT = 16 * 1024 * 1024


def screenshot(data, *, tile=False, max_bytes=MAX_SCREENSHOT):
    """Strip metadata and preserve aspect ratio. Map tiles need more detail than cards."""
    if not data or len(data)>max_bytes:
        raise ValueError(f"Choose a screenshot up to {max_bytes // 1048576} MiB.")
    if not IMAGE_SLOTS.acquire(blocking=False):
        raise ValueError("Image processing is busy. Try again shortly.")
    try:
        attempts = (((3072,87),(3072,76),(2560,72),(2048,65),(1536,60)) if tile else
                    ((960,80),(960,67),(800,65),(640,60),(448,55)))
        limit = 1024*1024 if tile else 160*1024
        with Image.open(io.BytesIO(data), formats=("PNG","JPEG","WEBP")) as source:
            if source.width*source.height>24_000_000 or getattr(source,"is_animated",False):
                raise ValueError("Choose one still screenshot up to 24 megapixels.")
            # Keep more detail in large combined maps, with a bounded stored size.
            if tile and source.width*source.height > 12_000_000:
                attempts = ((5120,89),(5120,80),(4096,78)) + attempts
                limit = 6*1024*1024
            source.thumbnail((attempts[0][0],)*2,Image.Resampling.LANCZOS)
            # Transparent areas represent unknown coverage in a stitched map.
            image = ImageOps.exif_transpose(source).convert("RGBA" if tile else "RGB")
            image.info.clear()
        for size,quality in attempts:
            image.thumbnail((size,size),Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output,"WEBP",quality=quality)
            if output.tell()<=limit:
                return output.getvalue(),image.width,image.height
        raise ValueError("Crop the screenshot and try again.")
    except (Image.DecompressionBombError,OSError,SyntaxError,OverflowError) as exc:
        raise ValueError("Choose a valid PNG, JPEG or WebP screenshot.") from exc
    finally:
        IMAGE_SLOTS.release()


GROUPS = {
    "skills": ("skill", "level"),
    "perks": ("perk", "effect"),
    "preferences": ("preference", "details"),
    "relationships": ("name", "relationship"),
    "jobs": ("job", "employer"),
    "businesses": ("business", "role"),
    "schedules": ("activity", "day", "start", "end"),
}
PRIORITY_IDS = ("activityTagId", "skillId", "interestId", "needId", "resourceId")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS seedlings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            profile TEXT NOT NULL, portrait BLOB,
            updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS seedlings_owner ON seedlings(owner);
        CREATE TABLE IF NOT EXISTS cultivators(
            owner INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            name TEXT NOT NULL, level INTEGER, PRIMARY KEY(owner,name));
        CREATE TABLE IF NOT EXISTS schedule_names(
            kind TEXT NOT NULL, game_id INTEGER NOT NULL, name TEXT NOT NULL,
            updated_by INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
            updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(kind,game_id));
        CREATE TABLE IF NOT EXISTS avatars(
            owner INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            picture BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS image_reviews(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL, target TEXT NOT NULL,
            submitter INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            picture BLOB, submitted TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(kind,target));
        CREATE TABLE IF NOT EXISTS society_logos(
            entity TEXT PRIMARY KEY, picture BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS business_logos(
            entity TEXT PRIMARY KEY, picture BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS retained_entities(
            entity TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(entity,kind));
        CREATE TABLE IF NOT EXISTS business_links(
            entity TEXT PRIMARY KEY, owner INTEGER REFERENCES accounts(id), society TEXT);
        CREATE TABLE IF NOT EXISTS showcase(
            entity TEXT NOT NULL, kind TEXT NOT NULL, metrics TEXT NOT NULL,
            PRIMARY KEY(entity,kind));
    """)
    if not any(info[1] == "level" for info in db.execute("PRAGMA table_info(cultivators)")):
        db.execute("ALTER TABLE cultivators ADD COLUMN level INTEGER")


def image(data):
    if not data or len(data) > MAX_IMAGE:
        raise ValueError("Choose an image up to 5 MiB.")
    if not IMAGE_SLOTS.acquire(blocking=False):
        raise ValueError("Image processing is busy. Try again shortly.")
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > 16_000_000 or getattr(source, "is_animated", False):
                raise ValueError("Choose a single still image up to 16 megapixels.")
            source.thumbnail((512, 512))
            pixels = ImageOps.exif_transpose(source).convert("RGBA")
            pixels.info.clear()
            output = io.BytesIO()
            pixels.save(output, format="PNG")
            return output.getvalue()
    except (Image.DecompressionBombError, OSError, SyntaxError, OverflowError) as exc:
        raise ValueError("Choose a valid PNG, JPEG or WebP image.") from exc
    finally:
        IMAGE_SLOTS.release()


def field(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        raise ValueError(f"Expected text up to {limit} characters.")
    text = value.strip()
    if required and not text:
        raise ValueError("Fill in the name or remove the empty entry.")
    return text


def validate_priorities(priorities):
    if not isinstance(priorities, list) or not 1 <= len(priorities) <= 200:
        raise ValueError("A schedule block needs 1 to 200 priorities.")
    for item in priorities:
        if not isinstance(item, dict) or set(item) != {*PRIORITY_IDS, "threshold"}:
            raise ValueError("Each priority needs five IDs and a threshold.")
        if any(type(item[k]) is not int or abs(item[k]) >= 2**53 for k in PRIORITY_IDS):
            raise ValueError("Scheduler IDs must be safe integers.")
        value = item["threshold"]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Each threshold must be a finite number.")
    return priorities


def update_schedule_names(db, uid, schedules, changes):
    # Only explicit edits for IDs in this profile can change the shared names.
    # Zero always means Anything. A profile import carries no dictionary edits.
    allowed = {(kind, p[kind]) for block in schedules for p in block.get("priorities", [])
               for kind in PRIORITY_IDS if p[kind]}
    if not isinstance(changes, list) or len(changes) > len(allowed):
        raise ValueError("Invalid scheduler names.")
    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Invalid scheduler name.")
        key = (change["kind"], change["id"])
        if type(key[1]) is not int or key not in allowed:
            raise ValueError("Choose an ID in the schedule block.")
        allowed.remove(key)
        name = field(change["name"], 100)
        current = db.execute("SELECT name FROM schedule_names WHERE kind=? AND game_id=?", key).fetchone()
        if (current[0] if current else "") == name:
            continue
        if (current[0] if current else "") != change["previous"]:
            raise auth.AuthError("A shared scheduler name changed. Refresh before renaming it.", 409)
        if name:
            db.execute("""INSERT INTO schedule_names(kind,game_id,name,updated_by) VALUES(?,?,?,?)
                ON CONFLICT(kind,game_id) DO UPDATE SET name=excluded.name,
                updated_by=excluded.updated_by,updated=CURRENT_TIMESTAMP""", (*key, name, uid))
        else:
            db.execute("DELETE FROM schedule_names WHERE kind=? AND game_id=?", key)


def cultivator_name(value):
    name = field(value, 100)
    if name and not name.isprintable():
        raise ValueError("Use a single line for the Cultivator name.")
    return name


def cultivator_levels(db, uid):
    return dict(db.execute("SELECT name,level FROM cultivators WHERE owner=?", (uid,)))


def set_cultivator_level(db, uid, name, level):
    if not name:
        raise ValueError("Choose a Cultivator before setting its level.")
    if level is not None and (type(level) is not int or not 0 <= level <= 2**53 - 1):
        raise ValueError("Cultivator Level must be a nonnegative whole number or blank.")
    db.execute("UPDATE cultivators SET level=? WHERE owner=? AND name=?", (level, uid, name))


def remember_cultivator(db, uid, name, *, reuse=True):
    names = cultivator_levels(db, uid)
    for existing in names:
        if name.casefold() == existing.casefold():
            if reuse:
                return existing
            raise ValueError("That Cultivator is already saved.")
    if len(names) >= 100:
        raise ValueError("You can save up to 100 Cultivators.")
    db.execute("INSERT INTO cultivators(owner,name) VALUES(?,?)", (uid, name))
    return name


def edit_cultivator(db, uid, data):
    previous = cultivator_name(data.get("previous", ""))
    name = cultivator_name(data["name"])
    if not name and (not previous or data.get("remove") is not True):
        raise ValueError("Enter a Cultivator name.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not previous:
            remember_cultivator(db, uid, name, reuse=False)
        else:
            existing = cultivator_levels(db, uid)
            if previous not in existing:
                raise ValueError("Cultivator not found. Refresh the page.")
        if previous and name != previous:
            if any(n != previous and n.casefold() == name.casefold() for n in existing):
                raise ValueError("That Cultivator is already saved.")
            for entry in list(seedlings(db, uid)):
                profile = entry["profile"]
                if profile.get("cultivator") != previous:
                    continue
                if not name:
                    raise ValueError("Reassign or clear this Cultivator’s Seedlings first.")
                profile["cultivator"] = name
                db.execute("UPDATE seedlings SET profile=?,updated=CURRENT_TIMESTAMP WHERE owner=? AND id=?",
                           (validate(profile), uid, entry["id"]))
            if name:
                db.execute("UPDATE cultivators SET name=? WHERE owner=? AND name=?", (name, uid, previous))
            else:
                db.execute("DELETE FROM cultivators WHERE owner=? AND name=?", (uid, previous))
        if name and "level" in data:
            set_cultivator_level(db, uid, name, data["level"])
    return {"ok": True}


def validate(profile):
    if not isinstance(profile, dict) or set(profile) - {"name", "cultivator", "age", "stage", "society", "notes", *GROUPS}:
        raise ValueError("Unrecognized Seedling fields. Use an exported SSM profile.")
    age = profile.get("age")
    if age is not None and (type(age) not in (int, float) or not math.isfinite(age) or age < 0 or age > 1e9):
        raise ValueError("Age must be a nonnegative number or blank.")
    clean = {"name": field(profile.get("name", ""), 100, True), "age": age,
             "cultivator": cultivator_name(profile.get("cultivator", "")),
             "stage": field(profile.get("stage", ""), 80),
             "society": field(profile.get("society", ""), 256),
             "notes": field(profile.get("notes", ""), 4000)}
    for group, keys in GROUPS.items():
        entries = profile.get(group, [])
        if not isinstance(entries, list) or len(entries) > 200:
            raise ValueError(f"Use a list of up to 200 entries for {group}.")
        clean[group] = []
        for entry in entries:
            allowed = set(keys)
            if group == "skills":
                allowed.update(("skillKey", "progress"))
            if group == "schedules":
                allowed.update(("priorities", "location", "color", "invitees"))
            if not isinstance(entry, dict) or set(entry) - allowed:
                raise ValueError(f"Invalid {group} entry.")
            record = {key: field(entry.get(key, ""), 256, i == 0) for i, key in enumerate(keys)}
            if "skillKey" in entry:
                record["skillKey"] = field(entry["skillKey"], 256, True)
                if not (record["level"].isascii() and record["level"].isdigit()):
                    raise ValueError("Choose a whole level for each catalog skill.")
            if "progress" in entry:
                percent = entry["progress"]
                if type(percent) is not int or not 0 <= percent <= 100:
                    raise ValueError("Skill progress must be a whole percentage from 0 to 100.")
                record["progress"] = percent
            if "priorities" in entry:
                record["priorities"] = validate_priorities(entry["priorities"])
            if "location" in entry:
                record["location"] = field(entry["location"], 256)
            if "invitees" in entry:
                record["invitees"] = field(entry["invitees"], 256)
            if "color" in entry:
                if entry["color"] not in ("violet", "amber", "green", "blue", "rose"):
                    raise ValueError("Choose a schedule color.")
                record["color"] = entry["color"]
            clean[group].append(record)
    result = json.dumps(clean, ensure_ascii=False, allow_nan=False)
    if len(result.encode()) > MAX_PROFILE:
        raise ValueError("Profile exceeds 128 KiB.")
    return result


def save(db, uid, data):
    profile = validate(data["profile"])
    sid = data.get("id")
    picture = None
    if data.get("portrait") is not None:
        picture = image(base64.b64decode(data["portrait"], validate=True))
    with db:
        db.execute("BEGIN IMMEDIATE")
        previous = set()
        if sid is not None:
            row = db.execute("SELECT profile FROM seedlings WHERE owner=? AND id=?", (uid, sid)).fetchone()
            if not row or type(sid) is not int:
                raise auth.AuthError("Seedling not found.", 404)
            previous = {b["business"] for b in json.loads(row[0])["businesses"]}
        owned = {r[0] for r in db.execute("SELECT entity FROM business_links WHERE owner=?", (uid,))}
        saved = json.loads(profile)
        if saved["cultivator"]:
            canonical = remember_cultivator(db, uid, saved["cultivator"])
            if canonical != saved["cultivator"]:
                saved["cultivator"] = canonical
                profile = validate(saved)
        if "cultivatorLevel" in data:
            set_cultivator_level(db, uid, saved["cultivator"], data["cultivatorLevel"])
        for entry in saved["businesses"]:
            if entry["business"] not in owned | previous:
                raise ValueError("Choose a business linked to your account.")
        if sid is None:
            if db.execute("SELECT count(*) FROM seedlings WHERE owner=?", (uid,)).fetchone()[0] >= 100:
                raise ValueError("The account already has 100 Seedlings.")
            sid = db.execute("INSERT INTO seedlings(owner,profile) VALUES(?,?)",
                             (uid, profile)).lastrowid
        else:
            db.execute("UPDATE seedlings SET profile=?,updated=CURRENT_TIMESTAMP WHERE id=? AND owner=?",
                       (profile, sid, uid))
        if "scheduleNames" in data:
            update_schedule_names(db, uid, saved["schedules"], data["scheduleNames"])
        if "portrait" in data:
            submit(db, "seedling", sid, uid, picture)
            if picture is None:
                db.execute("UPDATE seedlings SET portrait=NULL WHERE id=?", (sid,))
    return {"id": sid}


def delete(db, uid, sid):
    with db:
        if type(sid) is not int or not db.execute("DELETE FROM seedlings WHERE id=? AND owner=?",
                                                 (sid, uid)).rowcount:
            raise auth.AuthError("Seedling not found.", 404)
        submit(db, "seedling", sid, uid, None)
    return {"ok": True}


def seedlings(db, uid):
    rows = db.execute("""SELECT id,profile,portrait IS NOT NULL,updated FROM seedlings
                         WHERE owner=? ORDER BY updated DESC,id DESC""", (uid,))
    for sid, text, has_image, stamp in rows:
        yield {"id": sid, "profile": json.loads(text), "portrait": bool(has_image), "updated": stamp}


def skill_roster(db, user):
    roster = []
    for entry in seedlings(db, user["id"]):
        profile = entry["profile"]
        roster.append({"name": profile["name"], "skills": profile["skills"],
                       "cultivator": profile.get("cultivator", "")})
    return roster


def details(db, user):
    uid = user["id"]
    email = db.execute("SELECT email FROM accounts WHERE id=?", (uid,)).fetchone()[0]
    avatar = bool(db.execute("SELECT 1 FROM avatars WHERE owner=?", (uid,)).fetchone())
    roster = list(seedlings(db, uid))
    rights = auth.permissions(db, user)
    logos = {r[0] for r in db.execute("SELECT entity FROM society_logos")}
    names = visible(db, user, "society", rights)
    societies = [{"name": n, "logo": n in logos, "edit": user["role"] == "host" or
                  "society.logo" in rights.get((n, "society"), set())} for n in sorted(names, key=str.casefold)]
    links = {r["entity"]: r for r in db.execute("SELECT * FROM business_links")}
    mine = {n for n, r in links.items() if r["owner"] == uid}
    businesses = []
    for name in sorted(mine | visible(db, user, "business", rights), key=str.casefold):
        link = links.get(name)
        association = link["society"] if link else None
        businesses.append({"name": name, "mine": name in mine,
                           "stockAccess": (user["role"] == "host" or "reports.view" in rights.get((name,"business"), ()))
                               and (link is not None or bool(db.execute(
                                   "SELECT 1 FROM retained_entities WHERE entity=? AND kind='business'", (name,)).fetchone())),
                           "edit": name in mine or user["role"] == "host",
                           "editLogo": user["role"] == "host" or
                           "business.logo" in rights.get((name, "business"), set()),
                           "society": association if association in names else None,
                           "restricted": bool(association and association not in names)})
    submissions = [dict(r) for r in db.execute("""SELECT kind,target,picture IS NOT NULL AS pending
                   FROM image_reviews WHERE submitter=?""", (uid,))]
    names = {f"{kind}:{gid}": name for kind, gid, name in db.execute(
        "SELECT kind,game_id,name FROM schedule_names")}
    levels = cultivator_levels(db, uid)
    return {"email": email, "avatar": avatar, "seedlings": roster, "submissions": submissions,
            "cultivators": sorted(levels, key=str.casefold), "cultivatorLevels": levels,
            "scheduleNames": names,
            "societies": societies, "businesses": businesses}


def visible(db, user, kind, rights):
    if user["role"] == "host":
        return {r["entity"] for r in auth.targets(db) if r["kind"] == kind}
    return {name for (name, k), caps in rights.items() if k == kind and caps}


def owners(db):
    return {"accounts": [dict(r) for r in db.execute("SELECT id,username,enabled FROM accounts ORDER BY username")],
            "links": {n: uid for n, uid in db.execute("SELECT entity,owner FROM business_links")}}


def set_owner(db, data):
    name, _ = auth.scope(data["entity"], "business")
    uid = data["owner"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if uid is not None and (type(uid) is not int or not db.execute(
                "SELECT 1 FROM accounts WHERE enabled AND id=?", (uid,)).fetchone()):
            raise ValueError("Choose an active account.")
        db.execute("""INSERT INTO business_links(entity,owner) VALUES(?,?)
                      ON CONFLICT(entity) DO UPDATE SET owner=excluded.owner""", (name, uid))
    return {"ok": True}


def assign_society(db, user, data):
    name, _ = auth.scope(data["entity"], "business")
    target = data["society"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if user["role"] != "host" and not db.execute(
                "SELECT 1 FROM business_links WHERE entity=? AND owner=?", (name, user["id"])).fetchone():
            raise auth.AuthError()
        if target is not None and target not in visible(db, user, "society", auth.permissions(db, user)):
            raise ValueError("Choose an available society.")
        db.execute("""INSERT INTO business_links(entity,society) VALUES(?,?)
                      ON CONFLICT(entity) DO UPDATE SET society=excluded.society""", (name, target))
    return {"ok": True}


def society(db, user, name, write=False):
    key = auth.scope(name, "society")
    if user["role"] != "host":
        caps = auth.permissions(db, user).get(key, set())
        if not caps or (write and "society.logo" not in caps):
            raise auth.AuthError()
    return key[0]


def business_logo(db, user, entity):
    name, _ = auth.require(db, user, "business.logo", entity, "business")
    if not db.execute("""SELECT 1 FROM business_links WHERE entity=?
            UNION ALL SELECT 1 FROM reports WHERE entity=? AND entity_kind='business'
            UNION ALL SELECT 1 FROM retained_entities WHERE entity=? AND kind='business'
            LIMIT 1""", (name, name, name)).fetchone():
        raise auth.AuthError("Business not found.", 404)
    return name


def read_picture(db, user, params):
    kind = params["type"]
    uid = user["id"]
    if kind == "avatar":
        row = db.execute("SELECT picture FROM avatars WHERE owner=?", (uid,)).fetchone()
    elif kind == "seedling":
        row = db.execute("SELECT portrait FROM seedlings WHERE id=? AND owner=?",
                         (int(params["id"]), uid)).fetchone()
    elif kind == "society":
        name = society(db, user, params["entity"])
        row = db.execute("SELECT picture FROM society_logos WHERE entity=?", (name,)).fetchone()
    elif kind == "business":
        name, _ = auth.scope(params["entity"], kind)
        row = db.execute("SELECT picture FROM business_logos WHERE entity=?", (name,)).fetchone()
    else:
        raise ValueError("Unknown picture type.")
    if not row or not row[0]:
        raise auth.AuthError("Image not found.", 404)
    return row[0]


def write_picture(db, user, params, payload):
    kind = params["type"]
    if kind == "society":
        key = society(db, user, params["entity"], write=True)
        table, column = "society_logos", "entity"
    elif kind == "business":
        key = business_logo(db, user, params["entity"])
        table, column = "business_logos", "entity"
    elif kind == "avatar":
        key = user["id"]
        table, column = "avatars", "owner"
    else:
        raise ValueError("Use the Seedling editor to update portraits.")
    picture = image(payload) if payload is not None else None
    with db:
        db.execute("BEGIN IMMEDIATE")
        if kind == "society":
            society(db, user, key, write=True)
        elif kind == "business":
            business_logo(db, user, key)
        submit(db, kind, key, user["id"], picture)
        if payload is None:
            db.execute(f"DELETE FROM {table} WHERE {column}=?", (key,))
    return {"ok": True, "pending": picture is not None}


def submit(db, kind, key, uid, picture):
    # Never reuse a review ID after replacement. A stale browser must not approve unseen bytes.
    db.execute("DELETE FROM image_reviews WHERE kind=? AND target=?", (kind, str(key)))
    if picture is not None:
        db.execute("INSERT INTO image_reviews(kind,target,submitter,picture) VALUES(?,?,?,?)",
                   (kind, str(key), uid, picture))


def review_queue(db):
    return [dict(r) for r in db.execute("""SELECT r.id,r.kind,r.target,r.submitted,a.username
            FROM image_reviews r JOIN accounts a ON r.submitter=a.id
            WHERE r.picture IS NOT NULL ORDER BY r.id""")]


def pending_image(db, rid):
    record = db.execute("SELECT * FROM image_reviews WHERE id=? AND picture IS NOT NULL", (rid,)).fetchone()
    if not record:
        raise auth.AuthError("Submission changed or removed. Refresh the queue.", 404)
    return record


def review(db, data, token):
    if type(data.get("id")) is not int or data.get("decision") not in ("approve", "reject"):
        raise ValueError("Choose an image and a decision.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        user = auth.current(db, token)
        if not user:
            raise auth.AuthError("Sign in required.", 401)
        auth.host_only(user)
        record = pending_image(db, data["id"])
        if data["decision"] == "reject":
            # Only the status is retained for the submitter.
            db.execute("UPDATE image_reviews SET picture=NULL WHERE id=?", (record["id"],))
            return {"ok": True}
        uid, key, picture = record["submitter"], record["target"], record["picture"]
        author = db.execute("SELECT id,role FROM accounts WHERE id=? AND enabled=1", (uid,)).fetchone()
        if not author:
            raise ValueError("The submitting account is disabled.")
        if record["kind"] in ("lot","building"):
            from ssm_properties import approve_photo
            approve_photo(db,author,record)
        elif record["kind"] == "society":
            society(db, author, key, write=True)
            db.execute("INSERT OR REPLACE INTO society_logos(entity,picture) VALUES(?,?)", (key, picture))
        elif record["kind"] == "business":
            business_logo(db, author, key)
            db.execute("INSERT OR REPLACE INTO business_logos(entity,picture) VALUES(?,?)", (key, picture))
        elif record["kind"] == "avatar":
            db.execute("INSERT OR REPLACE INTO avatars(owner,picture) VALUES(?,?)", (uid, picture))
        elif record["kind"] == "seedling":
            if not db.execute("UPDATE seedlings SET portrait=? WHERE id=? AND owner=?",
                              (picture, key, uid)).rowcount:
                raise ValueError("This Seedling no longer exists.")
        db.execute("DELETE FROM image_reviews WHERE id=?", (record["id"],))
    return {"ok": True}
