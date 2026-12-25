"""Hold applicants outside the member directory until an authorized reviewer admits them."""
import base64
import json
import sqlite3
import time

import ssm_auth as auth
import ssm_profiles as profiles


RANKS = {
    "host": ("guest", "citizen", "parliament", "leader", "host"),
    "leader": ("guest", "citizen", "parliament"),
    "parliament": ("guest", "citizen"),
}


def profile_text(profile):
    text = profiles.validate(profile)
    clean = json.loads(text)
    if any(not clean[k] or not clean[k].isprintable() for k in ("cultivator","society","name")):
        raise ValueError("Enter your Cultivator, society and main character on single lines.")
    if clean["businesses"]:
        raise ValueError("Link businesses after approval.")
    return text


def register(db, data):
    if not auth.ready(db):
        raise auth.AuthError("Host setup required.", 503)
    if set(data) - {"username","email","password","name","cultivator","society"}:
        raise ValueError("Unexpected registration fields.")
    username, email = auth.profile(data.get("username"), data.get("email",""))
    profile = profile_text({k:data.get(k,"") for k in ("name","cultivator","society")})
    hashed = auth.encode(data.get("password"))
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("""SELECT 1 FROM accounts WHERE username=? OR email=?
                      UNION ALL SELECT 1 FROM registrations WHERE username=? OR email=?""",
                      (username,email,username,email)).fetchone():
            raise auth.AuthError("That username or email is in use or reserved. Sign in or choose another.", 409)
        key = db.execute("INSERT INTO registrations(username,email,password_hash,profile) VALUES(?,?,?,?)",
                         (username,email,hashed,profile)).lastrowid
        return auth.applicant_session(db, key)


def applicant(db, token, *, picture=False):
    fields = "r.portrait" if picture else "r.id,r.username,r.profile,r.level,r.revision,r.portrait IS NOT NULL AS image"
    return db.execute(f"""SELECT {fields} FROM registrations r JOIN applicant_sessions s ON r.id=s.application
                       WHERE s.digest=? AND s.expires>?""", (auth.digest(token),int(time.time()))).fetchone()


def details(row):
    return dict(username=row["username"],profile=json.loads(row["profile"]),level=row["level"],
                revision=row["revision"],portrait=bool(row["image"]))


def save(db, token, data):
    if set(data) - {"revision","profile","level","portrait"}:
        raise ValueError("Edit only your main character.")
    profile = profile_text(data["profile"])
    level = data.get("level")
    if level is not None and (type(level) is not int or not 0 <= level < 2**53):
        raise ValueError("Enter a whole Cultivator level or leave it blank.")
    picture = None
    if data.get("portrait") is not None:
        picture = profiles.image(base64.b64decode(data["portrait"],validate=True))
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = applicant(db, token)
        if not row:
            raise auth.AuthError("Session ended. Sign in again.",401)
        if type(data.get("revision")) is not int or row["revision"] != data["revision"]:
            raise auth.AuthError("Your draft changed in another window. Reload before editing.",409)
        db.execute("""UPDATE registrations SET profile=?,level=?,revision=revision+1,
                      portrait=CASE WHEN ? THEN ? ELSE portrait END WHERE id=?""",
                   (profile,level,"portrait" in data,picture,row["id"]))
        return details(applicant(db,token))


def ranks(user):
    if not user or user["role"] not in RANKS:
        raise auth.AuthError()
    return RANKS[user["role"]]


def queue(db, user):
    roles = ranks(user)
    items = []
    for row in db.execute("SELECT id,username,submitted,profile,revision FROM registrations ORDER BY id"):
        profile = json.loads(row["profile"])
        items.append({k:row[k] for k in ("id","username","submitted","revision")} |
                     {k:profile[k] for k in ("name","cultivator","society")})
    return {"roles":roles,"applications":items}


def review(db, token, data):
    with db:
        db.execute("BEGIN IMMEDIATE")
        allowed = ranks(auth.current(db,token))
        key = data.get("id")
        if type(key) is not int:
            raise ValueError("Choose an application.")
        row = db.execute("SELECT * FROM registrations WHERE id=?", (key,)).fetchone()
        if not row or type(data.get("revision")) is not int or row["revision"] != data["revision"]:
            raise auth.AuthError("The application changed or was reviewed. Refresh the list.",409)
        if data.get("decision") == "approve":
            role = data.get("role")
            if role not in allowed:
                raise auth.AuthError("You cannot assign that rank.")
            if role == "host" and data.get("confirmHost") != row["username"]:
                raise ValueError("Confirm the username to grant full Host access.")
            try:
                uid = db.execute("INSERT INTO accounts(username,email,password_hash,role) VALUES(?,?,?,?)",
                                 (row["username"],row["email"],row["password_hash"],role)).lastrowid
            except sqlite3.IntegrityError:
                raise auth.AuthError("The username or email is already assigned.",409) from None
            name = json.loads(row["profile"])["cultivator"]
            profiles.remember_cultivator(db,uid,name)
            profiles.set_cultivator_level(db,uid,name,row["level"])
            sid = db.execute("INSERT INTO seedlings(owner,profile) VALUES(?,?)", (uid,row["profile"])).lastrowid
            if row["portrait"]:
                profiles.submit(db,"seedling",sid,uid,row["portrait"])
        elif data.get("decision") != "reject":
            raise ValueError("Choose approve or reject.")
        db.execute("DELETE FROM registrations WHERE id=?", (key,))
    return {"ok":True}
