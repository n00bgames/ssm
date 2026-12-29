"""Society governments, department membership and separately scoped finance snapshots."""
import hashlib
import json
import sqlite3

import seed_analytics
import ssm_auth as auth
from ssm_profiles import field


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS governments(
            entity TEXT PRIMARY KEY, type TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS government_positions(
            id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL REFERENCES governments ON DELETE CASCADE,
            title TEXT NOT NULL COLLATE NOCASE, duties TEXT NOT NULL, UNIQUE(entity,title));
        CREATE TABLE IF NOT EXISTS departments(
            id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL REFERENCES governments ON DELETE CASCADE,
            name TEXT NOT NULL COLLATE NOCASE, UNIQUE(entity,name));
        CREATE TABLE IF NOT EXISTS department_members(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department INTEGER NOT NULL REFERENCES departments ON DELETE CASCADE,
            position INTEGER REFERENCES government_positions ON DELETE SET NULL,
            owner INTEGER NOT NULL REFERENCES accounts ON DELETE CASCADE,
            seedling INTEGER REFERENCES seedlings ON DELETE CASCADE, cultivator TEXT,
            FOREIGN KEY(owner,cultivator) REFERENCES cultivators(owner,name) ON UPDATE CASCADE ON DELETE CASCADE,
            CHECK((seedling IS NULL) != (cultivator IS NULL)),
            UNIQUE(department,seedling), UNIQUE(department,owner,cultivator));
        CREATE INDEX IF NOT EXISTS department_owners ON department_members(owner,department);
        CREATE TABLE IF NOT EXISTS department_positions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department INTEGER NOT NULL REFERENCES departments ON DELETE CASCADE,
            title TEXT NOT NULL COLLATE NOCASE, duties TEXT NOT NULL, UNIQUE(department,title));
        CREATE TABLE IF NOT EXISTS department_appointments(
            member INTEGER PRIMARY KEY REFERENCES department_members ON DELETE CASCADE,
            position INTEGER NOT NULL REFERENCES department_positions ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS department_managers(
            member INTEGER PRIMARY KEY REFERENCES department_members ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS department_jobs(
            member INTEGER NOT NULL REFERENCES department_members ON DELETE CASCADE,
            job INTEGER NOT NULL REFERENCES personal_jobs ON DELETE CASCADE, PRIMARY KEY(member,job));
        CREATE TABLE IF NOT EXISTS department_reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT, department INTEGER NOT NULL REFERENCES departments ON DELETE CASCADE,
            digest TEXT NOT NULL, first_tau INTEGER NOT NULL, last_hour INTEGER NOT NULL,
            imported TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, summary TEXT NOT NULL,
            UNIQUE(department,digest));
        CREATE TABLE IF NOT EXISTS department_transactions(
            report INTEGER NOT NULL REFERENCES department_reports ON DELETE CASCADE,
            ordinal INTEGER NOT NULL, sim_hour INTEGER NOT NULL, direction TEXT NOT NULL, amount INTEGER NOT NULL,
            category TEXT NOT NULL, resource TEXT, resource_amount REAL, status TEXT, PRIMARY KEY(report,ordinal));
    """)


def scopes(db, user):
    rights = auth.permissions(db, user)
    assigned = {r[0] for r in db.execute("""SELECT d.entity FROM departments d
                JOIN department_members m ON m.department=d.id WHERE m.owner=?""", (user["id"],))}
    names = {r["entity"] for r in auth.targets(db) if r["kind"] == "society"}
    names.update(r[0] for r in db.execute("SELECT entity FROM governments"))
    for name in sorted(names, key=str.casefold):
        permitted = "reports.view" in rights.get((name, "society"), ())
        host = user["role"] == "host"
        if host or permitted or name in assigned:
            yield dict(entity=name, manage=host or (permitted and user["role"] == "leader"))


def access(db, user, data):
    name, _ = auth.scope(data.get("entity"), "society")
    for scope in scopes(db, user):
        if scope["entity"] == name:
            return scope
    raise auth.AuthError()


def department(db, scope, key):
    if type(key) is not int or not db.execute("SELECT 1 FROM departments WHERE entity=? AND id=?",
                                             (scope["entity"], key)).fetchone():
        raise auth.AuthError("Department unavailable.", 404)
    return key


def finance_access(db, user, scope, key):
    department(db, scope, key)
    if not scope["manage"] and not db.execute(
            "SELECT 1 FROM department_members WHERE department=? AND owner=?", (key, user["id"])).fetchone():
        raise auth.AuthError()


def candidates(db, user, entity):
    # Only names and stable references. Leaders see members with access to this society.
    for account in db.execute("SELECT id,username,role FROM accounts WHERE enabled=1 ORDER BY username"):
        if user["role"] != "host" and account["role"] != "host" and (
                "reports.view" not in auth.permissions(db, account).get((entity, "society"), ())):
            continue
        owner = account["id"]
        for sid, name, parent in db.execute("""SELECT id,json_extract(profile,'$.name'),
                json_extract(profile,'$.cultivator') FROM seedlings WHERE owner=? ORDER BY 2""", (owner,)):
            yield dict(owner=owner, account=account["username"], seedling=sid, name=name, parent=parent)
        for name, in db.execute("SELECT name FROM cultivators WHERE owner=? ORDER BY name", (owner,)):
            yield dict(owner=owner, account=account["username"], cultivator=name, name=name)


def read(db, user, query):
    if not query:
        return list(scopes(db, user))
    scope = access(db, user, query)
    entity = scope["entity"]
    if "finance" in query:
        key = int(query["finance"])
        finance_access(db, user, scope, key)
        return finance(db, key, query)
    record = db.execute("SELECT type FROM governments WHERE entity=?", (entity,)).fetchone()
    positions = [dict(r) for r in db.execute(
        "SELECT id,title,duties FROM government_positions WHERE entity=? ORDER BY title", (entity,))]
    departments = [dict(r, members=[], positions=[], managePositions=scope["manage"], finance=scope["manage"]) for r in db.execute(
        "SELECT id,name FROM departments WHERE entity=? ORDER BY name", (entity,))]
    by_id = {d["id"]: d for d in departments}
    for row in db.execute("""SELECT p.department,p.id,p.title,p.duties FROM department_positions p
            JOIN departments d ON d.id=p.department WHERE d.entity=? ORDER BY p.title""", (entity,)):
        by_id[row["department"]]["positions"].append(dict(row))
    for row in db.execute("""SELECT m.id,m.department,m.position,m.owner=? AS mine,
            a.position AS departmentPosition, g.member IS NOT NULL AS manager,
            coalesce(m.cultivator,json_extract(s.profile,'$.name')) AS name,
            m.cultivator IS NOT NULL AS cultivator
            FROM department_members m JOIN departments d ON d.id=m.department
            LEFT JOIN department_appointments a ON a.member=m.id
            LEFT JOIN department_managers g ON g.member=m.id
            LEFT JOIN seedlings s ON m.seedling=s.id WHERE d.entity=? ORDER BY name""", (user["id"], entity)):
        member = dict(row)
        target = by_id[row["department"]]
        if row["mine"]:
            target["finance"] = True
            if row["manager"]:
                target["managePositions"] = True
        member["jobs"] = [dict(j) for j in db.execute("""SELECT j.title,j.business,
                CASE WHEN j.owner=? THEN j.id END AS id FROM department_jobs x
                JOIN personal_jobs j ON x.job=j.id WHERE x.member=? ORDER BY j.title""",
                (user["id"], row["id"]))]
        target["members"].append(member)
    return dict(**scope, type=record[0] if record else "", positions=positions, departments=departments,
                candidates=list(candidates(db, user, entity)) if scope["manage"] else [])


def set_local_position(db, dept, member, position):
    if position is None:
        db.execute("DELETE FROM department_appointments WHERE member=?", (member,))
        return
    if type(position) is not int or not db.execute(
            "SELECT 1 FROM department_positions WHERE id=? AND department=?", (position, dept)).fetchone():
        raise ValueError("Choose a position from this department.")
    db.execute("""INSERT INTO department_appointments(member,position) VALUES(?,?)
                  ON CONFLICT(member) DO UPDATE SET position=excluded.position""", (member, position))


def change_department(db, user, scope, data, key):
    # Management is explicitly granted on a membership. Titles never confer access.
    dept = department(db, scope, data["department"])
    action = data["action"]
    if not scope["manage"]:
        if action == "manager" or not db.execute("""SELECT 1 FROM department_managers g
                JOIN department_members m ON g.member=m.id WHERE m.department=? AND m.owner=?""",
                (dept, user["id"])).fetchone():
            raise auth.AuthError()
    if action in ("manager", "appointDepartment"):
        if not db.execute("SELECT 1 FROM department_members WHERE department=? AND id=?", (dept, key)).fetchone():
            raise auth.AuthError("Member unavailable.", 404)
        if action == "appointDepartment":
            set_local_position(db, dept, key, data["departmentPosition"])
        elif type(data.get("enabled")) is not bool:
            raise ValueError("Choose whether to grant manager access.")
        elif data["enabled"]:
            db.execute("INSERT OR IGNORE INTO department_managers(member) VALUES(?)", (key,))
        else:
            db.execute("DELETE FROM department_managers WHERE member=?", (key,))
        return {"ok": True}
    if action == "removeDepartmentPosition":
        result = db.execute("DELETE FROM department_positions WHERE department=? AND id=?", (dept, key))
    else:
        args = (field(data["title"], 150, True), field(data.get("duties", ""), 5000), dept)
        if key is None:
            key = db.execute("INSERT INTO department_positions(title,duties,department) VALUES(?,?,?)", args).lastrowid
            return {"ok": True, "id": key}
        result = db.execute("UPDATE department_positions SET title=?,duties=? WHERE department=? AND id=?", (*args, key))
    if not result.rowcount:
        raise auth.AuthError("Department position unavailable.", 404)
    return {"ok": True, "id": key}


def change(db, user, data):
    scope = access(db, user, data)
    entity, action, key = scope["entity"], data["action"], data.get("id")
    if key is not None and type(key) is not int:
        raise ValueError("Select an existing record.")
    if action in ("link", "unlink"):
        job = data["job"]
        if type(job) is not int or not db.execute("""SELECT 1 FROM department_members m
                JOIN departments d ON m.department=d.id JOIN personal_jobs j ON j.owner=m.owner
                WHERE m.id=? AND d.entity=? AND j.id=? AND m.owner=?""",
                (key, entity, job, user["id"])).fetchone():
            raise auth.AuthError()
        if action == "link":
            db.execute("INSERT OR IGNORE INTO department_jobs VALUES(?,?)", (key, job))
        else:
            db.execute("DELETE FROM department_jobs WHERE member=? AND job=?", (key, job))
        return {"ok": True}
    if action in ("departmentPosition", "removeDepartmentPosition", "appointDepartment", "manager"):
        try:
            return change_department(db, user, scope, data, key)
        except sqlite3.IntegrityError:
            raise ValueError("This department already has a position with that title.") from None
    if not scope["manage"]:
        raise auth.AuthError()
    if action == "type":
        db.execute("""INSERT INTO governments(entity,type) VALUES(?,?)
                    ON CONFLICT(entity) DO UPDATE SET type=excluded.type""",
                   (entity, field(data["type"], 150, True)))
        return {"ok": True}
    if not db.execute("SELECT 1 FROM governments WHERE entity=?", (entity,)).fetchone():
        raise ValueError("Set the government type first.")
    try:
        if action == "position":
            args = (field(data["title"], 150, True), field(data["duties"], 5000, True), entity)
            if key is None:
                result = db.execute("INSERT INTO government_positions(title,duties,entity) VALUES(?,?,?)", args)
            else:
                result = db.execute("UPDATE government_positions SET title=?,duties=? WHERE entity=? AND id=?", (*args, key))
        elif action == "department":
            args = (field(data["name"], 200, True), entity)
            if key is None:
                result = db.execute("INSERT INTO departments(name,entity) VALUES(?,?)", args)
            else:
                result = db.execute("UPDATE departments SET name=? WHERE entity=? AND id=?", (*args, key))
        elif action in ("assign", "appoint"):
            pos = data.get("position")
            if pos is not None and (type(pos) is not int or not db.execute(
                    "SELECT 1 FROM government_positions WHERE entity=? AND id=?", (entity, pos)).fetchone()):
                raise ValueError("Select a position in this government.")
            if action == "assign":
                dept = department(db, scope, data["department"])
                person = next((p for p in candidates(db, user, entity)
                               if all(p.get(k) == data.get(k) for k in ("owner","seedling","cultivator"))), None)
                if not person:
                    raise ValueError("Select an available Seedling or Cultivator.")
                result = db.execute("""INSERT INTO department_members(department,position,owner,seedling,cultivator)
                            VALUES(?,?,?,?,?)""", (dept, pos, person["owner"], person.get("seedling"), person.get("cultivator")))
                if data.get("departmentPosition") is not None:
                    set_local_position(db, dept, result.lastrowid, data["departmentPosition"])
            else:
                result = db.execute("""UPDATE department_members SET position=? WHERE id=? AND
                        department IN (SELECT id FROM departments WHERE entity=?)""", (pos, key, entity))
        elif action == "removeMember":
            result = db.execute("""DELETE FROM department_members WHERE id=? AND
                       department IN (SELECT id FROM departments WHERE entity=?)""", (key, entity))
        elif action == "removePosition":
            result = db.execute("DELETE FROM government_positions WHERE id=? AND entity=?", (key, entity))
        elif action == "removeDepartment":
            department(db, scope, key)
            if db.execute("""SELECT 1 FROM department_members WHERE department=?
                          UNION ALL SELECT 1 FROM department_reports WHERE department=?
                          UNION ALL SELECT 1 FROM department_positions WHERE department=?""", (key, key, key)).fetchone():
                raise ValueError("Only departments without members, positions or finance imports can be removed.")
            result = db.execute("DELETE FROM departments WHERE id=? AND entity=?", (key, entity))
        else:
            raise ValueError("Unknown government action.")
        if not result.rowcount:
            raise auth.AuthError("Record unavailable.", 404)
        return {"ok": True, "id": key or result.lastrowid}
    except sqlite3.IntegrityError:
        raise ValueError("This name or assignment already exists in the selected group.") from None


def parse(data, filename):
    # Reports are independent 90-tau snapshots. Never combine overlapping exports.
    kind, start, end, _, tables = seed_analytics.parse_archive(data, filename)
    if kind != "finance" or not tables.get("balance"):
        raise ValueError("Choose a department finance ZIP with balance records.")
    categories = [dict(category=name, income=inc, expenditure=out, net=inc-out)
                  for name, inc, out in tables["categories"]]
    transactions = sorted(tables["transactions"], key=lambda t: t[0], reverse=True)
    daily = {}
    for hour, day, balance, inc, out in sorted(tables["balance"]):
        point = daily.setdefault(day, dict(tau=day, income=0, expenditure=0))
        point["income"] += inc
        point["expenditure"] += out
        point["closing_balance"] = balance
    summary = dict(income=sum(c["income"] for c in categories),
                   expenditure=sum(c["expenditure"] for c in categories),
                   balance=daily[max(daily)]["closing_balance"], count=len(transactions),
                   categories=categories, daily=list(reversed(daily.values())))
    return hashlib.sha256(data).hexdigest(), start//24, end, json.dumps(summary), transactions


def store(db, user, query, parsed):
    key = int(query["department"])
    finance_access(db, user, access(db, user, query), key)
    digest, first, last, summary, transactions = parsed
    previous = db.execute("SELECT id FROM department_reports WHERE department=? AND digest=?", (key, digest)).fetchone()
    if previous:
        return {"id": previous[0], "status": "Already imported"}
    rid = db.execute("""INSERT INTO department_reports(department,digest,first_tau,last_hour,summary)
                        VALUES(?,?,?,?,?)""", (key, digest, first, last, summary)).lastrowid
    # Never copy sender or recipient identities into the department directory.
    db.executemany("INSERT INTO department_transactions VALUES(?,?,?,?,?,?,?,?,?)",
                   ((rid, i, hour, direction, amount, category, resource, quantity, status)
                    for i, (hour, day, direction, amount, category, sender, recipient, resource, quantity, status)
                    in enumerate(transactions)))
    return {"id": rid, "status": "Imported"}


def finance(db, key, query):
    reports = [dict(r) for r in db.execute("""SELECT id,first_tau,last_hour,imported FROM department_reports
               WHERE department=? ORDER BY last_hour DESC,id DESC""", (key,))]
    if not reports:
        return {"reports": []}
    rid = int(query.get("report", reports[0]["id"]))
    row = db.execute("SELECT summary FROM department_reports WHERE department=? AND id=?", (key, rid)).fetchone()
    if not row:
        raise auth.AuthError("Report unavailable.", 404)
    offset = max(0, int(query.get("offset", 0)))
    rows = db.execute("""SELECT sim_hour/24 AS tau,sim_hour,direction,amount,category,resource,resource_amount,status
                         FROM department_transactions WHERE report=? ORDER BY ordinal LIMIT 50 OFFSET ?""",
                      (rid, offset))
    return dict(reports=reports, report=rid, offset=offset, transactions=[dict(r) for r in rows], **json.loads(row[0]))
