"""Society stock goals and estimates from reconciled inventory snapshots."""
from collections import defaultdict
import hashlib
import json
import secrets

import ssm_auth as auth
import ssm_branches

WINDOWS = (7, 30, 90)


def initialize(db):
    ssm_branches.initialize(db)
    db.execute("""CREATE TABLE IF NOT EXISTS society_projects(
        id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, title TEXT NOT NULL,
        product TEXT NOT NULL, units INTEGER NOT NULL, tasks TEXT NOT NULL, holds TEXT NOT NULL,
        snapshot TEXT NOT NULL, revision TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active')""")
    db.execute("CREATE INDEX IF NOT EXISTS project_scope ON society_projects(entity,status)")
    db.execute("""CREATE TABLE IF NOT EXISTS stockpile_goals(
        entity TEXT NOT NULL, resource TEXT NOT NULL,
        minimum INTEGER NOT NULL CHECK(minimum>=0),
        target INTEGER NOT NULL CHECK(target>=minimum AND target>0),
        revision TEXT NOT NULL, PRIMARY KEY(entity,resource))""")


def scope(db, user, data):
    entity, kind = auth.require(db, user, "reports.view", data.get("entity"), data.get("kind"))
    if kind != "society":
        raise ValueError("Choose a society for stockpile planning.")
    return entity


def change(db, user, data):
    if data.get("kind") == "business":
        return ssm_branches.change(db, user, data)
    entity = scope(db, user, data)
    auth.require(db, user, "society.stockpiles", entity, "society")
    resource = data.get("resource")
    if not isinstance(resource, str) or not resource.strip():
        raise ValueError("Choose a supply.")
    key = (entity, resource)
    row = db.execute("SELECT revision FROM stockpile_goals WHERE entity=? AND resource=?", key).fetchone()
    if (row[0] if row else None) != data.get("revision"):
        raise auth.AuthError("This target changed. Refresh the stockpile before editing.", 409)
    if data.get("action") == "remove" and row:
        db.execute("DELETE FROM stockpile_goals WHERE entity=? AND resource=?", key)
    elif data.get("action") == "save":
        minimum, target = data.get("minimum"), data.get("target")
        if (type(minimum) is not int or type(target) is not int or
                not 0 <= minimum <= target <= 1_000_000_000 or target == 0):
            raise ValueError("Use whole units. Target must be positive, at least the minimum and at most 1 billion.")
        if not row and not db.execute("""SELECT 1 FROM resources WHERE entity=? AND entity_kind='society'
                AND resource=? AND kind='stock' LIMIT 1""", key).fetchone():
            raise ValueError("Choose a supply observed in society stock.")
        db.execute("INSERT OR REPLACE INTO stockpile_goals VALUES(?,?,?,?,?)",
                   (*key, minimum, target, secrets.token_hex(12)))
    else:
        raise ValueError("Choose a stockpile action.")
    return {"ok": True}


def assess(points, latest, days, stale, goal):
    """Keep one actual reading per tau. Never project an absent or stale quantity."""
    known = bool(points) and points[-1][0] == latest
    quantity = points[-1][1] if known else None
    change = rate = remaining = replenish = None
    enough = len(points) >= 3 and len(points)*2 >= days
    if len(points) > 1:
        change = points[-1][1] - points[0][1]
        rate = change * 24 / (points[-1][0] - points[0][0])
    if not known:
        status = "missing"
    elif stale:
        status = "stale"
    else:
        if quantity == 0:
            remaining = 0
        elif enough and rate < 0:
            remaining = quantity / -rate
        if goal:
            replenish = max(0, goal["target"] - quantity)
        if quantity == 0:
            status = "empty"
        elif goal and quantity < goal["minimum"]:
            status = "low"
        elif remaining is not None and remaining <= 7:
            status = "risk"
        elif replenish:
            status = "refill"
        elif goal:
            status = "met"
        else:
            status = "observed"
    return dict(quantity=quantity, change=change, rate=rate, remaining=remaining, replenish=replenish,
                status=status, sufficient=enough, history=points, goal=goal)


