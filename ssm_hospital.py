"""Hospital Stock snapshots from the SEED Medical Supplies Scanner."""
import csv
from dataclasses import dataclass
import io
import json
import re

import ssm_auth as auth
import ssm_properties

MAX_BYTES = 128 * 1024
HEADERS = ("supply", "type", "on hand", "status")


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS hospital_stock(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity TEXT NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('society','business','building','seedling','cultivator')),
            business TEXT,
            building INTEGER REFERENCES properties(id) ON DELETE CASCADE,
            seedling INTEGER REFERENCES seedlings(id) ON DELETE CASCADE,
            owner INTEGER REFERENCES accounts(id) ON DELETE CASCADE,
            cultivator TEXT,
            imported TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            supplies TEXT NOT NULL,
            FOREIGN KEY(owner,cultivator) REFERENCES cultivators(owner,name)
                ON UPDATE CASCADE ON DELETE CASCADE);
        CREATE INDEX IF NOT EXISTS hospital_link ON hospital_stock(
            entity,kind,business,building,seedling,owner,cultivator,id);
    """)


def parse(text):
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES or "\ufffd" in text:
        raise ValueError("Choose a UTF-8 SMSS CSV up to 128 KiB.")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    headers = [s.strip().casefold() for s in next(reader, [])]
    if sorted(headers) != sorted(HEADERS):
        raise ValueError("Choose an SMSS export with Supply, Type, On hand and Status.")
    items = {}
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        line = reader.line_num
        if len(cells) != len(headers):
            raise ValueError(f"Expected four columns on row {line}.")
        row = dict(zip(headers, (c.strip() for c in cells)))
        name, group, quantity = (row[h] for h in HEADERS[:3])
        if not name or not name.isprintable() or len(name) > 160 or name[0] in "=+-@":
            raise ValueError(f"Check the supply name on row {line}.")
        if name.casefold() in items:
            raise ValueError(f"Duplicate supply on row {line}. Use one row per supply.")
        if group not in ("Medication", "First Aid", "Equipment"):
            raise ValueError(f"Check Type on row {line}. Use Medication, First Aid or Equipment.")
        if not re.fullmatch(r"[0-9]{1,12}", quantity):
            raise ValueError(f"Use a nonnegative whole quantity on row {line} (up to 12 digits).")
        count = int(quantity)
        if row["status"].casefold() != ("in stock" if count else "missing"):
            raise ValueError(f"Status disagrees with On hand on row {line}. Use Missing for zero or In stock otherwise.")
        items[name.casefold()] = dict(supply=name, type=group, count=count)
        if len(items) > 500:
            raise ValueError("Import up to 500 supplies per snapshot.")
    if not items:
        raise ValueError("No supply rows found in this file.")
    return [items[key] for key in sorted(items)]


@dataclass(frozen=True)
class Destination:
    kind: str
    name: str
    editable: bool
    business: str | None = None
    building: int | None = None
    seedling: int | None = None
    owner: int | None = None
    cultivator: str | None = None

    def parameters(self, entity):
        # Keep counts from a private building private if it later changes hands.
        return (entity, self.kind, self.business, self.building, self.seedling, self.owner, self.cultivator)

    def public(self):
        return dict(kind=self.kind, name=self.name, key=str(self.building or self.seedling or self.name),
                    editable=self.editable, private=self.owner is not None, business=self.business)


def destinations(db, user, entity):
    rights = auth.permissions(db, user)
    host = user["role"] == "host"
    uid = user["id"]
    targets = auth.targets(db)
    if not any(t["kind"] == "society" and t["entity"] == entity for t in targets):
        raise ValueError("Choose an existing society.")
    yield Destination("society", entity, host or "society.stockpiles" in rights.get((entity, "society"), ()))
    links = dict(db.execute("SELECT entity,society FROM business_links"))
    businesses = set()
    for t in targets:
        name = t["entity"]
        if t["kind"] != "business" or links.get(name) not in (None, entity):
            continue
        caps = rights.get((name, "business"), ())
        if host or "reports.view" in caps:
            businesses.add(name)
            yield Destination("business", name, host or "business.stockpiles" in caps, business=name)
    for p in ssm_properties.records(db, user):
        business = p["business"]
        if p["kind"] != "building" or (business and business not in businesses):
            continue
        yield Destination("building", p["name"], p["editable"], business=business,
                          building=p["id"], owner=None if business else uid)
    for sid, profile in db.execute("SELECT id,profile FROM seedlings WHERE owner=?", (uid,)):
        yield Destination("seedling", json.loads(profile)["name"], True, seedling=sid, owner=uid)
    for name, in db.execute("SELECT name FROM cultivators WHERE owner=?", (uid,)):
        yield Destination("cultivator", name, True, cultivator=name, owner=uid)


MATCH = """entity=? AND kind=? AND business IS ? AND building IS ? AND seedling IS ?
           AND owner IS ? AND cultivator IS ?"""


def handle(db, user, data, *, write=False):
    entity, _ = auth.require(db, user, "reports.view", data.get("entity"), "society")
    choices = list(destinations(db, user, entity))
    kind = data.get("kind", "society")
    key = data.get("key", entity)
    link = next((c for c in choices if c.kind == kind and c.public()["key"] == key), None)
    if not link or (write and not link.editable):
        raise auth.AuthError()
    args = link.parameters(entity)
    latest = db.execute(f"SELECT id,supplies FROM hospital_stock WHERE {MATCH} ORDER BY id DESC LIMIT 1",
                        args).fetchone()
    revision = latest[0] if latest else 0
    if write:
        if type(data.get("revision")) is not int or data["revision"] != revision or data.get("link") != link.public():
            raise auth.AuthError("The link or count changed. Reload Hospital Stock and review it again.", 409)
        action = data.get("action")
        if action == "remove" and latest:
            db.execute("DELETE FROM hospital_stock WHERE id=?", (revision,))
            return {"message": "Removed the latest snapshot."}
        if action not in ("preview", "import"):
            raise ValueError("Choose a Hospital Stock action.")
        rows = parse(data.get("csv"))
        if latest and rows == json.loads(latest[1]):
            return {"message": "These counts already match the latest snapshot."}
        if action == "preview":
            return {"rows": rows}
        db.execute("""INSERT INTO hospital_stock(entity,kind,business,building,seedling,owner,cultivator,supplies)
                      VALUES(?,?,?,?,?,?,?,?)""", (*args, json.dumps(rows)))
        return {"message": f"Imported {len(rows)} supplies for {link.name}."}
    history = [dict(r) for r in db.execute(
        f"SELECT id,imported FROM hospital_stock WHERE {MATCH} ORDER BY id DESC", args)]
    selected = int(data.get("snapshot", revision))
    if selected == revision:
        rows = json.loads(latest[1]) if latest else []
    else:
        record = db.execute(f"SELECT supplies FROM hospital_stock WHERE {MATCH} AND id=?", (*args, selected)).fetchone()
        if not record:
            raise auth.AuthError("Snapshot unavailable.", 404)
        rows = json.loads(record[0])
    return dict(links=[c.public() for c in choices], link=link.public(), rows=rows,
                history=history, revision=revision, selected=selected)
