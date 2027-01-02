"""Local accounts, revocable sessions and entity-scoped authorization."""
from collections import deque
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time

ROLES = ("leader", "parliament", "citizen", "guest")
CAPABILITIES = {"reports.view": "View reports", "reports.post": "Post reports",
                "transactions.sender": "View transaction sender",
                "transactions.recipient": "View transaction recipient",
                "business.logo": "Manage business logo",
                "business.stockpiles": "Manage branches, counts, hospital stock, production and targets (requires View reports)",
                "society.logo": "Manage society logo", "society.link": "List society for business assignment",
                "society.market": "Upload market CSV",
                "society.stockpiles": "Manage stockpile targets and society hospital stock (requires View reports)",
                "society.projects": "Manage projects (Leaders by default, requires View reports, excludes Guests)"}
SESSION_SECONDS = 12 * 3600
_PASSWORD_SLOTS = threading.BoundedSemaphore(2)


class AuthError(Exception):
    def __init__(self, message="Access denied.", status=403):
        super().__init__(message)
        self.status = status


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT UNIQUE COLLATE NOCASE, role TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1, password_hash TEXT NOT NULL);
        -- The first Host still requires terminal setup. Further Hosts require Host approval.
        DROP INDEX IF EXISTS single_host;
        CREATE TABLE IF NOT EXISTS sessions(
            digest BLOB PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id)
            ON DELETE CASCADE, expires INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS sessions_account ON sessions(account);
        CREATE TABLE IF NOT EXISTS registrations(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL, profile TEXT NOT NULL,
            portrait BLOB, level INTEGER, revision INTEGER NOT NULL DEFAULT 1,
            submitted TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS applicant_sessions(
            digest BLOB PRIMARY KEY, application INTEGER NOT NULL REFERENCES registrations(id)
            ON DELETE CASCADE, expires INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS applicant_owner ON applicant_sessions(application);
        CREATE TABLE IF NOT EXISTS access_rules(
            subject TEXT NOT NULL, kind TEXT NOT NULL, entity TEXT NOT NULL,
            capability TEXT NOT NULL, allowed INTEGER NOT NULL CHECK(allowed IN (0,1)),
            PRIMARY KEY(subject,kind,entity,capability));
    """)


def ready(db):
    return db.execute("SELECT 1 FROM accounts WHERE role='host'").fetchone() is not None


def _text(value):
    if not isinstance(value, str):
        raise ValueError("Expected text.")
    return value.strip()


def profile(username, email):
    username = _text(username)
    email = _text(email) or None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", username):
        raise ValueError("Use 1–64 letters or numbers, with optional dots, underscores and hyphens.")
    if email and (not email.isascii() or len(email) > 254 or
                  not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
        raise ValueError("Enter a valid email address or leave it blank.")
    return username, email


def _derive(password, salt):
    if not _PASSWORD_SLOTS.acquire(blocking=False):
        raise AuthError("Please retry in a few seconds.", 429)
    try:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1,
                              maxmem=192 * 1024**2, dklen=32).hex()
    finally:
        _PASSWORD_SLOTS.release()


def encode(password):
    if not isinstance(password, str) or not 9 <= len(password) <= 256 or not password.strip():
        raise ValueError("Use a password of 9–256 characters.")
    salt = secrets.token_bytes(16)
    return "scrypt-v1$" + salt.hex() + "$" + _derive(password, salt)


def matches(password, encoded):
    if not isinstance(password, str) or len(password) > 256:
        return False
    scheme, salt, expected = encoded.split("$")
    return scheme == "scrypt-v1" and hmac.compare_digest(_derive(password, bytes.fromhex(salt)), expected)


def setup_host(db, username, password, email="", *, reset=False):
    """Terminal bootstrap and named Host password recovery."""
    username, email = profile(username, email)
    hashed = encode(password)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if reset:
            row = db.execute("SELECT id FROM accounts WHERE role='host' AND username=?", (username,)).fetchone()
            if not row:
                raise ValueError("No matching host account.")
            db.execute("UPDATE accounts SET password_hash=? WHERE id=?", (hashed, row[0]))
            db.execute("DELETE FROM sessions WHERE account=?", (row[0],))
        elif ready(db):
            raise ValueError("The host already exists.")
        else:
            db.execute("INSERT INTO accounts(username,email,role,password_hash) VALUES(?,?,'host',?)",
                       (username, email, hashed))


class LoginLimiter:
    """Bound both password work and memory, including attempts with unknown names."""
    def __init__(self):
        self.attempts = deque()
        self.lock = threading.Lock()

    def check(self, address, name):
        now = time.monotonic()
        with self.lock:
            while self.attempts and self.attempts[0][0] < now - 300:
                self.attempts.popleft()
            if (len(self.attempts) >= 600 or
                    sum(ip == address for _, ip, _ in self.attempts) >= 40 or
                    sum(login == name for _, _, login in self.attempts) >= 10):
                raise AuthError("Too many sign-in attempts. Try again in five minutes.", 429)
            self.attempts.append((now, address, name))


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def applicant_session(db, application):
    token = "pending." + secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM applicant_sessions WHERE expires<=?", (now,))
    db.execute("INSERT INTO applicant_sessions VALUES(?,?,?)", (digest(token), application, now+SESSION_SECONDS))
    return token


def login(db, identity, password, limiter, address):
    identity = _text(identity).lower()[:255]
    limiter.check(address, identity)
    row = db.execute("""SELECT id,enabled,password_hash,0 AS pending FROM accounts WHERE username=? OR email=?
                      UNION ALL SELECT id,1,password_hash,1 FROM registrations WHERE username=? OR email=?""",
                     (identity,)*4).fetchone()
    encoded = row["password_hash"] if row else "scrypt-v1$" + "0"*32 + "$" + "0"*64
    if not matches(password, encoded) or not row or not row["enabled"]:
        raise AuthError("Incorrect username, email or password.", 401)
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with db:
        if row["pending"]:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM registrations WHERE id=? AND password_hash=?",
                              (row["id"], encoded)).fetchone():
                raise AuthError("Please sign in again.", 401)
            return applicant_session(db, row["id"])
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        # Account changes during verification cannot revive a revoked session.
        saved = db.execute("""INSERT INTO sessions(digest,account,expires)
            SELECT ?,id,? FROM accounts WHERE id=? AND enabled=1 AND password_hash=?""",
            (digest(token), now + SESSION_SECONDS, row["id"], encoded))
        if not saved.rowcount:
            raise AuthError("Please sign in again.", 401)
    return token


def current(db, token):
    if not token:
        return None
    row = db.execute("""SELECT a.id,a.username,a.role FROM sessions s JOIN accounts a ON a.id=s.account
        WHERE s.digest=? AND s.expires>? AND a.enabled=1""", (digest(token), int(time.time()))).fetchone()
    return dict(row) if row else None


def change_password(db, user, data):
    old = db.execute("SELECT password_hash FROM accounts WHERE id=?", (user["id"],)).fetchone()[0]
    if not matches(data.get("current"), old):
        raise AuthError("Current password is incorrect.")
    hashed = encode(data.get("password"))
    with db:
        if not db.execute("UPDATE accounts SET password_hash=? WHERE id=? AND password_hash=?",
                          (hashed, user["id"], old)).rowcount:
            raise AuthError("Please sign in again.", 401)
        db.execute("DELETE FROM sessions WHERE account=?", (user["id"],))


def host_only(user):
    if user["role"] != "host":
        raise AuthError()


def save_account(db, data):
    username, email = profile(data.get("username"), data.get("email", ""))
    role, enabled, uid = data.get("role"), data.get("enabled", True), data.get("id")
    if role not in ROLES or type(enabled) is not bool:
        raise ValueError("Select a non-host role and a valid account status.")
    password = data.get("password", "")
    hashed = encode(password) if password or uid is None else None
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM registrations WHERE username=? OR email=?", (username,email)).fetchone():
                raise ValueError("Username or email is reserved by a pending registration.")
            if uid is None:
                uid = db.execute("""INSERT INTO accounts(username,email,role,enabled,password_hash)
                    VALUES(?,?,?,?,?)""", (username, email, role, enabled, hashed)).lastrowid
            else:
                if type(uid) is not int or not db.execute("""UPDATE accounts
                    SET username=?,email=?,role=?,enabled=?,password_hash=coalesce(?,password_hash)
                    WHERE id=? AND role!='host'""", (username, email, role, enabled, hashed, uid)).rowcount:
                    raise ValueError("Select an existing non-host account.")
                db.execute("DELETE FROM sessions WHERE account=?", (uid,))
    except sqlite3.IntegrityError:
        raise ValueError("Username or email is already in use.") from None
    return uid


def scope(entity, kind):
    entity = _text(entity)
    if not entity or len(entity) > 256 or kind not in ("business", "society") or "\0" in entity:
        raise ValueError("Specify a business or society and its name.")
    return entity, kind


def save_rules(db, data):
    entity, kind = scope(data.get("entity"), data.get("kind"))
    subject = _text(data.get("subject"))
    if subject not in ("role:" + r for r in ROLES):
        if not db.execute("SELECT 1 FROM accounts WHERE 'user:'||id=? AND role!='host'", (subject,)).fetchone():
            raise ValueError("Select an account or role.")
    settings = data.get("settings")
    if not isinstance(settings, dict) or not settings:
        raise ValueError("Select permissions.")
    with db:
        for key, value in settings.items():
            if (key not in CAPABILITIES or value not in ("allow", "deny", "inherit")
                    or (key.startswith("society.") and kind != "society")
                    or (key.startswith("business.") and kind != "business")):
                raise ValueError("Invalid permission.")
            params = (subject, kind, entity, key)
            if value == "inherit":
                db.execute("DELETE FROM access_rules WHERE subject=? AND kind=? AND entity=? AND capability=?", params)
            else:
                db.execute("INSERT OR REPLACE INTO access_rules VALUES(?,?,?,?,?)", (*params, value == "allow"))


def permissions(db, user):
    role, personal = "role:" + user["role"], "user:" + str(user["id"])
    # Owners can submit logos by default. Explicit role and account rules still apply.
    result = {(name, "business"): {"business.logo"} for name, in db.execute(
        "SELECT entity FROM business_links WHERE owner=?", (user["id"],))}
    for row in db.execute("""SELECT * FROM access_rules WHERE subject IN (?,?)
                            ORDER BY CASE WHEN subject=? THEN 1 ELSE 0 END""", (role, personal, personal)):
        defaults = {"society.projects"} if role == "role:leader" and row["kind"] == "society" else set()
        rights = result.setdefault((row["entity"], row["kind"]), defaults)
        if row["allowed"]:
            rights.add(row["capability"])
        else:
            rights.discard(row["capability"])
    # A field grant by itself must not enable entity management or society assignment.
    for rights in result.values():
        if "reports.view" not in rights:
            rights.difference_update(("transactions.sender", "transactions.recipient", "society.projects"))
        if role == "role:guest":
            rights.discard("society.projects")
    return result


def report_access(db, user, entity, kind):
    """Party grants only extend report access on this exact entity."""
    target = scope(entity, kind)
    rights = CAPABILITIES if user["role"] == "host" else permissions(db, user).get(target, ())
    if "reports.view" not in rights:
        raise AuthError()
    parties = {field for field in ("sender", "recipient") if "transactions." + field in rights}
    return target[0], target[1], parties


def require(db, user, capability, entity, kind):
    target = scope(entity, kind)
    if capability not in CAPABILITIES or (user["role"] != "host" and
            capability not in permissions(db, user).get(target, set())):
        raise AuthError()
    return target


def targets(db):
    return [dict(r) for r in db.execute("""SELECT entity,entity_kind AS kind FROM reports
                UNION SELECT entity,kind FROM access_rules
                UNION SELECT entity,kind FROM retained_entities
                UNION SELECT entity,'society' FROM society_logos
                UNION SELECT target,'society' FROM image_reviews WHERE kind='society' AND picture IS NOT NULL
                UNION SELECT entity,'business' FROM business_links ORDER BY kind,entity""")]


def admin_data(db):
    return {
        "roles": ROLES, "capabilities": CAPABILITIES,
        "accounts": [dict(r) for r in db.execute(
            "SELECT id,username,email,role,enabled FROM accounts WHERE role!='host' ORDER BY username")],
        "rules": [dict(r) for r in db.execute("SELECT * FROM access_rules ORDER BY kind,entity,subject")],
        "targets": targets(db)
    }
