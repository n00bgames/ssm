"""Reviewed seven-tau production snapshots, scoped to one business branch."""
import json

import ssm_auth as auth
import ssm_branches as branches


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS branch_production(
        branch INTEGER NOT NULL REFERENCES stock_branches(id) ON DELETE CASCADE,
        tau INTEGER NOT NULL, complete INTEGER NOT NULL, total INTEGER,
        produced TEXT NOT NULL, used TEXT NOT NULL, preview TEXT, revision TEXT NOT NULL,
        PRIMARY KEY(branch,tau))""")


def read(db, user, data):
    entity = branches.access(db, user, data)
    edit = user["role"] == "host" or "business.stockpiles" in auth.permissions(db,user).get((entity,"business"), ())
    choices = [dict(r) for r in db.execute(
        "SELECT id,name FROM stock_branches WHERE entity=? ORDER BY name COLLATE NOCASE", (entity,))]
    result = dict(branches=choices, editable=edit, branch=None, history=[])
    if not choices and "branch" not in data:
        return result
    key = int(data.get("branch",choices[0]["id"] if choices else 0))
    branches.branch(db,entity,key)
    result["branch"] = key
    if "tau" in data:
        row = db.execute("""SELECT * FROM branch_production WHERE branch=? AND tau=? AND (complete=1 OR ?)""",
                         (key,int(data["tau"]),edit)).fetchone()
        if not row:
            raise auth.AuthError("Production report unavailable.",404)
        return dict(row,produced=json.loads(row["produced"]),used=json.loads(row["used"]))
    first = (int(data.get("start") or 0)+23)//24
    last = int(data["end"])//24 if data.get("end") else 1_000_000_000
    result["history"] = [dict(r) for r in db.execute("""SELECT tau,complete,total FROM branch_production
        WHERE branch=? AND tau BETWEEN ? AND ? AND (complete=1 OR ?) ORDER BY tau DESC""",
        (key,first,last,edit))]
    return result


def quantity(value, complete):
    if value is None and not complete:
        return None
    if type(value) is not int or not 0 <= value <= 1_000_000_000:
        raise ValueError("Enter a whole number between zero and one billion.")
    return value


def items(rows,complete):
    if not isinstance(rows,list) or len(rows)>200:
        raise ValueError("Include up to 200 rows per column.")
    names, result = set(), []
    for item in rows:
        name = item["resource"]
        name = branches.label(name) if complete or name else ""
        if complete and name.casefold() in names:
            raise ValueError("Combine duplicate rows for "+name+".")
        names.add(name.casefold())
        result.append(dict(resource=name,quantity=quantity(item.get("quantity"),complete)))
    return result


def change(db,user,data):
    entity = branches.access(db,user,data,True)
    key, tau = data.get("branch"), data.get("tau")
    if type(key) is not int or type(tau) is not int or not 0<=tau<=1_000_000_000:
        raise ValueError("Choose a branch and enter the absolute tau at the end of the report.")
    branches.branch(db,entity,key)
    old = db.execute("SELECT revision,complete FROM branch_production WHERE branch=? AND tau=?",(key,tau)).fetchone()
    branches.check(old,data)
    revision = branches.token()
    if data.get("action")=="delete" and old:
        db.execute("DELETE FROM branch_production WHERE branch=? AND tau=?",(key,tau))
    elif data.get("action")=="save":
        complete = data.get("complete")
        if type(complete) is not bool or old and old["complete"] and not complete:
            raise ValueError("A finished report cannot be replaced by a draft.")
        produced = items(data["produced"],complete)
        used = items(data["used"],complete)
        total = quantity(data.get("total"),complete)
        if complete and sum(i["quantity"] for i in produced)!=total:
            raise ValueError("Check the produced items against Total Items Crafted.")
        preview = None if complete or not data.get("preview") else branches.checked_preview(data["preview"])
        db.execute("INSERT OR REPLACE INTO branch_production VALUES(?,?,?,?,?,?,?,?)",
                   (key,tau,complete,total,json.dumps(produced),json.dumps(used),preview,revision))
    else:
        raise ValueError("Unknown production action.")
    db.execute("UPDATE stock_branches SET revision=? WHERE id=?",(branches.token(),key))
    return {"revision":revision}
