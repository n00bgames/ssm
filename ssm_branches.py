"""Business stocktakes. Keep finance, society snapshots and individual branches independent."""
from collections import defaultdict
import base64
import csv
import io
import json
import math
import re
import secrets
from PIL import Image

import ssm_auth as auth


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS stock_branches(
            id INTEGER PRIMARY KEY AUTOINCREMENT,entity TEXT NOT NULL,name TEXT NOT NULL,
            location TEXT NOT NULL,revision TEXT NOT NULL, UNIQUE(entity,name COLLATE NOCASE));
        CREATE TABLE IF NOT EXISTS branch_stocktakes(
            branch INTEGER NOT NULL REFERENCES stock_branches(id) ON DELETE CASCADE,
            tau INTEGER NOT NULL, complete INTEGER NOT NULL, containers TEXT NOT NULL,
            revision TEXT NOT NULL, PRIMARY KEY(branch,tau));
        CREATE TABLE IF NOT EXISTS branch_goals(
            branch INTEGER NOT NULL REFERENCES stock_branches(id) ON DELETE CASCADE,
            resource TEXT NOT NULL, minimum INTEGER NOT NULL,target INTEGER NOT NULL,
            revision TEXT NOT NULL,PRIMARY KEY(branch,resource));
    """)


def token():
    return secrets.token_hex(12)


def access(db, user, data, write=False):
    entity, kind = auth.require(db, user, "reports.view", data.get("entity"), data.get("kind"))
    if kind != "business":
        raise ValueError("Choose a business.")
    if write:
        auth.require(db, user, "business.stockpiles", entity, kind)
    if not db.execute("""SELECT 1 FROM business_links WHERE entity=?
            UNION ALL SELECT 1 FROM reports WHERE entity=? AND entity_kind='business'
            UNION ALL SELECT 1 FROM retained_entities WHERE entity=? AND kind='business'
            LIMIT 1""", (entity, entity, entity)).fetchone():
        raise auth.AuthError("Business unavailable.", 404)
    return entity


def branch(db, entity, key):
    row = db.execute("SELECT * FROM stock_branches WHERE entity=? AND id=?", (entity, key)).fetchone()
    if not row:
        raise auth.AuthError("Branch unavailable.", 404)
    return row


def label(value, limit=128):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or not value.strip().isprintable():
        raise ValueError("Enter a valid name of up to %d characters." % limit)
    return value.strip()


def checked_preview(value):
    if isinstance(value, str) and len(value) <= 131072:
        try:
            with Image.open(io.BytesIO(base64.b64decode(value,validate=True)),formats=("JPEG",)) as im:
                if max(im.size) <= 1000:
                    im.verify()
                    return value
        except (OSError,ValueError,Image.DecompressionBombError):
            pass
    raise ValueError("Invalid container preview. Scan the screenshot again.")


def checked_containers(entries, complete=True):
    if not isinstance(entries, list) or not 1 <= len(entries) <= 100:
        raise ValueError("Enter 1–100 containers.")
    names, containers = set(), []
    images = 0
    for record in entries:
        name = label(record["name"])
        if name.casefold() in names:
            raise ValueError("Give each container a distinct name.")
        names.add(name.casefold())
        items = record["items"]
        load,capacity = record.get("load"),record.get("capacity")
        for value,minimum in ((load,0),(capacity,1)):
            if value is not None and (type(value) not in (int,float) or not minimum <= value <= 1_000_000_000):
                raise ValueError("Check load and capacity. Capacity must be positive.")
        if complete and load is not None and capacity is not None and load>capacity:
            raise ValueError(f"{name} exceeds its maximum capacity. Check both values.")
        if not isinstance(items, list) or len(items)>200 or (complete and not items and load != 0):
            raise ValueError("Enter up to 200 stacks per container. Set current load to zero for an empty container.")
        clean = []
        for item in items:
            resource, qty = item["resource"], item["quantity"]
            if complete or resource != "":
                resource = label(resource)
            if (complete or qty is not None) and (type(qty) is not int or not 0 <= qty <= 1_000_000_000):
                raise ValueError("Use nonnegative whole quantities up to 1 billion.")
            stack = dict(resource=resource, quantity=qty)
            if not complete and item.get("choices"):
                stack["choices"] = [label(choice) for choice in item["choices"][:4]]
            clean.append(stack)
        result = dict(name=name, items=clean, load=load, capacity=capacity)
        if not complete:
            shots = record.get("previews", [])
            if not isinstance(shots,list) or images+len(shots)>100:
                raise ValueError("Keep at most 100 review images in a count.")
            images += len(shots)
            result["previews"] = [checked_preview(shot) for shot in shots]
            if record.get("reported") is not None:
                n = record["reported"]
                if type(n) is not int or not 0 <= n <= 1_000_000_000:
                    raise ValueError("Invalid All Items count.")
                result["reported"] = n
        containers.append(result)
    return containers


def preview_csv(db, user, data):
    """Populate the existing review editor. Only saveCount can change inventory."""
    entity = access(db, user, data, True)
    branch(db, entity, data["branch"])
    text = data.get("csv")
    if not isinstance(text, str) or len(text.encode("utf-8")) > 2*1024*1024 or "\ufffd" in text:
        raise ValueError("Choose a UTF-8 business inventory CSV up to 2 MiB.")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    headers = [s.strip().lower() for s in next(reader, [])]
    required = {"container", "supply", "quantity"}
    if len(headers) != len(set(headers)) or not required <= set(headers) <= required | {"location", "load", "capacity"}:
        raise ValueError("Use the business CSV with Container, Supply and Quantity. Import medicine totals in Hospital Stock.")
    containers = {}
    site = None
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        line = reader.line_num
        if len(cells) != len(headers):
            raise ValueError(f"Check the column count on row {line}.")
        row = dict(zip(headers, (c.strip() for c in cells)))
        location = label(row["location"]) if row.get("location") else ""
        if site is not None and site != location:
            raise ValueError("Import one location per branch count.")
        site = location
        name = label(row["container"])
        values = {}
        for field in ("load", "capacity"):
            if row.get(field):
                if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", row[field]) or not math.isfinite(float(row[field])):
                    raise ValueError(f"Check {field} on row {line}.")
                values[field] = float(row[field])
        container = containers.setdefault(name, dict(name=name, items=[], **values))
        if any(container.get(k) != values.get(k) for k in ("load", "capacity")):
            raise ValueError(f"Conflicting load or capacity on row {line}. Check the container name.")
        if not re.fullmatch(r"[0-9]{1,10}", row["quantity"]):
            raise ValueError(f"Check the whole quantity on row {line}.")
        container["items"].append(dict(resource=label(row["supply"]), quantity=int(row["quantity"])))
    return dict(location=site, containers=checked_containers(list(containers.values())))


def totals(containers):
    counts = defaultdict(int)
    for container in containers:
        for item in container["items"]:
            counts[item["resource"]] += item["quantity"]
    return dict(counts)


def check(current, data):
    if (current["revision"] if current else None) != data.get("revision"):
        raise auth.AuthError("This record changed or already exists. Reload before editing.", 409)


def change(db, user, data):
    entity = access(db, user, data, True)
    action, key = data.get("action"), data.get("branch")
    if action == "createBranch":
        if key is not None:
            raise ValueError("Create a new branch without an ID.")
        current = None
    else:
        if type(key) is not int:
            raise ValueError("Choose a branch.")
        current = branch(db, entity, key)
    if action in ("createBranch", "editBranch"):
        check(current, data)
        name = label(data.get("name"))
        location = label(data["location"], 256) if data.get("location") else ""
        if db.execute("SELECT 1 FROM stock_branches WHERE entity=? AND name=? COLLATE NOCASE AND id!=?",
                      (entity, name, key or -1)).fetchone():
            raise ValueError("There is already a branch with that name.")
        if current:
            db.execute("UPDATE stock_branches SET name=?,location=?,revision=? WHERE id=?",
                       (name, location, token(), key))
        else:
            key = db.execute("INSERT INTO stock_branches(entity,name,location,revision) VALUES(?,?,?,?)",
                             (entity,name,location,token())).lastrowid
    elif action == "deleteBranch":
        auth.host_only(user)
        check(current, data)
        if data.get("confirm") != current["name"]:
            raise ValueError("Type the branch name to confirm deletion.")
        db.execute("DELETE FROM stock_branches WHERE id=?", (key,))
        key = None
    else:
        result = change_inventory(db,key,data)
        db.execute("UPDATE stock_branches SET revision=? WHERE id=?", (token(), key))
        return {"branch":key, **result}
    return {"branch":key}


def inventory_tables(property_stock):
    # Static identifiers only. Callers check the appropriate owner or business before access.
    if property_stock:
        return "property_stocktakes","property_goals","property_id"
    return "branch_stocktakes","branch_goals","branch"


def change_inventory(db,key,data,*,property_stock=False):
    counts_table,goals_table,column = inventory_tables(property_stock)
    action = data.get("action")
    if action in ("saveCount", "deleteCount"):
        tau = data.get("tau")
        if type(tau) is not int or not 0 <= tau <= 1_000_000_000:
            raise ValueError("Enter an absolute report tau.")
        old = db.execute(f"SELECT * FROM {counts_table} WHERE {column}=? AND tau=?", (key,tau)).fetchone()
        check(old, data)
        if action == "deleteCount":
            if not old:
                raise ValueError("No count to delete.")
            db.execute(f"DELETE FROM {counts_table} WHERE {column}=? AND tau=?", (key,tau))
        else:
            complete = data.get("complete")
            if type(complete) is not bool or (old and old["complete"] and not complete):
                raise ValueError("A finished count cannot be replaced by a draft.")
            containers = checked_containers(data["containers"],complete)
            revision = token()
            db.execute(f"INSERT OR REPLACE INTO {counts_table} VALUES(?,?,?,?,?)",
                       (key,tau,complete,json.dumps(containers,ensure_ascii=False),revision))
    elif action in ("save", "remove"):
        resource = label(data["resource"])
        goal = db.execute(f"SELECT * FROM {goals_table} WHERE {column}=? AND resource=?", (key,resource)).fetchone()
        check(goal, data)
        if action == "remove" and goal:
            db.execute(f"DELETE FROM {goals_table} WHERE {column}=? AND resource=?", (key,resource))
        elif action == "save":
            minimum, target = data["minimum"], data["target"]
            if (type(minimum) is not int or type(target) is not int or
                    not 0 <= minimum <= target <= 1_000_000_000 or not target):
                raise ValueError("Target must be positive and at least the minimum. Use whole units up to 1 billion.")
            if not goal and not any(resource in totals(json.loads(r[0])) for r in db.execute(
                    f"SELECT containers FROM {counts_table} WHERE {column}=? AND complete=1 ORDER BY tau DESC", (key,))):
                raise ValueError("Choose an item counted here.")
            db.execute(f"INSERT OR REPLACE INTO {goals_table} VALUES(?,?,?,?,?)",
                       (key, resource, minimum, target, token()))
        else:
            raise ValueError("No such target.")
    else:
        raise ValueError("Unknown inventory action.")
    return {"revision":revision} if action=="saveCount" else {}


def count(db, user, data):
    entity = access(db, user, data)
    key = int(data["branch"])
    branch(db, entity, key)
    row = db.execute("SELECT * FROM branch_stocktakes WHERE branch=? AND tau=?", (key,int(data["tau"]))).fetchone()
    if not row:
        raise auth.AuthError("Count unavailable.", 404)
    if not row["complete"]:
        auth.require(db, user, "business.stockpiles", entity, "business")
    return dict(tau=row["tau"], complete=bool(row["complete"]), revision=row["revision"],
                containers=json.loads(row["containers"]))


def summary(db, user, data, start, end, window, assess):
    entity = access(db, user, data)
    editable = user["role"] == "host" or "business.stockpiles" in auth.permissions(db,user).get((entity,"business"), ())
    finance = db.execute("SELECT MAX(end_hour) FROM reports WHERE entity=? AND entity_kind='business'",
                         (entity,)).fetchone()[0]
    branches = [dict(r) for r in db.execute("SELECT * FROM stock_branches WHERE entity=? ORDER BY name COLLATE NOCASE",
                                          (entity,))]
    low, high = (start+23)//24, end//24 if end is not None else 1_000_000_000
    combined = defaultdict(int)
    for b in branches:
        latest = db.execute("""SELECT tau, containers FROM branch_stocktakes
           WHERE branch=? AND complete=1 AND tau BETWEEN ? AND ? ORDER BY tau DESC LIMIT 1""",
           (b["id"],low,high)).fetchone()
        b["tau"] = latest["tau"] if latest else None
        b["stock"] = totals(json.loads(latest["containers"])) if latest else {}
        for name, qty in b["stock"].items():
            combined[name] += qty
    newest = db.execute("""SELECT MAX(tau) FROM branch_stocktakes s JOIN stock_branches b ON b.id=s.branch
                            WHERE b.entity=? AND s.complete=1""", (entity,)).fetchone()[0]
    clocks = {k:h for k,h in (("finance",finance),("counts",newest*24 if newest is not None else None)) if h is not None}
    horizon = max(clocks.values(), default=None)
    through = horizon if end is None or horizon is None else min(end,horizon)
    result = dict(entity=entity, kind="business", editable=editable, window=window, clocks=clocks, through=through,
                  branches=branches, combined=dict(combined), branch=None, counts=[], latest=None, stale=False,
                  items=[], days=0, first=None, observed=0)
    if not branches:
        return result
    key = int(data.get("branch", branches[0]["id"]))
    selected = next((b for b in branches if b["id"] == key), None)
    if not selected:
        raise auth.AuthError("Branch unavailable.", 404)
    result["branch"] = key
    return inventory_history(db,key,editable,low,selected["tau"],window,assess,result)


def inventory_history(db,key,editable,low,last,window,assess,result,*,property_stock=False):
    counts_table,goals_table,column = inventory_tables(property_stock)
    result["counts"] = [dict(r) for r in db.execute(f"""SELECT tau,complete FROM {counts_table}
                  WHERE {column}=? AND (complete=1 OR ?) ORDER BY tau DESC""", (key,editable))]
    goals = {r["resource"]:dict(r) for r in db.execute(
        f"SELECT resource,minimum,target,revision FROM {goals_table} WHERE {column}=?", (key,))}
    history = defaultdict(list)
    if last is not None:
        first = max(low, last-window+1)
        for tau, raw in db.execute(f"""SELECT tau,containers FROM {counts_table} WHERE {column}=?
                AND complete=1 AND tau BETWEEN ? AND ? ORDER BY tau""", (key,first,last)):
            result["observed"] += 1
            for resource, qty in totals(json.loads(raw)).items():
                history[resource].append((tau*24,qty))
        result.update(latest=last*24, first=first*24, days=last-first+1, stale=result["through"]-last*24>=48)
    for resource in sorted(history.keys() | goals.keys(), key=str.casefold):
        item = assess(history[resource],result["latest"],result["days"],result["stale"],goals.get(resource))
        result["items"].append(dict(resource=resource, **item))
    return result
