"""Self-contained example world. Never open the live database here."""
from contextlib import closing
import csv
import io
import json
import math
import random
import sqlite3
import threading
import zipfile

from seed_analytics import connect, cols, import_zip, STATISTICS
import ssm_auth as auth
import ssm_profiles as profiles
import ssm_stockpiles
from ssm_showcase import Showcase

TOWN = "Willow Basin"
SHOP = "Fern & Field Apothecary"
USER = {"id": 1, "username": "SkyGardener", "role": "guest"}
DAYS = range(151, 241)
SUPPLIES = ("Bandage", "Cold Compress", "Healing Salve", "Antibiotics", "Splint")
_LOCK = threading.Lock()
_snapshot = None


def crafting():
    """Fictional definitions for the isolated visitor demo."""
    data = {
        "version": "Demo",
        "items": {
            "tea": dict(id=1, name="Basin Tea", category="Drinks", volume=0.5,
                        description="A fragrant blend from Willow Basin."),
            "bud": dict(id=2, name="Willow Bud", category="Materials"),
            "leaf": dict(id=3, name="Pressed Leaf", category="Materials"),
            "press": dict(id=4, name="Field Press", category="Machines", machine=True),
            "pot": dict(id=5, name="Tea Kettle", category="Machines", machine=True),
            "guide": dict(id=6, name="Brewing Basics", category="Books",
                          book=dict(skill="brew", low=1, high=10)),
            "tin": dict(id=11, name="River Tin", category="Materials"),
            "bandage": dict(id=21, name="Bandage", category="Remedies"),
            "compress": dict(id=22, name="Cold Compress", category="Remedies"),
            "salve": dict(id=23, name="Healing Salve", category="Remedies"),
            "pills": dict(id=24, name="Antibiotics", category="Remedies"),
            "splint": dict(id=25, name="Splint", category="Remedies"),
            "timber": dict(id=26, name="Timber", category="Materials"),
            "grain": dict(id=27, name="Grain", category="Materials"),
        },
        "skills": {
            "garden": dict(id=7, name="Garden Lore", category="Gardening", max=30, xp=240),
            "brew": dict(id=8, name="Brewing", category="Gardening", max=30, xp=180,
                         parent="garden", level=3, bonus=0.02),
        },
        "recipes": [
            dict(id=9, inputs=[["leaf", 3]], outputs=[["tea", 2, 100]], machines=["pot"],
                 unresolved=[], manual=300, auto=600, skill="brew", level=5, trains=["brew"]),
            dict(id=10, inputs=[["bud", 2]], outputs=[["leaf", 1, 100]], machines=["press"],
                 unresolved=[], manual=120, auto=None, skill="garden", level=1, trains=["garden"]),
            dict(id=12, inputs=[["tin", 4]], outputs=[["pot", 1, 100]], machines=["press"],
                 unresolved=[], manual=480, auto=None, skill="garden", level=3, trains=["garden"]),
        ],
    }
    for group in ("items", "skills"):
        for key, value in data[group].items():
            value["icon"] = key + ".svg"
    return data


