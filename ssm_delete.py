"""Preview and atomically remove shared records, with a fresh Host session."""
import hashlib
import json

from seed_analytics import SCHEMA
import ssm_auth as auth
from ssm_showcase import aggregate


def preview(db, data):
    name, kind = target = auth.scope(data["entity"], data["kind"])
    action = data["action"]
    if action not in ("entity", "report"):
        raise ValueError("Select a record to delete.")
    if action == "report":
        if type(data.get("id")) is not int:
            raise ValueError("Select an import.")
    elif "id" in data:
        raise ValueError("Invalid entity selection.")
    if not any((r["entity"], r["kind"]) == target for r in auth.targets(db)):
        raise auth.AuthError("This record no longer exists.", 404)

    imports = [tuple(r) for r in db.execute("""SELECT id,filename,hash,report_kind,imported_at FROM reports
               WHERE entity=? AND entity_kind=? ORDER BY id""", target)]
    listing = db.execute("SELECT metrics FROM showcase WHERE entity=? AND kind=?", target).fetchone()
    rules = [tuple(r) for r in db.execute("""SELECT subject,capability,allowed FROM access_rules
             WHERE entity=? AND kind=? ORDER BY subject,capability""", target)]
    if kind == "society":
        links = [tuple(r) for r in db.execute("""SELECT entity,owner FROM business_links
                 WHERE society=? ORDER BY entity""", (name,))]
        logo = db.execute("SELECT picture FROM society_logos WHERE entity=?", (name,)).fetchone()
    else:
        links = [tuple(r) for r in db.execute("SELECT owner,society FROM business_links WHERE entity=?", (name,))]
        logo = db.execute("SELECT picture FROM business_logos WHERE entity=?", (name,)).fetchone()
    selected = name
    if action == "report":
        record = next((r for r in imports if r[0] == data["id"]), None)
        if record is None:
            raise auth.AuthError("Import not found for this entity.", 404)
        selected = record[1]
    # Bind confirmation to the exact selection and its dependencies, including new uploads.
    pending = db.execute("SELECT id FROM image_reviews WHERE kind=? AND target=? AND picture IS NOT NULL",
                         (kind, name)).fetchone()
    goals = [tuple(r) for r in db.execute("SELECT resource,revision FROM stockpile_goals WHERE entity=? ORDER BY resource",
                                         (name,))] if kind == "society" and action == "entity" else []
    branches = [tuple(r) for r in db.execute("SELECT id,revision FROM stock_branches WHERE entity=? ORDER BY id",
                                            (name,))] if kind == "business" and action == "entity" else []
    projects = [tuple(r) for r in db.execute("SELECT id,revision FROM society_projects WHERE entity=? ORDER BY id",
                                           (name,))] if kind == "society" and action == "entity" else []
    government = None
    if kind == "society" and action == "entity" and db.execute("SELECT 1 FROM governments WHERE entity=?", (name,)).fetchone():
        def rows(sql):
            return [tuple(r) for r in db.execute(sql, (name,))]
        government = dict(
            type=rows("SELECT type FROM governments WHERE entity=?"),
            positions=rows("SELECT id,title,duties FROM government_positions WHERE entity=? ORDER BY id"),
            departments=rows("SELECT id,name FROM departments WHERE entity=? ORDER BY id"),
            department_positions=rows("""SELECT p.id,p.department,p.title,p.duties FROM department_positions p
                JOIN departments d ON d.id=p.department WHERE d.entity=? ORDER BY p.id"""),
            assignments=rows("""SELECT m.id,m.department,m.position,j.job,a.position,g.member FROM departments d
                JOIN department_members m ON d.id=m.department LEFT JOIN department_jobs j ON m.id=j.member
                LEFT JOIN department_appointments a ON a.member=m.id LEFT JOIN department_managers g ON g.member=m.id
                WHERE d.entity=? ORDER BY m.id,j.job"""),
            reports=rows("""SELECT r.id,r.department FROM department_reports r
                JOIN departments d ON d.id=r.department WHERE d.entity=? ORDER BY r.id"""))
    market = list(r[0] for r in db.execute("SELECT id FROM market_imports WHERE entity=? ORDER BY id", (name,))) if kind == "society" and action == "entity" else []
    hospital = []
    if action == "entity":
        column = "entity" if kind == "society" else "business"
        hospital = [r[0] for r in db.execute(f"SELECT id FROM hospital_stock WHERE {column}=? ORDER BY id", (name,))]
    snapshot = [action, target, data.get("id"), imports, rules, links, goals, branches, projects, hospital, pending[0] if pending else None,
                government, market,
                listing[0] if listing else None,
                hashlib.sha256(logo[0]).hexdigest() if logo else None]
    revision = hashlib.sha256(json.dumps(snapshot).encode()).hexdigest()
    return {"revision": revision, "confirm": selected, "imports": len(imports), "stockpiles": len(goals), "branches":len(branches), "market":len(market), "hospital":len(hospital),
            "government": {"departments": len(government["departments"]),
                           "reports": len(government["reports"])} if government else None,
            "projects": len(projects), "rules": len(rules), "links": len(links), "logo": bool(logo or pending), "public": bool(listing)}


