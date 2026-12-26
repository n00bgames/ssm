"""Private residential and permission-scoped business lots and buildings. Storage is independent of all business reports."""
import io
import json
from PIL import Image, ImageOps

import ssm_auth as auth
import ssm_branches as stock
import ssm_profiles as profiles
import ssm_stockpiles as stockpiles

MAX_UPLOAD = 16 * 1024 * 1024
MAX_PHOTO = 160 * 1024


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS properties(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK(kind IN ('lot','building')),
            name TEXT NOT NULL, usage TEXT NOT NULL, location TEXT NOT NULL,
            lot INTEGER REFERENCES properties(id) ON DELETE SET NULL,
            seedling INTEGER REFERENCES seedlings(id) ON DELETE SET NULL,
            cultivator TEXT NOT NULL, society TEXT NOT NULL, revision TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS properties_owner ON properties(owner,kind);
        CREATE INDEX IF NOT EXISTS property_lot ON properties(lot);
        CREATE TABLE IF NOT EXISTS property_photos(
            property_id INTEGER PRIMARY KEY REFERENCES properties(id) ON DELETE CASCADE,
            picture BLOB NOT NULL);
        CREATE TRIGGER IF NOT EXISTS property_photo_cleanup AFTER DELETE ON properties
        BEGIN
            DELETE FROM image_reviews WHERE kind=OLD.kind AND target=CAST(OLD.id AS TEXT);
        END;
        CREATE TABLE IF NOT EXISTS property_businesses(
            lot INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
            branch INTEGER NOT NULL UNIQUE REFERENCES stock_branches(id) ON DELETE CASCADE);
        CREATE INDEX IF NOT EXISTS property_links ON property_businesses(lot);
        CREATE TRIGGER IF NOT EXISTS property_branch_removed BEFORE DELETE ON stock_branches
        BEGIN
            UPDATE properties SET revision=hex(randomblob(16))
                WHERE id IN (SELECT lot FROM property_businesses WHERE branch=OLD.id);
            UPDATE properties SET usage='Residential',revision=hex(randomblob(16))
                WHERE id IN (SELECT lot FROM property_businesses WHERE branch=OLD.id)
                AND NOT EXISTS (SELECT 1 FROM property_businesses WHERE lot=properties.id AND branch!=OLD.id);
            UPDATE properties SET usage='Residential',revision=hex(randomblob(16)),
                lot=CASE WHEN owner=(SELECT p.owner FROM properties p WHERE p.id=properties.lot)
                         THEN lot ELSE NULL END
                WHERE lot IN (SELECT l.lot FROM property_businesses l JOIN properties p ON p.id=l.lot
                              WHERE l.branch=OLD.id AND p.usage='Residential');
        END;
        CREATE TABLE IF NOT EXISTS property_stocktakes(
            property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
            tau INTEGER NOT NULL, complete INTEGER NOT NULL, containers TEXT NOT NULL,
            revision TEXT NOT NULL, PRIMARY KEY(property_id,tau));
        CREATE TABLE IF NOT EXISTS property_goals(
            property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
            resource TEXT NOT NULL, minimum INTEGER NOT NULL,target INTEGER NOT NULL,
            revision TEXT NOT NULL,PRIMARY KEY(property_id,resource));
        CREATE TRIGGER IF NOT EXISTS property_cultivator_rename AFTER UPDATE OF name ON cultivators
        BEGIN
            UPDATE properties SET cultivator=NEW.name,revision=hex(randomblob(16))
                WHERE owner=OLD.owner AND cultivator=OLD.name;
        END;
        CREATE TRIGGER IF NOT EXISTS property_cultivator_clear AFTER DELETE ON cultivators
        BEGIN
            UPDATE properties SET cultivator='',revision=hex(randomblob(16))
                WHERE owner=OLD.owner AND cultivator=OLD.name;
        END;
    """)


def allowed(user,rights,business,capability):
    return user["role"]=="host" or capability in rights.get((business,"business"),())


def records(db,user,key=None):
    # Each lot's branches must belong to a single business. Buildings inherit
    # the lot's access rules, never its counts, assignments or watchlist.
    rights = auth.permissions(db,user)
    query = """SELECT p.*,s.profile,EXISTS(SELECT 1 FROM property_photos WHERE property_id=p.id) AS photo
               FROM properties p
               LEFT JOIN seedlings s ON s.id=p.seedling"""
    rows = db.execute(query+" WHERE p.id=?", (key,)) if key is not None else db.execute(query)
    links = {}
    businesses = {}
    for lot,business,branch in db.execute("""SELECT l.lot,b.entity,b.id FROM property_businesses l
            JOIN stock_branches b ON b.id=l.branch"""):
        links.setdefault(lot,[]).append(branch)
        businesses[lot] = business
    for r in rows:
        owner = r["owner"]==user["id"]
        branches = links.get(r["lot"] or r["id"],[])
        business = businesses.get(r["lot"] or r["id"])
        if business:
            if not allowed(user,rights,business,"reports.view"):
                continue
            editable = allowed(user,rights,business,"business.stockpiles")
        else:
            if not owner:
                continue
            editable = True
        record = dict(r)
        profile = record.pop("profile")
        del record["owner"]
        record.update(mine=owner,business=business,branches=branches,editable=editable,
                      assigned=json.loads(profile)["name"] if profile else "")
        if not owner:
            record["seedling"] = None
        yield record


def access(db,user,key,write=False):
    if type(key) is not int:
        raise ValueError("Choose a property.")
    row = next(records(db,user,key),None)
    if not row:
        raise auth.AuthError("Property unavailable.",404)
    if write and not row["editable"]:
        raise auth.AuthError()
    return row


def compress_photo(data):
    if not data or len(data)>MAX_UPLOAD:
        raise ValueError("Choose a screenshot up to 16 MiB.")
    if not profiles.IMAGE_SLOTS.acquire(blocking=False):
        raise ValueError("Image processing is busy. Try again shortly.")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG","JPEG","WEBP")) as source:
            if source.width*source.height>24_000_000 or getattr(source,"is_animated",False):
                raise ValueError("Choose one still screenshot up to 24 megapixels.")
            source.thumbnail((960,960),Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.info.clear()
        for size,quality in ((960,80),(960,67),(800,65),(640,60),(448,55)):
            image.thumbnail((size,size),Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output,"WEBP",quality=quality)
            if output.tell()<=MAX_PHOTO:
                return output.getvalue()
        raise ValueError("Crop the screenshot and try again.")
    except (Image.DecompressionBombError,OSError,SyntaxError,OverflowError) as exc:
        raise ValueError("Choose a valid PNG, JPEG or WebP screenshot.") from exc
    finally:
        profiles.IMAGE_SLOTS.release()


def read_photo(db,user,key):
    access(db,user,key)
    row = db.execute("SELECT picture FROM property_photos WHERE property_id=?", (key,)).fetchone()
    if not row:
        raise auth.AuthError("Screenshot unavailable.",404)
    return row[0]


def change_photo(db,user,key,action,picture):
    place = access(db,user,key,True)
    if action=="submit":
        profiles.submit(db,place["kind"],key,user["id"],picture)
    elif action=="withdraw":
        db.execute("DELETE FROM image_reviews WHERE kind=? AND target=? AND submitter=?",
                   (place["kind"],str(key),user["id"]))
    elif action=="remove":
        db.execute("DELETE FROM property_photos WHERE property_id=?", (key,))
    else:
        raise ValueError("Unknown screenshot action.")
    return {"ok":True}


def approve_photo(db,author,record):
    key = int(record["target"])
    place = access(db,author,key,True)
    if place["kind"]!=record["kind"]:
        raise ValueError("Property changed. Request a new screenshot.")
    db.execute("INSERT OR REPLACE INTO property_photos VALUES(?,?)", (key,record["picture"]))


def directory(db,user):
    rights = auth.permissions(db,user)
    options = []
    for r in db.execute("""SELECT b.id,b.entity,b.name,l.lot FROM stock_branches b
            LEFT JOIN property_businesses l ON l.branch=b.id ORDER BY b.entity,b.name COLLATE NOCASE"""):
        if allowed(user,rights,r["entity"],"reports.view"):
            options.append(dict(r,editable=allowed(user,rights,r["entity"],"business.stockpiles")))
    return dict(properties=sorted(records(db,user),key=lambda p:p["name"].casefold()),branches=options)


def save(db,user,data):
    key = data.get("id")
    current = access(db,user,key,True) if key is not None else None
    stock.check(current,data)
    structural = not current or current["mine"] or user["role"]=="host"
    if data.get("action")=="delete" and current:
        if not structural:
            raise auth.AuthError()
        if data.get("confirm")!=current["name"]:
            raise ValueError("Type the property name to confirm deletion.")
        if db.execute("SELECT 1 FROM properties WHERE lot=?", (key,)).fetchone():
            raise ValueError("Move or detach the buildings before deleting this lot.")
        db.execute("DELETE FROM properties WHERE id=?", (key,))
        return {"ok":True}
    kind = data.get("kind")
    if data.get("action")!="save" or kind not in ("lot","building") or current and current["kind"]!=kind:
        raise ValueError("Choose a lot or a building.")
    lot = data.get("lot")
    parent = access(db,user,lot,True) if lot is not None else None
    if parent and (kind!="building" or parent["kind"]!="lot"):
        raise ValueError("Choose a parent lot.")
    name = stock.label(data.get("name"))
    usage = data.get("usage","Residential")
    branches = data.get("branches",[])
    if not isinstance(branches,list) or any(type(b) is not int for b in branches):
        raise ValueError("Choose valid branches.")
    if kind=="building":
        if branches:
            raise ValueError("Link branches through the lot.")
        usage = parent["usage"] if parent else "Residential"
    elif usage not in ("Residential","Business") or bool(branches)!=(usage=="Business"):
        raise ValueError("A business lot needs a branch. Residential lots cannot link to branches.")
    if current:
        changed = current["lot"]!=lot or (kind=="lot" and set(branches)!=set(current["branches"]))
        if changed and not structural:
            raise auth.AuthError()
    business = None
    for branch in set(branches):
        row = db.execute("""SELECT b.entity,l.lot FROM stock_branches b
                            LEFT JOIN property_businesses l ON l.branch=b.id WHERE b.id=?""",(branch,)).fetchone()
        if not row:
            raise ValueError("Choose an existing branch.")
        stock.access(db,user,dict(entity=row["entity"],kind="business"),True)
        if row["lot"] is not None and row["lot"]!=key:
            raise ValueError("This branch already has a lot.")
        if business and row["entity"]!=business:
            raise ValueError("Choose branches from a single business.")
        business = row["entity"]
    if current and kind=="lot" and current["business"]!=business and db.execute(
            "SELECT 1 FROM properties WHERE lot=?", (key,)).fetchone():
        raise ValueError("Move or detach buildings before changing who can access this lot.")
    if current and not current["mine"]:
        sid,cultivator = db.execute("SELECT seedling,cultivator FROM properties WHERE id=?",(key,)).fetchone()
    else:
        sid = data.get("seedling")
        if sid is not None and (type(sid) is not int or not db.execute(
                "SELECT 1 FROM seedlings WHERE owner=? AND id=?", (user["id"],sid)).fetchone()):
            raise ValueError("Choose one of your Seedlings.")
        cultivator = profiles.cultivator_name(data.get("cultivator",""))
        if cultivator:
            cultivator = profiles.remember_cultivator(db,user["id"],cultivator)
    society = profiles.field(data.get("society",""),256)
    location = profiles.field(data.get("location",""),256)
    fields = (name,usage,location,lot,sid,cultivator,society,stock.token())
    if current:
        db.execute("""UPDATE properties SET name=?,usage=?,location=?,lot=?,seedling=?,cultivator=?,
                      society=?,revision=? WHERE id=?""",(*fields,key))
    else:
        key = db.execute("""INSERT INTO properties(owner,kind,name,usage,location,lot,seedling,cultivator,
                          society,revision) VALUES(?,?,?,?,?,?,?,?,?,?)""",(user["id"],kind,*fields)).lastrowid
    if kind=="lot":
        db.execute("DELETE FROM property_businesses WHERE lot=?", (key,))
        db.executemany("INSERT INTO property_businesses VALUES(?,?)",((key,b) for b in sorted(set(branches))))
    return {"id":key}


def inventory(db,user,data,count=False):
    key = int(data["property"])
    place = access(db,user,key)
    if count:
        row = db.execute("SELECT * FROM property_stocktakes WHERE property_id=? AND tau=?",
                         (key,int(data["tau"]))).fetchone()
        if not row or (not row["complete"] and not place["editable"]):
            raise auth.AuthError("Count unavailable.",404)
        return dict(tau=row["tau"],complete=bool(row["complete"]),revision=row["revision"],
                    containers=json.loads(row["containers"]))
    window = int(data.get("window",7))
    if window not in stockpiles.WINDOWS:
        raise ValueError("Choose 7, 30 or 90 tau.")
    last = db.execute("SELECT MAX(tau) FROM property_stocktakes WHERE property_id=? AND complete=1",
                      (key,)).fetchone()[0]
    through = last*24 if last is not None else None
    result = dict(property=dict(id=key,kind=place["kind"],revision=place["revision"]),entity=place["name"],editable=place["editable"],
                  window=window,clocks={"counts":through},through=through,latest=None,stale=False,
                  items=[],days=0,first=None,observed=0)
    return stock.inventory_history(db,key,place["editable"],0,last,window,stockpiles.assess,result,property_stock=True)


def change_inventory(db,user,data):
    key = data["property"]
    access(db,user,key,True)
    result = stock.change_inventory(db,key,data,property_stock=True)
    db.execute("UPDATE properties SET revision=? WHERE id=?", (stock.token(),key))
    return result
