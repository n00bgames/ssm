"""Host-created SQLite snapshots, independent of the updater's rollback files."""
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading

import ssm_auth as auth

_LOCK = threading.Lock()
_NAME = re.compile(r"manual-[0-9]{8}T[0-9]{12}Z\.sqlite3")


def folder(db):
    source = Path(db.execute("PRAGMA database_list").fetchone()[2])
    directory = source.parent / "backups"
    if directory.is_symlink():
        raise ValueError("Backup directory unavailable.")
    return directory


def describe(path):
    stat = path.stat()
    return {"name": path.name, "size": stat.st_size,
            "created": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()}


def listing(db):
    root = folder(db)
    if not root.exists():
        return []
    return [describe(p) for p in sorted(root.iterdir(), reverse=True)
            if _NAME.fullmatch(p.name) and not p.is_symlink() and p.is_file()]


def create(db):
    if not _LOCK.acquire(blocking=False):
        raise auth.AuthError("A backup is already running.", 409)
    try:
        root = folder(db)
        root.mkdir(mode=0o700, exist_ok=True)
        name = datetime.now(timezone.utc).strftime("manual-%Y%m%dT%H%M%S%fZ.sqlite3")
        with tempfile.TemporaryDirectory(dir=root) as staging:
            temp = Path(staging) / name
            with closing(sqlite3.connect(temp)) as copy:
                db.backup(copy, pages=256)
                copy.execute("PRAGMA secure_delete=ON")
                with copy:
                    copy.execute("DELETE FROM sessions")
                    copy.execute("DELETE FROM applicant_sessions")
                    copy.execute("DELETE FROM deployment")
                copy.execute("VACUUM")
                if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)] or copy.execute(
                        "PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Database backup failed validation.")
            os.chmod(temp, 0o600)
            temp.rename(root / name)
        return describe(root / name)
    except (OSError, sqlite3.Error) as exc:
        raise ValueError("Backup failed. Check server disk space and permissions.") from exc
    finally:
        _LOCK.release()


def download(db, token, data, limiter):
    name = data.get("name")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError("Select a manual backup.")
    limiter.check("backup", "host")
    actor = auth.current(db, token)
    if not actor or actor["role"] != "host":
        raise auth.AuthError()
    old = db.execute("SELECT password_hash FROM accounts WHERE role='host' AND id=?", (actor["id"],)).fetchone()
    if not old or not auth.matches(data.get("password"), old[0]):
        raise auth.AuthError("Current Host password is incorrect.")
    user = auth.current(db, token)
    if not user or user["role"] != "host":
        raise auth.AuthError()
    path = folder(db) / name
    if path.is_symlink() or not path.is_file():
        raise auth.AuthError("Backup unavailable.", 404)
    return path
