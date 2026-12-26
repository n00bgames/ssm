"""Society work orders. Observations, commitments and delivery records are independent."""
import json
import secrets

import ssm_auth as auth
import ssm_profiles
import ssm_stockpiles


def scopes(db, user):
    rights = auth.permissions(db, user)
    role = user["role"]
    for item in auth.targets(db):
        if item["kind"] != "society":
            continue
        name = item["entity"]
        allowed = rights.get((name, "society"), ())
        if role == "host" or "reports.view" in allowed:
            yield dict(entity=name, participate=role != "guest",
                       manage=role == "host" or "society.projects" in allowed)


def context(db, user, data):
    entity, _ = auth.scope(data.get("entity"), "society")
    scope = next((s for s in scopes(db, user) if s["entity"] == entity), None)
    if not scope:
        raise auth.AuthError()
    stock = ssm_stockpiles.planning(db, user, dict(entity=entity, kind="society"))
    return scope, stock


def read(db, user, data):
    if not data:
        return list(scopes(db, user))
    scope, stock = context(db, user, data)
    rows = db.execute("""SELECT * FROM society_projects WHERE entity=?
                         ORDER BY status='active' DESC,id DESC""", (scope["entity"],))
    projects = []
    for row in rows:
        project = dict(row)
        project["holds"] = json.loads(row["holds"])
        project["tasks"] = json.loads(row["tasks"])
        for task in project["tasks"]:
            task["mine"] = task.pop("owner", None) == user["id"]
        projects.append(project)
    return dict(**scope, stock=stock, projects=projects)


def label(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 160 or "\0" in value:
        raise ValueError("Use a name of 1 to 160 characters.")
    return value.strip()


def units(value):
    if type(value) is not int or not 1 <= value <= 1_000_000_000:
        raise ValueError("Enter a positive whole quantity up to one billion.")
    return value


def checklist(data):
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 180:
        raise ValueError("Include between 1 and 180 tasks.")
    result = []
    for item in tasks:
        if not isinstance(item, dict):
            raise ValueError("Invalid task.")
        task = dict(title=label(item.get("title")), units=units(item.get("units")))
        if item.get("station"):
            task["station"] = label(item["station"])
        if item.get("skill"):
            task.update(skill=label(item["skill"]), level=units(item.get("level")))
        result.append(task)
    return result


def reservations(data, stock, previous):
    holds = data.get("holds", {})
    if not isinstance(holds, dict) or len(holds) > 180:
        raise ValueError("Reserve at most 180 supplies.")
    if data.get("snapshot") != stock["snapshot"]:
        raise auth.AuthError("Inventory changed. Refresh and review the plan.", 409)
    available = {i["resource"]: i["quantity"] - i["reserved"] for i in stock["items"]}
    for name, amount in holds.items():
        if stock["stale"] or name not in available or units(amount) > available[name] + previous.get(name, 0):
            raise auth.AuthError("Insufficient fresh stock. Refresh and review reservations.", 409)
    return json.dumps(holds)


def volunteer(db, user, task, action, data, manager):
    if action == "claim":
        if "owner" in task or task.get("delivered"):
            raise auth.AuthError("Task already claimed.", 409)
        name = data.get("name")
        if not any(s["profile"]["name"] == name for s in ssm_profiles.seedlings(db, user["id"])):
            raise ValueError("Choose one of your Seedlings.")
        task.update(owner=user["id"], volunteer=name)
        return
    if "owner" not in task or not (manager or task["owner"] == user["id"]):
        raise auth.AuthError()
    if action == "deliver" and not task.get("delivered"):
        task["delivered"] = True
    elif action == "undo" and task.get("delivered"):
        del task["delivered"]
    elif action == "release" and not task.get("delivered"):
        del task["owner"], task["volunteer"]
    else:
        raise ValueError("Invalid task change.")


def change(db, user, data):
    """Caller holds BEGIN IMMEDIATE and has rechecked the session."""
    scope, stock = context(db, user, data)
    entity, action = scope["entity"], data.get("action")
    manager = scope["manage"]
    if not scope["participate"]:
        raise auth.AuthError()
    revision = secrets.token_hex(16)
    if action == "create":
        if not manager:
            raise auth.AuthError()
        holds = reservations(data, stock, {})
        project_id = db.execute("""INSERT INTO society_projects
            (entity,title,product,units,tasks,holds,snapshot,revision)
            VALUES(?,?,?,?,?,?,?,?)""", (entity, label(data.get("title")), label(data.get("product")),
            units(data.get("units")), json.dumps(checklist(data)), holds, stock["snapshot"], revision)).lastrowid
        return {"id": project_id}
    if type(data.get("id")) is not int:
        raise ValueError("Choose a project.")
    row = db.execute("SELECT * FROM society_projects WHERE id=? AND entity=?", (data["id"], entity)).fetchone()
    if not row or row["revision"] != data.get("revision") or row["status"] != "active":
        raise auth.AuthError("Project changed. Refresh the board and try again.", 409)
    tasks = json.loads(row["tasks"])
    status, holds, snapshot = row["status"], row["holds"], row["snapshot"]
    if action in ("claim", "release", "deliver", "undo"):
        index = data.get("index")
        if type(index) is not int or not 0 <= index < len(tasks):
            raise ValueError("Choose a task.")
        volunteer(db, user, tasks[index], action, data, manager)
    elif not manager:
        raise auth.AuthError()
    elif action == "review":
        holds = reservations(data, stock, json.loads(holds))
        snapshot = stock["snapshot"]
    elif action in ("complete", "cancel"):
        if action == "complete" and not all(t.get("delivered") for t in tasks):
            raise ValueError("Deliver all tasks first.")
        status, holds = action, "{}"
    else:
        raise ValueError("Choose a project action.")
    db.execute("""UPDATE society_projects SET status=?,holds=?,snapshot=?,tasks=?,revision=? WHERE id=?""",
               (status, holds, snapshot, json.dumps(tasks), revision, row["id"]))
    return {"id": row["id"]}
