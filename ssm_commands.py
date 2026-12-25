"""Optional guild commands. All private lookups are scoped to the linked SSM account."""
from hashlib import sha256
import json
import secrets
import time

import ssm_auth as auth
import ssm_crafting
import ssm_healthcare
import ssm_stockpiles
import ssm_issues
import ssm_profiles


def option(name, description, *, required=True, number=None, choices=None):
    opt = dict(name=name, type=4 if number else 3, required=required, description=description)
    if number:
        opt.update(min_value=number[0], max_value=number[1])
    else:
        opt["max_length"] = 256
    if choices:
        opt["choices"] = [{"name": x, "value": x} for x in choices]
    return opt


def command(name, description, *args):
    return dict(type=1, name=name, description=description, options=list(args))


REPORTS = {
    "trends": "Daily net cash flow for the last seven observed tau in the window",
    "compare": "Compare cash flow with the previous equal-length window",
    "economy": "Income, spending, net and leading transaction categories",
    "trade": "Leading resource transactions by value and quantity",
    "jobs": "Latest vacancies, average wage and employment rate",
    "population": "Latest population, capacity, mood and population events",
    "alerts": "Check negative cash flow, needs crises and population pressure",
    "healthcare": "Medical inventory, consumption, units sold and gross revenue",
}
LOOKUPS = {
    "item": "Find an item and its uses",
    "machine": "List products made by a machine",
    "recipe": "Show recipe yields, stations, times and skill requirements",
    "materials": "Scale recipe inputs to a target quantity and expand components",
    "progression": "Trace a skill back through its prerequisites",
    "craftable": "Check your Seedlings against a recipe's skill chain",
}
TARGET = option("seedling", "Your Seedling number from /ssm seedlings", number=(1, 2147483647))
PAGE = option("page", "Page of results", required=False, number=(1, 1000))
SKILL = [
    command("list", "Show recorded skills and levels", TARGET, PAGE),
    command("set", "Preview a skill change before saving", TARGET, option("skill", "Catalog skill name"),
            option("level", "New level", number=(0, 1000))),
    command("confirm", "Apply a pending change within five minutes", option("code", "Your private preview code")),
    command("undo", "Preview undoing the last confirmed change", TARGET),
]
MANIFEST = dict(name="ssm", description="SSM newspapers, society reports, crafting and personal skills", type=1, options=[
    command("help", "Show available commands and access requirements"),
    command("news", "Read the latest public newspaper or an earlier issue",
            option("issue", "Issue number from its public link", required=False, number=(1, 2147483647))),
    command("link", "Connect your account using a one-time code from SSM → User", option("code", "Private pairing code")),
    command("unlink", "Disconnect your Discord account from SSM"),
    command("reports", "List reports you have permission to read", PAGE),
    *[command(name, desc, option("entity", "Exact society or business name"),
              option("kind", "Type if the name is shared", required=False, choices=["society", "business"]),
              option("tau", "Window ending at the latest report, default 7", required=False, number=(1, 90)))
      for name, desc in REPORTS.items()],
    *[command(name, desc, option("name", "Catalog name or numeric ID"),
              *([option("quantity", "Desired units, default 1", required=False, number=(1, 100000))]
                if name == "materials" else []),
              *([option("recipe", "Recipe ID if multiple recipes exist", required=False, number=(1, 2**53-1))]
                if name in ("materials", "recipe", "craftable") else []),
              *([PAGE] if name in ("machine", "craftable") else []))
      for name, desc in LOOKUPS.items()],
    command("seedlings", "Your Seedling numbers, names and Cultivators", PAGE),
    dict(type=2, name="skill", description="Manage your own SSM skill records", options=SKILL),
])


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS discord_links(
        uid INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, discord TEXT UNIQUE,
        digest BLOB UNIQUE, expires INTEGER);
    CREATE TABLE IF NOT EXISTS discord_seen(event TEXT PRIMARY KEY, stamp INTEGER NOT NULL);
    CREATE TRIGGER IF NOT EXISTS discord_revoke AFTER UPDATE OF password_hash,enabled ON accounts
    WHEN NEW.enabled=0 OR OLD.password_hash<>NEW.password_hash
    BEGIN
        DELETE FROM discord_links WHERE uid=NEW.id;
    END;
    CREATE TABLE IF NOT EXISTS discord_skills(
        uid INTEGER NOT NULL REFERENCES discord_links(uid) ON DELETE CASCADE,
        sid INTEGER NOT NULL REFERENCES seedlings(id) ON DELETE CASCADE,
        before_data TEXT NOT NULL, after_data TEXT NOT NULL, code BLOB, expires INTEGER,
        undo INTEGER NOT NULL, PRIMARY KEY(uid,sid,undo));
    CREATE TABLE IF NOT EXISTS discord_skill_log(
        uid INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        sid INTEGER NOT NULL REFERENCES seedlings(id) ON DELETE CASCADE,
        changed TEXT DEFAULT CURRENT_TIMESTAMP, before_data TEXT, after_data TEXT);
    """)


def pair_status(db, uid):
    row = db.execute("SELECT discord FROM discord_links WHERE uid=?", (uid,)).fetchone()
    return {"discord": row[0] if row else None}


def digest(code):
    return sha256(code.strip().encode()).digest()


def pair(db, uid, action):
    if action == "unlink":
        db.execute("DELETE FROM discord_links WHERE uid=?", (uid,))
        return {"discord": None}
    if action != "code" or pair_status(db, uid)["discord"]:
        raise ValueError("Refresh your account before pairing.")
    code = secrets.token_hex(10)
    db.execute("INSERT OR REPLACE INTO discord_links VALUES(?,NULL,?,?)", (uid, digest(code), int(time.time())+300))
    return {"code": code}


class Notice(Exception):
    """Only explicitly written user-facing messages cross the Discord boundary."""


def paginate(lines, args):
    page = args.get("page", 1)
    if not lines:
        return "No records found."
    pages = [[]]
    for line in lines:
        if pages[-1] and (len(pages[-1]) == 10 or sum(map(len, pages[-1])) + len(line) > 1450):
            pages.append([])
        pages[-1].append(line)
    if not 1 <= page <= len(pages):
        return f"Choose page 1–{len(pages)}."
    return "\n".join([f"Page {page}/{len(pages)}", *pages[page-1]])


def targets(db, user):
    rights = auth.permissions(db, user)
    return [(e, k, hour) for e, k, hour in db.execute("""SELECT entity,entity_kind,MAX(end_hour)
        FROM reports GROUP BY entity,entity_kind ORDER BY entity""")
        if user["role"] == "host" or "reports.view" in rights.get((e, k), ())]


def fmt(value):
    return "—" if value is None else f"{value:,.2f}".rstrip("0").rstrip(".")


def report(db, user, name, args):
    choices = targets(db, user)
    if name == "reports":
        return paginate([f"{e} · {k} · through τ {h//24}" for e, k, h in choices], args)
    found = [(e, k, h) for e, k, h in choices if e.casefold() == args["entity"].strip().casefold()
             and k == args.get("kind", k)]
    if len(found) != 1:
        return "Check /ssm reports for the exact name and specify kind if needed."
    entity, kind, end = found[0]
    auth.require(db, user, "reports.view", entity, kind)
    tau = args.get("tau", 7)
    start = (end//24+1-tau)*24
    lines = [f"{entity} · {kind} · τ {start//24}–{end//24} · observed data only"]
    where = "entity=? AND entity_kind=? AND sim_hour BETWEEN ? AND ?"

    def query(sql, low=start, high=end, params=()):
        return db.execute(sql.format(scope=where), (entity, kind, low, high, *params)).fetchall()

    def cash(low, high, label):
        days, = query("SELECT count(distinct sim_day) FROM balance WHERE {scope}", low, high)[0]
        count, inc, out = query("""SELECT COUNT(*),SUM(CASE WHEN direction='in' THEN amount ELSE 0 END),
            SUM(CASE WHEN direction='out' THEN amount ELSE 0 END) FROM transactions WHERE {scope}""", low, high)[0]
        if not days and not count:
            lines.append(label + " · no finance observations")
            return None
        net = (inc or 0) - (out or 0)
        lines.append(f"{label} · {days}/{tau} tau with balances · {count} transactions\n"
                     f"In {fmt(inc or 0)} · Out {fmt(out or 0)} · Net {fmt(net)}")
        return net

    if name in ("economy", "compare", "trends", "alerts"):
        net = cash(start, end, "Current")
        if name == "compare":
            old = cash(start-tau*24, start-1, "Previous")
            if old is not None and net is not None:
                lines.append("Net change " + fmt(net-old))
        if name == "economy":
            lines.extend(f"{cat} · {direction} {fmt(value)}" for cat, direction, value in query(
                """SELECT category,direction,SUM(amount) FROM transactions WHERE {scope}
                   GROUP BY category,direction ORDER BY SUM(amount) DESC LIMIT 6"""))
        if name == "trends":
            lines.extend(f"τ {day} · net {fmt(value)}" for day, value in query(
                """SELECT sim_day,SUM(CASE WHEN direction='in' THEN amount ELSE -amount END)
                   FROM transactions WHERE {scope} GROUP BY sim_day ORDER BY sim_day DESC LIMIT 7"""))
        if name == "alerts" and net is not None and net < 0:
            lines.append("Spending exceeded income.")
    if name == "trade":
        lines.extend(f"{res} · cash {direction} {fmt(value)} · recorded units {fmt(qty)}"
                     for res, direction, value, qty in query("""SELECT resource,direction,SUM(amount),
                     CASE WHEN COUNT(*)=COUNT(resource_amount) THEN SUM(resource_amount) END
                     FROM transactions WHERE {scope} AND resource!='' AND lower(status)='completed'
                     GROUP BY resource,direction ORDER BY SUM(amount) DESC LIMIT 8"""))
    if name in ("jobs", "population", "alerts"):
        stat = query("SELECT * FROM stats WHERE {scope} ORDER BY sim_hour DESC LIMIT 1")
        if stat:
            s = stat[0]
            lines.append(f"Snapshot τ {s['sim_day']}")
            if name == "jobs":
                lines.append(f"Open jobs {fmt(s['OpenJobPositions'])} · Average daily wage {fmt(s['AverageDailyWage'])}"
                             f" · Employment rate (raw) {fmt(s['EmploymentRate'])}")
            elif name == "population":
                lines.append(f"Population {fmt(s['PopulationCount'])} / {fmt(s['PopulationCapacity'])}"
                             f" · Mood {fmt(s['AverageMood'])}")
                lines.extend(f"{event} · {fmt(n)}" for event, n in query(
                    "SELECT event_type,SUM(count) FROM population_events WHERE {scope} GROUP BY event_type LIMIT 8"))
            else:
                if s["PopulationCapacity"] and (s["PopulationCount"] or 0) >= s["PopulationCapacity"]:
                    lines.append("Population at or above capacity.")
                lines.extend(f"{need} · {n} crises in latest needs snapshot" for need, n in query(
                    """SELECT need,crisis_count FROM needs WHERE {scope} AND crisis_count>0 AND sim_hour=?
                       ORDER BY crisis_count DESC LIMIT 5""", params=(s["sim_hour"],)))
        elif name != "alerts":
            lines.append("No society statistics in this window.")
    if name == "alerts" and kind == "society":
        lines.extend(ssm_stockpiles.alert_lines(db, user, entity, tau))
    if name == "healthcare":
        data = ssm_healthcare.summary(db, user, entity, kind, start, end)
        lines.append("Supply activity, not individual treatments. — = unobserved. Includes permitted linked sellers.")
        for r in data["supplies"][:10]:
            sold = fmt(r.get("Sold")) + (" (partial)" if r.get("MissingQty") else "")
            lines.append(f"{r['Supply']} · stock {fmt(r.get('Stock'))} · used {fmt(r.get('Used'))} · "
                         f"sold {sold} · revenue {fmt(r.get('Revenue'))}")
        if not data["supplies"]:
            lines.append("No medical supplies observed.")
    if len(lines) == 1:
        lines.append("No matching observations.")
    return "\n".join(lines)


def find(records, name):
    needle = name.strip().casefold()
    exact = [k for k, v in records.items() if needle in (v["name"].casefold(), str(v["id"]))]
    keys = exact or [k for k, v in records.items() if needle and needle in v["name"].casefold()]
    if len(keys) == 1:
        return keys[0]
    if not keys:
        raise Notice("No catalog match. Try a shorter name.")
    raise Notice("Choose a more specific name or ID\n" + "\n".join(
        f"{records[k]['name']} · {records[k]['id']}" for k in keys[:10]))


def chain(skills, key, level):
    path = []
    while key:
        s = skills.get(key)
        if not s or not isinstance(level, int) or not 0 <= level <= (s.get("max") or 0) or len(path) >= len(skills):
            return []
        path.insert(0, (key, level))
        key, level = s.get("parent"), s.get("level")
    return path


def label(profile):
    return profile["name"] + (" · " + profile["cultivator"] if profile.get("cultivator") else "")


def matches(entry, key, skills):
    if entry.get("skillKey"):
        return entry["skillKey"] == key
    name = entry["skill"].casefold()
    return name == skills[key]["name"].casefold() and sum(
        v["name"].casefold() == name for v in skills.values()) == 1


def lookup(cat, name, args, roster):
    items, skills, recipes = cat["items"], cat["skills"], cat["recipes"]
    if name == "progression":
        key = find(skills, args["name"])
        path = chain(skills, key, 1)
        if not path:
            return "Unknown progression."
        return " → ".join(f"{skills[k]['name']} L{n}" for k, n in path) + f" · max {skills[key]['max']}"
    key = find(items, args["name"])
    item = items[key]
    title = f"{item['name']} · {item['category']} · ID {item['id']}"

    def product(r):
        return ", ".join(items[k]["name"] for k, n, p in r["outputs"])

    if name == "item":
        uses = [product(r) for r in recipes if any(k == key for k, _ in r["inputs"])]
        return f"{title}\n{item.get('description') or ''}\nUsed in " + (", ".join(uses[:10]) or "no listed recipes")
    if name == "machine":
        return title + "\n" + paginate([f"{product(r)} · #{r['id']}" for r in recipes if key in r["machines"]], args)

    def sources(target):
        return [r for r in recipes if any(k == target for k, n, p in r["outputs"])]

    options = [r for r in sources(key) if r["id"] == args.get("recipe", r["id"])]
    if not options:
        return title + "\nNo matching recipe."
    if len(options) > 1:
        return "Choose a recipe ID\n" + "\n".join(f"{r['id']} · {product(r)} · " +
            ", ".join(items[m]["name"] for m in r["machines"][:3]) for r in options[:10])
    r = options[0]
    path = chain(skills, r["skill"], r["level"])
    requirements = " → ".join(f"{skills[k]['name']} L{n}" for k, n in path) or "Skill requirements unknown"
    lines = [title + f" · recipe #{r['id']}", requirements]
    if name == "craftable":
        if not path:
            return "\n".join(lines)
        result = []
        for profile in roster:
            gaps = []
            for k, level in path:
                known = [int(x["level"]) for x in profile["skills"] if matches(x, k, skills)
                         and x["level"].isascii() and x["level"].isdigit()]
                if level and (not known or max(known) < level):
                    gaps.append(f"{skills[k]['name']} {max(known) if known else '?'}/{level}")
            result.append(label(profile) + " · " + (", ".join(gaps) or "Skills ready"))
        lines.append(paginate(result, args))
    elif name == "materials":
        pending = [(key, args.get("quantity", 1), ())]
        while pending and len(lines) < 28:
            target, qty, seen = pending.pop()
            choices = [r] if not seen else sources(target)
            source = choices[0] if len(choices) == 1 and target not in seen else None
            yield_n = sum(n for k, n, p in source["outputs"] if k == target and p == 100) if source else 0
            prefix = "  " * len(seen) + f"{qty:,} × {items[target]['name']}"
            if not yield_n:
                reason = "source externally" if not choices else "cycle / multiple recipes / uncertain output"
                lines.append(prefix + " · " + reason)
                continue
            runs = (qty+yield_n-1)//yield_n
            lines.append(prefix + f" · {runs:,} runs")
            pending.extend((k, n*runs, seen+(target,)) for k, n in reversed(source["inputs"]))
        if pending:
            lines.append("More branches omitted.")
        lines.append("Per branch, without sharing surplus or by-products.")
    else:
        lines += ["Inputs · " + (", ".join(f"{n} × {items[k]['name']}" for k, n in r["inputs"]) or "none listed"),
                  "Outputs · " + ", ".join(f"{n} × {items[k]['name']} ({p}%)" for k, n, p in r["outputs"]),
                  "Manual / auto seconds · " + fmt(r["manual"]) + " / " + fmt(r["auto"]),
                  "Stations · " + (", ".join(items[k]["name"] for k in r["machines"]) or "none listed")]
        if r["unresolved"]:
            lines.append("Some stations unresolved.")
    return "\n".join(lines)


def skill(db, uid, action, args, catalog):
    now = int(time.time())
    if action == "confirm":
        pending = db.execute("""SELECT sid,before_data,after_data FROM discord_skills
            WHERE uid=? AND undo=0 AND code=? AND expires>?""", (uid, digest(args["code"]), now)).fetchone()
        if not pending:
            raise Notice("Preview expired or unavailable. Start again.")
        sid, before, after = pending
    else:
        sid = args["seedling"]
    row = db.execute("SELECT profile FROM seedlings WHERE id=? AND owner=?", (sid, uid)).fetchone()
    if not row:
        raise Notice("Choose one of your own Seedlings with /ssm seedlings.")
    profile = json.loads(row[0])
    current = json.dumps(profile["skills"], sort_keys=True)
    if action == "list":
        return label(profile) + "\n" + paginate([f"{x['skill']} · L{x['level']}" for x in profile["skills"]], args)
    if action == "confirm":
        if current != before:
            raise Notice("Skills changed since the preview. Start again.")
        profile["skills"] = json.loads(after)
        db.execute("UPDATE seedlings SET profile=?,updated=CURRENT_TIMESTAMP WHERE owner=? AND id=?",
                   (ssm_profiles.validate(profile), uid, sid))
        db.execute("DELETE FROM discord_skills WHERE uid=? AND sid=?", (uid, sid))
        db.execute("INSERT INTO discord_skills VALUES(?,?,?,?,NULL,NULL,1)", (uid, sid, after, before))
        db.execute("INSERT INTO discord_skill_log(uid,sid,before_data,after_data) VALUES(?,?,?,?)", (uid,sid,before,after))
        return "Updated SSM skills for " + label(profile) + ". Use /ssm skill undo to preview reversal."
    if action == "undo":
        old = db.execute("SELECT before_data,after_data FROM discord_skills WHERE uid=? AND sid=? AND undo=1",
                         (uid, sid)).fetchone()
        if not old or current != old[0]:
            raise Notice("No recent Discord edit can safely be undone.")
        after = old[1]
        restored = json.loads(after)
        changed = [f"{s['skill']} L{s['level']}" for s in restored if s not in profile["skills"]]
        removed = [s["skill"] for s in profile["skills"] if s not in restored]
        detail = "Restore " + ", ".join(changed) if changed else "Remove " + ", ".join(removed)
    elif action == "set":
        skills = catalog()["skills"]
        key = find(skills, args["skill"])
        entry = skills[key]
        level = args["level"]
        if type(level) is not int or not 0 <= level <= (entry.get("max") or 0):
            raise Notice(f"Enter a level from 0 to {entry.get('max')}.")
        found = [x for x in profile["skills"] if matches(x, key, skills)]
        if len(found) > 1:
            raise Notice("Resolve duplicate entries in SSM first.")
        old = found[0]["level"] if found else "unrecorded"
        if str(level) == old:
            raise Notice("That level is already recorded.")
        record = dict(skillKey=key, skill=entry["name"], level=str(level))
        if found:
            profile["skills"][profile["skills"].index(found[0])] = record
        else:
            profile["skills"].append(record)
        ssm_profiles.validate(profile)
        after = json.dumps(profile["skills"], sort_keys=True)
        detail = f"{entry['name']} · {old} → {level} (clears progress for this skill)"
    else:
        raise Notice("Choose a skill action.")
    code = secrets.token_hex(5)
    db.execute("INSERT OR REPLACE INTO discord_skills VALUES(?,?,?,?,?,?,0)",
               (uid, sid, current, after, digest(code), now+300))
    return f"Preview · #{sid} {label(profile)}\n{detail}\nWithin 5 minutes use /ssm skill confirm code:{code}"


def execute(db, event, directory, site):
    discord = event["member"]["user"]["id"]
    data = event["data"]["options"][0]
    name = data["name"]
    if name == "skill":
        data = data["options"][0]
    args = {opt["name"]: opt["value"] for opt in data.get("options", [])}
    if name == "help":
        return ("SSM · Public /ssm news · Pair at " + site + "/#user with /ssm link · /ssm unlink\n"
                "Reports · reports, " + ", ".join(REPORTS) + "\nCatalog · " + ", ".join(LOOKUPS) +
                "\nPersonal · seedlings, skill list / set / confirm / undo\nReplies are private to you.")
    if name == "news":
        issues = ssm_issues.listings(db, latest=True, key=args.get("issue"))
        message = "No matching published issue."
        if issues:
            i = issues[0]
            message = f"#{i['id']} · {i['title']} · {i['published'][:10]}\n{i['summary']}\n{site}/issues/{i['id']}"
        return message + f"\nArchive · {site}/issues"
    if name == "unlink":
        db.execute("DELETE FROM discord_links WHERE discord=?", (discord,))
        return "Discord disconnected."
    if name == "link":
        if db.execute("SELECT 1 FROM discord_links WHERE discord=?", (discord,)).fetchone():
            return "Already linked. Use /ssm unlink before switching."
        result = db.execute("""UPDATE discord_links SET discord=?,digest=NULL,expires=NULL
            WHERE digest=? AND expires>? AND uid IN (SELECT id FROM accounts WHERE enabled=1)""",
            (discord, digest(args["code"]), int(time.time())))
        return "Linked to SSM." if result.rowcount else "Invalid or expired code. Open User in SSM for a new one."
    row = db.execute("""SELECT a.id,a.role FROM accounts a JOIN discord_links d ON a.id=d.uid
                        WHERE a.enabled=1 AND d.discord=?""", (discord,)).fetchone()
    if not row:
        raise Notice("Link your account under " + site + "/#user and run /ssm link.")
    user = dict(row)

    def catalog():
        path = directory / ssm_crafting.FILENAME
        if not path.is_file():
            raise Notice("No local crafting catalog installed.")
        return json.loads(path.read_bytes())

    if name in REPORTS or name == "reports":
        return report(db, user, name, args)
    if name in LOOKUPS:
        roster = ssm_profiles.skill_roster(db, user) if name == "craftable" else []
        return lookup(catalog(), name, args, roster) + "\nGame data © Klang · via TacoSeed"
    if name == "seedlings":
        return paginate([f"#{s['id']} · {label(s['profile'])}" for s in ssm_profiles.seedlings(db, user["id"])], args)
    if name == "skill":
        return skill(db, user["id"], data["name"], args, catalog)
    return "Use /ssm help."