def crafting_icon(key):
    # Original geometric examples. Demo image requests never read host files.
    shapes = {
        "tea.svg": "M9 25H46V36Q46 50 28 50T9 36Z M46 29H51Q62 36 46 41 M19 17L23 9 M31 17L35 9",
        "bud.svg": "M32 55V36M32 40Q7 38 9 15Q32 16 32 40Q30 11 54 9Q57 35 32 40Z",
        "tin.svg": "M8 34L26 15L54 21L56 34L37 51L7 45Z M8 34L37 40L54 21M37 40V51",
        "leaf.svg": "M10 51Q4 9 54 9Q54 54 10 51L43 20M26 35V23M26 35H38",
        "press.svg": "M9 54H55M14 54V14H50V54M32 14V30M22 30H42M24 43H40",
        "pot.svg": "M16 49Q7 23 31 23T47 49Z M19 26Q28 -4 43 26 M49 39L57 24H52L45 31",
        "guide.svg": "M12 12H50V53H12Z M22 12V53M29 23H43M29 32H39",
        "garden.svg": "M31 54V26M31 45Q6 45 9 25Q31 28 31 45Q35 25 55 25Q54 47 31 45M31 26Q15 17 31 6Q49 17 31 26Z",
        "brew.svg": "M23 8H41M28 8V26L12 51H52L36 26V8M22 36H42",
        "bandage.svg": "M9 42L42 9Q55 2 60 19L23 56Q4 61 9 42Z M19 32L33 46M32 19L46 33",
        "compress.svg": "M14 12H50L54 52H10Z M32 18V46M20 25L44 39M20 39L44 25",
        "salve.svg": "M12 23H52V47Q52 53 46 53H18Q12 53 12 47Z M9 13H55V23H9Z M32 29V46M24 37H40",
        "pills.svg": "M11 34L34 11C47 -1 65 17 53 30L30 53C17 65 -1 47 11 34Z M22 23L41 42",
        "splint.svg": "M18 7H30V57H18Z M35 7H47V57H35Z M12 17H53V25H12Z M12 39H53V47H12Z",
        "timber.svg": "M6 33L38 7L57 17V33L26 58L6 48Z M6 33L26 43L57 17M26 43V58M12 39L20 43",
        "grain.svg": "M32 57V24M32 26Q20 15 32 6Q44 15 32 26 M32 38Q13 36 13 20Q31 23 32 38 M32 49Q51 47 51 31Q33 34 32 49",
    }
    if key in shapes:
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
                f'<path d="{shapes[key]}" stroke="#ffd265" fill="#395845" stroke-width="4" '
                'stroke-linejoin="round" stroke-linecap="round"/></svg>')


def archive(tables):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
        for key, rows in tables.items():
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([field for field, _ in cols(key)])
            writer.writerows(rows)
            z.writestr(key + ".csv", buf.getvalue())
    return stream.getvalue()


