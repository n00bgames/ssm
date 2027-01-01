"""Generate private, evidence-linked leads locally. No player names or raw transactions."""
from collections import defaultdict
import json
import math

from ssm_showcase import LABELS


def number(n):
    return f"{n:,.3f}".rstrip("0").rstrip(".")


def freight(db, *, all_topics=False):
    # Export tax is evidence of exports. Shipping and missing recipients are not.
    # Never combine shipping and tax quantities: they may describe the same goods.
    last = db.execute("SELECT MAX(end_day) FROM reports WHERE report_kind='finance'").fetchone()[0]
    if last is None:
        return []
    start = max(0, last - 89)
    rows = db.execute("""
        SELECT category,trim(resource),sim_day,SUM(resource_amount),COUNT(*),
               SUM(CASE WHEN trim(coalesce(recipient,''))='' THEN 1 ELSE 0 END)
        FROM transactions WHERE sim_day BETWEEN ? AND ? AND lower(trim(status))='completed'
          AND resource_amount>0 AND length(trim(resource)) BETWEEN 1 AND 80
          AND ((category='Export Tax' AND entity_kind='society' AND direction='in')
               OR (category='Global Shipping' AND direction='out'))
        GROUP BY category,trim(resource),sim_day ORDER BY sim_day""", (start, last))
    goods = defaultdict(list)
    for category, product, day, amount, count, blank in rows:
        if math.isfinite(amount):
            goods[category, product].append((day, amount, count, blank))
    ranked = []
    for (category, product), days in goods.items():
        volume = sum(row[1] for row in days)
        if not math.isfinite(volume):
            continue
        count = sum(row[2] for row in days)
        blanks = sum(row[3] for row in days)
        peak, amount, *_ = max(days, key=lambda row: row[1])
        export = category == "Export Tax"
        if not all_topics and count < 2 and volume < 50:
            continue
        units = number(volume)
        records = f"{count} entries" if count > 1 else "one entry"
        if export:
            title = f"Who’s shipping out all that {product}?"
            opening = (f"Somebody’s been busy moving {product}. Is it bound for another settlement "
                       f"on Avesta, or is the demand off-world? "
                       f"This reporter went looking for a destination in the export tax books "
                       f"and found {records} covering {units} units.")
            question = ("Are local workshops still getting what they need? This reporter wants to hear "
                        "from suppliers and the Seedlings waiting on deliveries.")
        else:
            title = f"What’s moving through the freight lanes? {product} to the tune of {units} units"
            opening = (f"The freight books tell a curious tale. This reporter counted {records} "
                       f"for {product} on the global shipping ledger, covering {units} units.")
            question = "A new building project or a routine order? The freight charges alone can’t tell us."
        if len(days) > 1:
            opening += (f" The busiest tau was {peak}, with {number(amount)} units in the books. "
                        f"That’s {amount / volume:.0%} of the recorded volume in a single tau.")
        else:
            opening += f" All of it turned up on Tau {peak}."
        if blanks == count:
            opening += " Every recipient line was blank."
        elif blanks:
            opening += f" The recipient line was blank on {blanks} of those entries."
        body = opening + "\n\n" + question
        evidence = (f"{category} · Tau {start}–{last} · {records} · {len(days)} active "
                    f"{'tau' if len(days) == 1 else 'taus'} · {units} units · {blanks} blank recipients. "
                    "Combined reports, completed entries with positive quantities only. "
                    "These figures don’t establish a destination or a single trader.")
        ranked.append((volume, days[-1][0], {"title": title, "body": body, "evidence": evidence}))
    ranked.sort(key=lambda row: row[:2], reverse=True)
    return [p for _, _, p in (ranked if all_topics else ranked[:5])]


QUESTIONS = {
    "PopulationCount": "What’s bringing Seedlings here, and what might send them elsewhere?",
    "PopulationCapacity": "Which neighbourhoods have room for the next wave of arrivals?",
    "OpenJobPositions": "Which trades are looking for hands, and what skills do applicants need?",
    "BusinessCount": "Which trades are changing the face of the market?",
    "EmploymentRate": "What’s it like to look for work here today?",
    "AverageDailyWage": "What can a day’s pay buy at the local market?",
    "AverageMood": "How do Seedlings describe life in the neighbourhood?",
    "PriceIndex": "Which everyday purchases are residents feeling most?",
}


