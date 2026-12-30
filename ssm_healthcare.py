"""Medical supply observations, skills, mood and gross sales from reconciled exports."""
import ssm_auth as auth

# Conservative name matching avoids counting clothing, training books, equipment
# used to manufacture supplies, and resources such as treated wood.
SUPPLIES = (
    "Advanced Burn Treatment Kit", "Anesthetic", "Antacids", "Antibiotics", "Antiseptics",
    "Antispasmodic", "Bandage", "Blood Pressure Pills", "Burn Cream", "Cold Compress",
    "Compression Wrap", "Cooling Gel", "Cough Syrup", "Defibrillator", "Dental Treatment Kit",
    "Endoscope", "Eye Drops", "Eye Speculum", "Healing Salve", "Heart Pills", "Heart Spray",
    "Heat Patch", "Heparin Gel", "Herbal Ointment", "Herbal Tonic", "IV Catheter",
    "Inhaler", "Laxative", "Liver Pills", "Liver Tonic", "Medical Herbal Tea", "Mouthwash",
    "Muscle Balm", "Muscle Relaxant", "Oxygen Mask", "Painkillers", "Penlight", "Probiotics",
    "Scalpel", "Splint", "Surgical Repair Kit", "Suture Needle",
)
ITEM_NAMES = {s.casefold(): s for s in SUPPLIES}
SKILLS = {"Burn Care", "Cardiology", "Dentistry", "Emergency Response", "First Aid",
          "Gastroenterology", "Infectiology", "Medicine", "Nephrology", "Neurology",
          "Ophthalmology", "Pharmacy", "Physiotherapy", "Traumatology", "Wound Care"}


def _add(record, key, value):
    if value is not None:
        record[key] = record.get(key, 0) + value


def _needs(db, scope, day):
    where = "entity=? AND entity_kind=? AND sim_hour BETWEEN ? AND ?"
    # A snapshot replaces the whole prior set, including needs that disappeared.
    for hour, need, satisfaction, crises in db.execute(f"""
            SELECT sim_hour,need,avg_satisfaction,crisis_count FROM needs
            WHERE {where} ORDER BY sim_hour,need""", scope):
        current = day(hour)
        if current.get("needs_hour") != hour:
            current.update(needs_hour=hour, needs={})
        current["needs"][need] = {"satisfaction": satisfaction, "crises": crises}