def reports(db):
    rng = random.Random(703)
    stats = {key: [] for key in STATISTICS}
    finances = {owner: {"balance": [], "transactions": []} for owner in (TOWN, SHOP)}
    balances = {TOWN: 88000, SHOP: 14000}
    population = 218
    for i, day in enumerate(DAYS):
        h = day * 24
        sales = rng.randint(60, 150) + int(24*math.sin(i/6))
        tax = sales // 3
        wage = rng.randint(140, 260)
        item = SUPPLIES[i % len(SUPPLIES)]
        payments = {
            TOWN: [("Business Tax", SHOP, TOWN, tax, "", ""),
                   ("Income Tax", "River Quarter", TOWN, rng.randint(260, 740), "", ""),
                   ("Seedling Wage", TOWN, "Sage Reed", wage, "", ""),
                   ("Item Purchase", TOWN, SHOP, sales, item, sales//5)],
            SHOP: [("Item Purchase", "Grove Clinic", SHOP, sales*3, item, sales),
                   ("Item Purchase", TOWN, SHOP, sales, item, sales//5),
                   ("Seedling Wage", SHOP, "Mira Vale", wage, "", ""),
                   ("Local Delivery", SHOP, "Hilltop Freight", rng.randint(36, 130), "", ""),
                   ("Business Tax", SHOP, TOWN, tax, "", "")]}
        for owner, records in payments.items():
            for j, (category, sender, recipient, amount, resource, quantity) in enumerate(records):
                incoming = recipient == owner
                hour = h + (5, 9, 14, 18, 21)[j]
                balances[owner] += amount if incoming else -amount
                finances[owner]["transactions"].append((hour, day, "in" if incoming else "out",
                    amount, category, sender, recipient, resource, quantity, "completed"))
                finances[owner]["balance"].append((hour, day, balances[owner],
                    amount if incoming else 0, 0 if incoming else amount))
        if i % 4 == 0:
            population += 3
            stats["population_events"].append((h, day, "moved_in", 3))
        if i in (31, 66):
            population -= 1
            stats["deaths"].append((h, day, "Old age", "", 1))
        mood = round(.78 + .06*math.sin(i/5) + rng.uniform(-.03, .03), 3)
        stats["stats"].append((h, day, wage, mood, 16+i//15, round(.9+.04*math.sin(i/7), 3),
            rng.randint(5, 22), rng.randint(3, 12), 360, population, round(1+i/800, 3),
            25000+i*170+sales*12, 64000+i*131, 41000+i*190, balances[TOWN]))
        for need in ("Health", "Sleep", "Food", "Social"):
            stats["needs"].append((h, day, need, round(rng.uniform(.68, .97), 2), rng.randint(0, 6)))
        for skill in ("First Aid", "Medicine", "Pharmacy", "Surgery", "Farming", "Cooking"):
            stats["skills"].append((h, day, skill, rng.randint(18, 60), round(rng.uniform(3, 6), 1), 9))
        stats["mood_reasons"].append((h, day, "CharacterHealth", -rng.randint(5, 30), rng.randint(2, 12)))
        for name, share in (("top_1_percent", .21), ("next_9_percent", .30),
                            ("next_40_percent", .34), ("poorest_50_percent", .15)):
            stats["wealth_strata"].append((h, day, name, int((41000+i*190)*share), share))
        for resource in (*SUPPLIES, "Timber", "Grain"):
            for kind, count in (("stock", rng.randint(60, 420)), ("made", rng.randint(5, 24)),
                                ("used", rng.randint(2, 16)), ("decayed", rng.randint(0, 3))):
                if kind == "stock":
                    if resource == "Cold Compress":
                        count = 60 + (240-day)*4
                    elif resource == "Bandage":
                        count = 190 + i
                    elif resource == "Grain":
                        count = 400 - i*2
                if count:
                    stats["resources"].append((h, day, kind, resource, count))
        for supply, units in (("Basin Tea", 2), ("Pressed Leaf", 1), ("Willow Bud", 3)):
            stats["resources"].append((h, day, "stock", supply, units))
        stats["resources"].append((h, day, "gathered", "Timber", rng.randint(14, 80)))
    for owner, tables in finances.items():
        totals = {}
        for _, _, direction, amount, category, *_ in tables["transactions"]:
            totals.setdefault(category, [0, 0])[direction == "out"] += amount
        tables["categories"] = [(category, *values) for category, values in totals.items()]
        import_zip(db, archive(tables), "example-finance-day240.zip", owner,
                   "society" if owner == TOWN else "business")
    import_zip(db, archive(stats), "example-statistics-day240.zip", TOWN, "society")


def roster(db):
    weekdays = "Monday,Tuesday,Wednesday,Thursday,Friday"
    for name, age, job, skill, friend, site in (
            ("Mira Vale", 29, "Pharmacist", "Pharmacy", "Sage Reed", SHOP),
            ("Sage Reed", 36, "Medic", "First Aid", "Mira Vale", "Grove Clinic")):
        blocks = [
            ("Rest", "Daily", 0, 6, "Willow House", "violet"),
            ("Breakfast", "Daily", 6, 8, "Market Hall", "green"),
            (job + " shift", weekdays, 8, 16, site, "amber"),
            ("Garden club", "Saturday,Sunday", 8, 16, "River Gardens", "green"),
            ("Study " + skill, "Daily", 16, 18, "Library", "blue"),
            ("Dinner with " + friend, "Daily", 18, 21, "Market Hall", "rose"),
            ("Rest", "Daily", 21, 24, "Willow House", "violet")]
        schedule = [dict(activity=a, day=d, start=f"{s:02}:00", end=f"{e:02}:00",
                         location=loc, color=color) for a, d, s, e, loc, color in blocks]
        schedule[5]["invitees"] = friend
        schedule[4]["priorities"] = [dict(activityTagId=1, skillId=age, needId=0,
                                          interestId=0, resourceId=0, threshold=-1)]
        db.execute("INSERT OR IGNORE INTO schedule_names(kind,game_id,name) VALUES ('activityTagId',1,'Study')")
        db.execute("INSERT INTO schedule_names(kind,game_id,name) VALUES ('skillId',?,?)", (age, skill))
        db.commit()
        profiles.save(db, USER["id"], {"profile": {
            "name": name, "age": age, "stage": "Adult", "society": TOWN,
            "cultivator": "SkyGardener" if site == SHOP else "RiverGardener",
            "skills": [{"skill": skill, "level": "8"}, {"skill": "Cooking", "level": "4"},
                       {"skill": "Garden Lore", "skillKey": "garden", "level": "4", "progress": 52},
                       {"skill": "Brewing", "skillKey": "brew", "level": "6" if site == SHOP else "2", "progress": 17}],
            "perks": [{"perk": "Early riser", "effect": "Enjoys morning shifts"}],
            "preferences": [{"preference": "Gardening", "details": "Medicinal herbs"}],
            "relationships": [{"name": friend, "relationship": "Best friend"}],
            "businesses": [{"business": SHOP, "role": "Owner" if site == SHOP else "Advisor"}],
            "jobs": [{"job": job, "employer": SHOP if site == SHOP else TOWN}],
            "schedules": schedule, "notes": "Organizes the weekend garden club with " + friend + "."}})


def build():
    with closing(connect(":memory:")) as db:
        auth.initialize(db)
        profiles.initialize(db)
        ssm_stockpiles.initialize(db)
        db.execute("""INSERT INTO accounts(id,username,email,role,enabled,password_hash)
                      VALUES (1,?,'sky@example.invalid','guest',0,'')""", (USER["username"],))
        db.commit()
        reports(db)
        db.executemany("INSERT INTO stockpile_goals VALUES(?,?,?,?,?)", [
            (TOWN, "Cold Compress", 80, 150, "demo1"),
            (TOWN, "Bandage", 100, 250, "demo2"),
            (TOWN, "Grain", 200, 300, "demo3"),
            (TOWN, "Basin Tea", 3, 5, "tea")])
        db.execute("INSERT INTO business_links(entity,owner,society) VALUES (?,?,?)", (SHOP, 1, TOWN))
        for branch, name, offset in [(1, "Market", 0), (2, "Riverside", 30)]:
            db.execute("INSERT INTO stock_branches VALUES(?,?,?,?,?)", (branch, SHOP, name, TOWN, name))
            for tau in range(234,241):
                containers = [{"name":"Counter", "items":[{"resource":"Bandage","quantity":20+offset}]},
                              {"name":"Store room", "items":[{"resource":"Bandage","quantity":10+(240-tau)*3},
                                                             {"resource":"Splint","quantity":18+offset},
                                                             {"resource":"Basin Tea","quantity":1 if branch==1 else 5},
                                                             {"resource":"Willow Bud","quantity":6+offset}]}]
                db.execute("INSERT INTO branch_stocktakes VALUES(?,?,1,?,?)",
                           (branch,tau,json.dumps(containers),str(tau)))
            db.execute("INSERT INTO branch_goals VALUES(?,?,?,?,?)", (branch,"Bandage",35,50,name))
            db.execute("INSERT INTO branch_goals VALUES(?,?,?,?,?)", (branch,"Basin Tea",2,5,name))
        db.commit()
        roster(db)
        with db:
            profiles.set_cultivator_level(db, USER["id"], "SkyGardener", 24)
            profiles.set_cultivator_level(db, USER["id"], "RiverGardener", 12)
        for entity, kind, metrics in ((TOWN, "society", ["PopulationCount", "AverageMood", "SocietyGDP"]),
                                      (SHOP, "business", ["income", "expenditure", "net"])):
            auth.save_rules(db, {"subject": "role:guest", "kind": kind, "entity": entity,
                                 "settings": {"reports.view": "allow", "transactions.sender": "allow",
                                              "transactions.recipient": "allow"}})
            Showcase().save(db, {"entity": entity, "kind": kind, "metrics": metrics})
        return db.serialize()


def open_demo():
    global _snapshot
    with _LOCK:
        if _snapshot is None:
            _snapshot = build()
    db = sqlite3.connect(":memory:")
    db.deserialize(_snapshot)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db
