"""Host-reviewed interest observations. Keep screenshots out of SQLite."""
import json
import re
from statistics import median

from PIL import ImageOps

import ssm_scan


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS interest_notes(
        name TEXT PRIMARY KEY COLLATE NOCASE, revision INTEGER NOT NULL, payload TEXT NOT NULL
    )""")


def catalog(db, raw):
    rows = db.execute("SELECT name, revision, payload FROM interest_notes").fetchall()
    if not rows:
        return raw
    data = json.loads(raw)
    interests = data.setdefault("interests", {})
    data["interestRevisions"] = {}
    for name, version, payload in rows:
        interests[name] = json.loads(payload)
        data["interestRevisions"][name] = version
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def clean(value, maximum=256, optional=False):
    if not isinstance(value, str) or len(value) > maximum or (not optional and not value.strip()):
        raise ValueError("Check the length of each interest, perk and activity field.")
    return " ".join(value.split())


def save(db, data, source):
    name = clean(data["name"], 60)
    if name in ("__proto__", "constructor", "prototype"):
        raise ValueError("Choose a different interest name.")
    try:
        base = json.loads(source.read_bytes())
    except OSError as exc:
        raise ValueError("Install the crafting catalog first.") from exc
    previous = db.execute("SELECT name,revision FROM interest_notes WHERE name=?", (name,)).fetchone()
    names = list(base.get("interests", {})) + [row[0] for row in db.execute("SELECT name FROM interest_notes")]
    if any(n != name and n.casefold() == name.casefold() for n in names):
        raise ValueError("Use the existing interest spelling.")
    revision = previous[1] if previous else 0
    if type(data["revision"]) is not int or data["revision"] != revision:
        raise ValueError("Another Host changed this interest. Reload before editing.")
    if not previous and len(names) >= 128:
        raise ValueError("Interest limit reached.")
    payload = dict(skills=[], perks={}, descriptions={}, contributors=[], variants={})
    for field, limit in (("skills", 100), ("perks", 100), ("activities", 1500)):
        rows = data[field]
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError(f"Use a list of up to {limit} {field}.")
        seen = set()
        for row in rows:
            label = clean(row if field == "skills" else row["name"])
            if label.casefold() in seen:
                raise ValueError(f"Keep only one entry for {label}.")
            seen.add(label.casefold())
            if field == "skills":
                payload["skills"].append(label)
            elif field == "perks":
                payload["perks"][label] = clean(row["effect"], 256, True)
                desc = clean(row.get("description", ""), 1000, True)
                if desc:
                    payload["descriptions"][label] = desc
            else:
                count = row["count"]
                if type(count) is not int or not 1 <= count <= 50:
                    raise ValueError("Enter a route count between 1 and 50.")
                payload["contributors"].append(label)
                if count > 1:
                    payload["variants"][label] = count
    if not payload["perks"] and not payload["contributors"]:
        raise ValueError("Add at least one perk or activity before publishing.")
    db.execute("INSERT OR REPLACE INTO interest_notes VALUES (?,?,?)",
               (name, revision + 1, json.dumps(payload, ensure_ascii=False)))
    return {"revision": revision + 1, "group": payload}


def lines(words):
    """Cluster by baseline first. A list row can contain several separate chips."""
    rows = []
    for word in sorted(words, key=lambda w: w[1]):
        if not rows or abs(word[1] - median(w[1] for w in rows[-1])) > word[3] * .66:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row) for row in rows]


def phrase(row):
    return " ".join(w[4] for w in row).strip()


def parse(words, mode):
    rows = lines(words)
    result = {"perks": [], "activities": []}
    marker = next((i for i, row in enumerate(rows) if re.match(r"^Effects\b", phrase(row), re.I)), None)
    if mode == "auto":
        if marker is not None:
            mode = "detail"
        elif any("associated perks" in phrase(row).lower() for row in rows):
            mode = "grid"
        else:
            mode = "activities"
    if mode == "detail":
        if marker is None:
            return result
        candidates = [(i, [w for w in row if re.fullmatch(r"[A-Z][\w'’-]+|of|the|and|in|a", w[4])])
                      for i, row in enumerate(rows[:marker])]
        candidates = [(i, row) for i, row in candidates if len(phrase(row)) >= 3 and phrase(row) != "Perk"]
        if not candidates:
            return result
        i, title = max(candidates, key=lambda pair: (median(w[3] for w in pair[1]), len(pair[1])))
        effect = " ".join(phrase(row) for row in rows[i+1:marker])
        description = " ".join(phrase(row) for row in rows[marker+1:])
        if effect:
            result["perks"].append(dict(name=phrase(title), effect=effect, description=description))
        return result

    for row in rows:
        if re.search(r"associated perks|contributing activities", phrase(row), re.I):
            continue
        chunks = []
        for word in row:
            x, _, _, h, text = word
            if not chunks or x - (chunks[-1][-1][0] + chunks[-1][-1][2]) > h*1.2 or "Produce" in text:
                chunks.append([])
            chunks[-1].append(word)
        for chunk in chunks:
            label = re.sub(r"^[^A-Za-z]+", "", phrase(chunk))
            label = re.sub(r"^(?:\w{1,2}\W*\s+)(?=[A-Z])", "", label)
            if len(label) < 4 or not re.fullmatch(r"[A-Z][\w'’ &():.,/-]+", label):
                continue
            if mode == "grid":
                result["perks"].append(dict(name=label, effect="", description=""))
            elif mode == "activities":
                result["activities"].append(label)
    return result


def scan(data, mode):
    if mode not in ("auto", "detail", "grid", "activities"):
        raise ValueError("Choose an interest panel type.")

    def recognize(image):
        if image.width * image.height > 3_000_000:
            raise ValueError("Crop to just the interest panel, up to 3 megapixels.")
        gray = ImageOps.grayscale(image)
        if gray.width < 1300:
            gray = gray.resize((2 * gray.width, 2 * gray.height))
        return parse(ssm_scan.words(gray.point(lambda v: 255 if v < 143 else 0)), mode)

    return ssm_scan.read_panel(data, recognize)