def summary(db, user, data, *, alerts=False):
    window = int(data.get("window", 7))
    if window not in WINDOWS and not (alerts and 1 <= window <= 90):
        raise ValueError("Choose 7, 30 or 90 tau.")
    start = int(data["start"]) if data.get("start") not in (None, "") else 0
    end = int(data["end"]) if data.get("end") not in (None, "") else None
    if start < 0 or (end is not None and start > end):
        raise ValueError("Invalid stockpile range.")
    if data.get("kind") == "business":
        return ssm_branches.summary(db, user, data, start, end, window, assess)
    entity = scope(db, user, data)
    rights = auth.permissions(db, user).get((entity, "society"), ())
    editable = user["role"] == "host" or "society.stockpiles" in rights
    goals = {r["resource"]: dict(r) for r in db.execute(
        "SELECT resource,minimum,target,revision FROM stockpile_goals WHERE entity=?", (entity,))}
    clocks = {r[0]: r[1] for r in db.execute("""SELECT report_kind,MAX(end_hour) FROM reports
              WHERE entity=? AND entity_kind='society' GROUP BY report_kind""", (entity,))}
    horizon = max(clocks.values(), default=None)
    through = horizon if end is None or horizon is None else min(end, horizon)
    result = dict(entity=entity, editable=editable, window=window, clocks=clocks, through=through,
                  latest=None, stale=False, items=[], days=0, first=None, observed=0)
    result["canOrganize"] = user["role"] == "host" or "society.projects" in rights
    history = defaultdict(list)
    latest = None
    if through is not None and start <= through:
        latest = db.execute("""SELECT MAX(sim_hour) FROM resources WHERE entity=? AND entity_kind='society'
                    AND kind='stock' AND sim_hour BETWEEN ? AND ?""", (entity, start, through)).fetchone()[0]
    if latest is not None:
        first = max(start, (latest//24-window+1)*24)
        # Select the last complete snapshot at each date, not the last appearance
        # of each item. A missing item must stay absent even within the same tau.
        hours = {}
        rows = db.execute("""SELECT sim_hour,resource,SUM(count) FROM resources
                   WHERE entity=? AND entity_kind='society' AND kind='stock' AND sim_hour BETWEEN ? AND ?
                   GROUP BY sim_hour,resource ORDER BY sim_hour DESC""", (entity, first, latest))
        for hour, resource, count in rows:
            if hours.setdefault(hour//24, hour) == hour:
                history[resource].append((hour, count))
        result.update(latest=latest, first=first, observed=len(hours), days=latest//24-first//24+1,
                      stale=through-latest >= 48)
    for resource in sorted(history.keys() | goals.keys(), key=str.casefold):
        points = history[resource][::-1]
        item = assess(points, latest, result["days"], result["stale"], goals.get(resource))
        result["items"].append(dict(resource=resource, **item))
    return result


def planning(db, user, data):
    """List readable sources or return a single current snapshot for the planner."""
    if not data:
        rights = auth.permissions(db, user)
        sources = db.execute("""SELECT DISTINCT entity, 'society' AS kind, NULL AS branch, NULL AS name
                FROM reports WHERE entity_kind='society'
                UNION ALL SELECT entity, 'business', id, name FROM stock_branches
                ORDER BY kind DESC, entity COLLATE NOCASE, name COLLATE NOCASE""")
        return [dict(row) for row in sources if user["role"] == "host" or
                "reports.view" in rights.get((row["entity"], row["kind"]), ())]
    # Never let the planner fall back to the first branch or a historical range.
    query = {"entity": data.get("entity"), "kind": data.get("kind")}
    if query["kind"] == "business":
        if not data.get("branch"):
            raise ValueError("Choose a branch.")
        query["branch"] = data["branch"]
    elif "branch" in data:
        raise ValueError("Branches belong to businesses.")
    snapshot = summary(db, user, query)
    if query["kind"] == "business" and snapshot["branch"] is None:
        raise auth.AuthError("Branch unavailable.", 404)
    result = dict(entity=snapshot["entity"], kind=query["kind"], branch=snapshot.get("branch"),
                latest=snapshot["latest"], through=snapshot["through"], stale=snapshot["stale"],
                items=[dict(resource=i["resource"], quantity=i["quantity"],
                            minimum=i["goal"]["minimum"] if i["goal"] else 0)
                       for i in snapshot["items"] if i["quantity"] is not None])
    if query["kind"] == "society":
        result["canOrganize"] = snapshot["canOrganize"]
        # Compare inventory, including corrections at the same hour, independently of holds.
        counts = sorted((i["resource"], i["quantity"]) for i in result["items"])
        signature = json.dumps([result["latest"], result["stale"], counts])
        result["snapshot"] = hashlib.sha256(signature.encode()).hexdigest()
        reserved = defaultdict(int)
        for row in db.execute("SELECT holds FROM society_projects WHERE entity=? AND status='active'",
                              (result["entity"],)):
            for resource, amount in json.loads(row[0]).items():
                reserved[resource] += amount
        for item in result["items"]:
            item["reserved"] = reserved[item["resource"]]
    return result


def alert_lines(db, user, entity, window, kind="society"):
    if kind == "business":
        auth.require(db,user,"reports.view",entity,kind)
        lines = []
        branches = db.execute("""SELECT id,name FROM stock_branches WHERE entity=? AND EXISTS
            (SELECT 1 FROM branch_goals WHERE branch=stock_branches.id) ORDER BY name LIMIT 6""", (entity,))
        for i, (key, name) in enumerate(branches):
            if i == 5:
                lines.append("More branches in SSM.")
                break
            result = summary(db, user, dict(entity=entity,kind=kind,window=window,branch=key), alerts=True)
            lines.extend([name, *watch_lines(result,window)])
        return lines
    return watch_lines(summary(db,user,dict(entity=entity,kind=kind,window=window),alerts=True),window)


def watch_lines(result, window):
    goals = [i for i in result["items"] if i["goal"]]
    if not goals:
        return []
    latest = result["latest"]
    if latest is None or result["stale"]:
        if result.get("kind") == "business":
            return ["Stock count missing or stale. Finish a new count before restocking."]
        return ["Stockpile snapshot missing or stale. Import new statistics before restocking."]
    lines = [f"Stock watch · τ {latest//24} · {window} tau trend"]
    for item in sorted(goals, key=lambda i: -(i["replenish"] or 0)):
        if item["status"] in ("empty", "low", "risk"):
            lines.append(f"{item['resource']} · {item['quantity']:,} in stock · {item['replenish']:,} to target")
        elif item["status"] == "missing":
            lines.append(f"{item['resource']} · missing from snapshot")
    if len(lines) == 1:
        lines.append("No watched items below minimum or forecast to run out within 7 tau.")
    if len(lines) > 6:
        lines = lines[:6] + [f"{len(lines)-6} more in Stockpiles."]
    return lines