def summary(db, user, entity, kind, start=None, end=None):
    entity, kind = auth.require(db, user, "reports.view", entity, kind)
    if start is not None and end is not None and start > end:
        raise ValueError("Invalid report range.")
    first = 0 if start is None else start
    last = 2**63 - 1 if end is None else end
    where = "entity=? AND entity_kind=? AND sim_hour BETWEEN ? AND ?"
    scope = (entity, kind, first, last)
    days = {}
    supplies = {}
    skills = []
    stock_hour = skill_hour = mood_hour = None

    def day(hour):
        tau = hour // 24
        return days.setdefault(tau, {"sim_day": tau, "items": {}, "sales": [], "used": {}})

    def supply(name):
        return supplies.setdefault(name, {"Supply": name})

    def item(hour, name):
        return day(hour)["items"].setdefault(name, {})

    if kind == "society":
        _needs(db, scope, day)
        hours = {}
        # Find the last stock observation in each tau across ALL resources. An
        # omitted item in the newest snapshot must not inherit yesterday's stock.
        stock = {}
        for hour, event, raw, qty in db.execute(f"""SELECT sim_hour,kind,resource,count
                FROM resources WHERE {where} AND kind IN ('stock','made','used','decayed','gathered')""", scope):
            current = day(hour)
            if event != "stock":
                hours.setdefault(hour // 24, set()).add(hour)
            if event == "used":
                _add(current["used"], raw, qty)
            name = ITEM_NAMES.get(raw.strip().casefold())
            if event == "stock":
                tau = hour // 24
                if hour > current.get("stock_hour", -1):
                    current["stock_hour"] = hour
                    stock[tau] = {}
                if name and hour == current["stock_hour"]:
                    _add(stock[tau], name, qty)
            elif name and event != "gathered":
                _add(item(hour, name), event.title(), qty)
                _add(supply(name), event.title(), qty)
        for tau, observed in hours.items():
            days[tau]["activity_hours"] = len(observed)
        if stock:
            latest = max(stock)
            stock_hour = days[latest]["stock_hour"]
            for tau, quantities in stock.items():
                for name, qty in quantities.items():
                    item(tau*24, name)["Stock"] = qty
                    record = supply(name)
                    if tau == latest:
                        record["Stock"] = qty

        skill_hour = db.execute(f"SELECT MAX(sim_hour) FROM skills WHERE {where}", scope).fetchone()[0]
        if skill_hour is not None:
            skills = [dict(r) for r in db.execute(f"""SELECT skill,seedling_count,avg_level,max_level
                FROM skills WHERE {where} AND sim_hour=? ORDER BY seedling_count DESC,skill""",
                (*scope, skill_hour)) if r["skill"] in SKILLS]
        # Use the last snapshot per day, even when CharacterHealth is absent.
        for hour, source, impact, thoughts in db.execute(f"""SELECT sim_hour,source,negative_contribution,
                thought_count FROM mood_reasons WHERE {where} ORDER BY sim_hour""", scope):
            current = day(hour)
            if current.get("sim_hour") != hour:
                current.update(sim_hour=hour, MoodImpact=None, HealthThoughts=None)
            mood_hour = hour
            if source == "CharacterHealth":
                current.update(MoodImpact=impact, HealthThoughts=thoughts)

    sources = [(entity, kind)]
    if kind == "society":
        rights = auth.permissions(db, user)
        sources.extend((name, "business") for name, in db.execute(
            "SELECT entity FROM business_links WHERE society=? ORDER BY entity", (entity,))
            if user["role"] == "host" or "reports.view" in rights.get((name, "business"), set()))

    sellers = []
    for name, source_kind in sources:
        source = (name, source_kind, first, last)
        coverage = [r[0] for r in db.execute(f"""SELECT DISTINCT sim_day FROM balance
                    WHERE {where} ORDER BY sim_day""", source)]
        if not coverage:
            continue
        for tau in coverage:
            day(tau*24)["finance"] = True
        seller = {"Seller": name, "Type": source_kind, "FirstTau": coverage[0], "LastTau": coverage[-1],
                  "Sales": 0, "Revenue": 0, "MissingQty": 0}
        sellers.append(seller)
        for tau, raw, units, revenue, count, missing in db.execute(f"""
                SELECT sim_day,resource,SUM(resource_amount),SUM(amount),COUNT(*),
                       COUNT(*)-COUNT(resource_amount)
                FROM transactions WHERE {where} AND direction='in'
                  AND lower(trim(category))='item purchase' AND lower(trim(status))='completed'
                GROUP BY sim_day,resource ORDER BY sim_day,resource""", source):
            label = ITEM_NAMES.get(raw.strip().casefold())
            if not label:
                continue
            day(tau*24)["sales"].append({"Seller": name, "Type": source_kind, "Supply": label,
                                         "Units": units, "Revenue": revenue, "Sales": count, "MissingQty": missing})
            for record in (seller, supply(label), item(tau*24, label)):
                _add(record, "Sold", units)
                _add(record, "Revenue", revenue)
                _add(record, "Sales", count)
                _add(record, "MissingQty", missing)
        if seller["Sales"] == 0:
            seller["Sold"] = 0

    return {"days": [days[tau] for tau in sorted(days)], "supplies": sorted(supplies.values(),
            key=lambda r: (-r.get("Used", 0), -r.get("Sold", 0), r["Supply"])),
            "skills": skills, "skill_hour": skill_hour, "mood_hour": mood_hour,
            "stock_hour": stock_hour, "sellers": sellers}
