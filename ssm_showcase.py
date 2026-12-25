"""Host-selected aggregates for sign-in and signed-in entity profiles."""
import base64
from functools import lru_cache
import io
import json
import math
import threading

from PIL import Image

from ssm_auth import AuthError, scope

LABELS = {
    "balance": "Latest balance", "income": "Total income", "expenditure": "Total expenditure",
    "net": "Net cash flow", "transactions": "Transactions",
    "PopulationCount": "Population", "PopulationCapacity": "Population capacity",
    "BusinessCount": "Businesses", "EmploymentRate": "Employment rate",
    "OpenJobPositions": "Open jobs", "AverageMood": "Average mood",
    "AverageDailyWage": "Average daily wage", "OnlinePlayerCount": "Players online",
    "PriceIndex": "Price index", "SocietyGDP": "Society GDP",
    "WealthBusinesses": "Business wealth", "WealthSeedlings": "Seedling wealth",
    "WealthTreasury": "Treasury wealth",
}


@lru_cache(maxsize=16)
def logo_preview(picture):
    """Cache by approved bytes so replacements are visible at the next visit."""
    try:
        with Image.open(io.BytesIO(picture), formats=("PNG",)) as image:
            image.thumbnail((160, 160), Image.Resampling.LANCZOS)
            image.info.clear()
            output = io.BytesIO()
            image.save(output, "PNG")
            return base64.b64encode(output.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def aggregate(db, entity, kind):
    target = (entity, kind)
    values = {}
    balance = db.execute("""SELECT closing_balance FROM balance WHERE entity=? AND entity_kind=?
                            ORDER BY sim_hour DESC LIMIT 1""", target).fetchone()
    if balance:
        values["balance"] = balance[0]
    count, income, expense = db.execute("""SELECT COUNT(*),
        SUM(CASE WHEN direction='in' THEN amount ELSE 0 END),
        SUM(CASE WHEN direction='out' THEN amount ELSE 0 END)
        FROM transactions WHERE entity=? AND entity_kind=?""", target).fetchone()
    if count or balance:
        values.update(transactions=count, income=income or 0, expenditure=expense or 0,
                      net=(income or 0) - (expense or 0))
    if kind == "society":
        latest = db.execute("""SELECT * FROM stats WHERE entity=? AND entity_kind=?
                               ORDER BY sim_hour DESC LIMIT 1""", target).fetchone()
        if latest:
            values.update(dict(latest))
    return {key: values[key] for key in LABELS if type(values.get(key)) in (int, float)
            and math.isfinite(values[key])}


class Showcase:
    # A grant for a future upload and a pending logo do not create a profile.
    DIRECTORY = """SELECT entity,entity_kind AS kind FROM reports
                   UNION SELECT entity,kind FROM retained_entities
                   UNION SELECT entity,'society' FROM society_logos
                   UNION SELECT entity,'business' FROM business_links"""

    def directory(self, db):
        logos = {r[0] for r in db.execute("SELECT entity FROM business_logos")}
        return [{"entity": name, "kind": kind, "logo": kind == "business" and name in logos}
                for name, kind in db.execute(self.DIRECTORY + " ORDER BY kind,entity")]

    def profile(self, db, entity, kind):
        entity, kind = scope(entity, kind)
        with db:
            db.execute("BEGIN")
            row = db.execute(f"""SELECT s.metrics FROM ({self.DIRECTORY}) AS d
                LEFT JOIN showcase s ON s.entity=d.entity AND s.kind=d.kind
                WHERE d.entity=? AND d.kind=?""", (entity, kind)).fetchone()
            if row is None:
                raise AuthError("Profile not found.", 404)
            metrics = self.selected(db, entity, kind, row[0])
            result = {"entity": entity, "kind": kind, "metrics": metrics}
            if metrics and kind == "business" and db.execute(
                    "SELECT 1 FROM business_logos WHERE entity=?", (entity,)).fetchone():
                result["logo"] = True
            return result

    def __init__(self):
        # Include every source so removing older imports or reusing IDs expires the total.
        self.cache = {}
        self.lock = threading.Lock()

    def values(self, db, entity, kind):
        target = (entity, kind)
        with self.lock:
            revision = tuple(tuple(r) for r in db.execute(
                "SELECT id,hash FROM reports WHERE entity=? AND entity_kind=? ORDER BY id", target))
            if not revision:
                self.cache.pop(target, None)
                return {}
            if target not in self.cache or self.cache[target][0] != revision:
                self.cache[target] = revision, aggregate(db, *target)
            return self.cache[target][1]

    def settings(self, db):
        choices = []
        for entity, kind, selected in db.execute("""
            SELECT DISTINCT r.entity,r.entity_kind,s.metrics FROM reports r LEFT JOIN showcase s
                ON s.entity=r.entity AND s.kind=r.entity_kind ORDER BY r.entity_kind,r.entity"""):
            choices.append({"entity": entity, "kind": kind, "selected": json.loads(selected or "[]"),
                            "values": self.values(db, entity, kind)})
        return {"labels": LABELS, "choices": choices}

    def save(self, db, data):
        target = scope(data["entity"], data["kind"])
        keys = data["metrics"]
        if not isinstance(keys, list) or len(keys) != len(set(keys)):
            raise ValueError("Choose a list of metrics.")
        if keys and not set(keys) <= self.values(db, *target).keys():
            raise ValueError("Select available metrics for this entity.")
        with db:
            if keys:
                db.execute("INSERT OR REPLACE INTO showcase VALUES(?,?,?)", (*target, json.dumps(keys)))
            else:
                db.execute("DELETE FROM showcase WHERE entity=? AND kind=?", target)
        return {"ok": True}

    def selected(self, db, entity, kind, selected):
        # Neither display accepts caller-supplied metric keys or exposes raw rows.
        if not selected:
            return []
        values = self.values(db, entity, kind)
        return [{"label": LABELS[k], "value": values[k]} for k in json.loads(selected)
                if k in LABELS and k in values]

    def public(self, db):
        for entity, kind, selected in db.execute("SELECT * FROM showcase ORDER BY random()"):
            metrics = self.selected(db, entity, kind, selected)
            if metrics:
                result = {"entity": entity, "kind": kind, "metrics": metrics}
                # Only the chosen entry can publish a preview. Never use the review queue.
                row = db.execute("""SELECT picture FROM society_logos WHERE entity=? AND ?='society'
                                    UNION ALL
                                    SELECT picture FROM business_logos WHERE entity=? AND ?='business'""",
                                 (entity, kind, entity, kind)).fetchone()
                if row and (preview := logo_preview(row[0])):
                    result["logo"] = preview
                return result
        return {}