def local(db, *, all_topics=False):
    leads = []
    for name, kind, selected in db.execute("SELECT entity,kind,metrics FROM showcase ORDER BY entity,kind"):
        for key in json.loads(selected):
            if key not in LABELS:
                continue
            if key == "balance":
                table, field = "balance", "closing_balance"
            elif key in ("net", "income", "expenditure", "transactions") or kind != "society":
                # Whole-history totals aren't point-in-time snapshots.
                continue
            else:
                table, field = "stats", key
            # Only fixed, allowlisted columns can reach SQL.
            data = db.execute(f"""SELECT sim_day,{field} FROM {table}
                WHERE entity=? AND entity_kind=? AND {field} IS NOT NULL
                ORDER BY sim_hour DESC LIMIT 192""", (name, kind))
            points = {}
            for day, value in data:
                if math.isfinite(value):
                    points.setdefault(day, value)
                if len(points) >= 8:
                    break
            if len(points) < 2:
                continue
            end, start = max(points), min(points)
            a, b = points[start], points[end]
            flat = number(a) == number(b)
            if flat and not all_topics:
                continue
            label = LABELS[key]
            verb = "rose" if b > a else "fell"
            question = QUESTIONS.get(key, "What’s behind the change, and will it last?")
            change = (f"was {number(a)} on both Tau {start} and Tau {end}" if flat else
                      f"{verb} from {number(a)} on Tau {start} to {number(b)} on Tau {end}")
            leads.append({"title": f"{name} · {question}",
                          "body": f"{label} in {name} {change}. {question}",
                          "evidence": f"Selected {kind} metric · {label} · Last observation on each tau."})
    return leads if all_topics else leads[:6]


def ideas(db):
    if db.in_transaction:
        return _edition(db)
    with db:
        db.execute("BEGIN")
        return _edition(db)


def _edition(db):
    trade = freight(db)
    stories = trade + local(db)
    # One fictional aside at most, stable across refreshes of the same edition.
    if trade and len(stories) >= 3:
        day = db.execute("SELECT MAX(end_day) FROM reports WHERE report_kind='finance'").fetchone()[0]
        story = trade[(day + 1) % len(trade)]
        gossip = (
            "Tammy reckons the Duck Drones know more than they’re letting on. "
            "She offered to show this reporter their route on a map. It was my map.",
            "Tammy’s theory involves a very large shed and a very small padlock. "
            "She declined to explain how she knew the size of the padlock.",
            "Our local source Tammy suspects a stockpile. Asked where she’d look first, "
            "she suggested my desk. I’m still looking for the key.",
        )
        story["body"] += "\n\n" + gossip[day % len(gossip)]
        story["evidence"] += " Tammy’s tip is fictional colour."
    return stories


def latest_lead(db, source, evidence):
    """Match pre-existing drafts from their generated source and evidence, never AI prose."""
    if not source.startswith("SSM · "):
        return None
    title = source.removeprefix("SSM · ")
    facts = evidence.splitlines()[-1] if evidence else ""
    if facts.startswith("Selected "):
        # The question alone isn't unique. Include the entity, kind and metric.
        return next((lead for lead in local(db, all_topics=True)
                     if lead["title"] == title and lead["evidence"] == facts), None)
    category = facts.partition(" · ")[0]
    if category not in ("Export Tax", "Global Shipping"):
        return None
    def product(label):
        if category == "Global Shipping":
            return label.rpartition(" to the tune of ")[0] or None
        return label
    target = product(title)
    if target:
        # Match ordinary assignments exactly, including any edition-specific aside.
        for leads in (lambda: ideas(db), lambda: freight(db, all_topics=True)):
            for lead in leads():
                if lead["evidence"].startswith(category+" · ") and product(lead["title"]) == target:
                    return lead
    return None