def remove(db, data, token):
    name, kind = target = auth.scope(data["entity"], data["kind"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        user = auth.current(db, token)
        if not user:
            raise auth.AuthError("Sign in required.", 401)
        auth.host_only(user)
        current = preview(db, data)
        if data.get("revision") != current["revision"]:
            raise auth.AuthError("Records changed. Close this dialog and review the deletion again.", 409)
        if not current["confirm"] or data.get("confirm") != current["confirm"]:
            raise ValueError("Confirmation does not match.")
        single = data["action"] == "report"
        where = "entity=? AND entity_kind=?" + (" AND id=?" if single else "")
        args = (*target, data["id"]) if single else target
        for table in SCHEMA:
            db.execute(f"DELETE FROM raw_{table} WHERE report_id IN (SELECT id FROM reports WHERE {where})", args)
        db.execute(f"DELETE FROM reports WHERE {where}", args)
        if single:
            # Entities used to be inferred from imports. Keep even the last import's parent.
            db.execute("INSERT OR IGNORE INTO retained_entities(entity,kind) VALUES(?,?)", target)
            if current["public"]:
                # Retain only selected metrics still available after reconciliation.
                row = db.execute("SELECT metrics FROM showcase WHERE entity=? AND kind=?", target).fetchone()
                available = aggregate(db, *target)
                keys = [k for k in json.loads(row[0]) if k in available]
                if keys:
                    db.execute("UPDATE showcase SET metrics=? WHERE entity=? AND kind=?", (json.dumps(keys), *target))
                else:
                    db.execute("DELETE FROM showcase WHERE entity=? AND kind=?", target)
        else:
            for table in ("access_rules", "showcase", "retained_entities"):
                db.execute(f"DELETE FROM {table} WHERE entity=? AND kind=?", target)
            db.execute("DELETE FROM image_reviews WHERE kind=? AND target=?", (kind, name))
            if kind == "society":
                db.execute("DELETE FROM hospital_stock WHERE entity=?", (name,))
                db.execute("DELETE FROM society_logos WHERE entity=?", (name,))
                db.execute("DELETE FROM stockpile_goals WHERE entity=?", (name,))
                db.execute("DELETE FROM society_projects WHERE entity=?", (name,))
                db.execute("DELETE FROM governments WHERE entity=?", (name,))
                db.execute("DELETE FROM market_imports WHERE entity=?", (name,))
                db.execute("UPDATE business_links SET society=NULL WHERE society=?", (name,))
            else:
                db.execute("DELETE FROM hospital_stock WHERE business=?", (name,))
                db.execute("DELETE FROM business_logos WHERE entity=?", (name,))
                db.execute("DELETE FROM stock_branches WHERE entity=?", (name,))
                db.execute("DELETE FROM business_links WHERE entity=?", (name,))
    return {"ok": True}
