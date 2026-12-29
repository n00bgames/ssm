"""Shared order snapshots. Upload rights use SSM's per-society rules."""
import csv
from datetime import datetime, timezone
import hashlib
import io
import math
import re

import ssm_auth as auth


def initialize(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS market_imports(
        id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, digest TEXT NOT NULL,
        uploaded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        owner INTEGER REFERENCES accounts ON DELETE SET NULL, UNIQUE(entity,digest));
      CREATE TABLE IF NOT EXISTS market_orders(
        batch INTEGER NOT NULL REFERENCES market_imports ON DELETE CASCADE,
        captured TEXT NOT NULL, market TEXT NOT NULL, category TEXT COLLATE NOCASE NOT NULL,
        item TEXT COLLATE NOCASE NOT NULL, side TEXT NOT NULL, price REAL NOT NULL, quantity INTEGER);
      CREATE INDEX IF NOT EXISTS market_orders_book ON market_orders(batch,market,category,item,side,captured);
    """)


def timestamp(value, default):
    if not value:
        return default
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Use a time zone.")
    return stamp.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def parse(data, entity):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    aliases = {"itemname":"item", "resource":"item", "scope":"market", "ordertype":"side",
               "unitprice":"price", "qty":"quantity", "timestamp":"capturedat"}
    headers = [re.sub(r"[ _-]", "", h.lower()) for h in next(reader, [])]
    headers = [aliases.get(h,h) for h in headers]
    if len(set(headers)) != len(headers) or not {"category","item","market","side","price"} <= set(headers):
        raise ValueError("Use Category, Item, Market, Side and Price. Optional fields are Quantity, Society and CapturedAt.")
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    result = []
    for cells in reader:
        if not any(cell.strip() for cell in cells):
            continue
        if len(result) >= 50000:
            raise ValueError("Import up to 50,000 orders per file.")
        if len(cells) != len(headers):
            raise ValueError(f"Check the column count on row {reader.line_num}.")
        row = dict(zip(headers, (cell.strip() for cell in cells)))
        if row.get("society") and row["society"].casefold() != entity.casefold():
            raise ValueError(f"Row {reader.line_num} belongs to another society. Check your destination.")
        item, category = row["item"], row["category"]
        market, side = row["market"].title(), row["side"].title()
        if (not all(v and v.isprintable() and len(v) <= 160 for v in (item,category))
                or market not in ("Local","Global") or side not in ("Buy","Sell")):
            raise ValueError(f"Check row {reader.line_num}. Use a category, item, Local or Global, and Buy or Sell.")
        try:
            price = float(row["price"])
            qty = int(row["quantity"]) if row.get("quantity") else None
            stamp = timestamp(row.get("capturedat"), now)
            if not math.isfinite(price) or price <= 0 or (qty is not None and not 0 < qty < 2**53):
                raise ValueError()
        except (ValueError, OverflowError):
            raise ValueError(f"Check price, whole quantity or ISO timestamp with time zone on row {reader.line_num}.") from None
        result.append((stamp,market,category,item,side,price,qty))
    if not result:
        raise ValueError("This CSV has no orders.")
    return hashlib.sha256(data).hexdigest(), result


def store(db, user, name, parsed):
    entity, _ = auth.require(db, user, "society.market", name, "society")
    if not any(t["entity"] == entity and t["kind"] == "society" for t in auth.targets(db)):
        raise ValueError("Choose an existing society.")
    digest, rows = parsed
    cur = db.execute("INSERT OR IGNORE INTO market_imports(entity,owner,digest) VALUES(?,?,?)",
                     (entity, user["id"], digest))
    if not cur.rowcount:
        return {"status":"Already imported"}
    db.executemany("INSERT INTO market_orders VALUES(?,?,?,?,?,?,?,?)", ((cur.lastrowid,*r) for r in rows))
    return {"status":f"Imported {len(rows):,} orders"}


def read(db, user, query):
    if not query:
        rights = auth.permissions(db, user)
        published = {r[0] for r in db.execute("SELECT DISTINCT entity FROM market_imports")}
        allowed = {t["entity"] for t in auth.targets(db) if t["kind"] == "society" and (
            user["role"] == "host" or "society.market" in rights.get((t["entity"],"society"), ()))}
        return [{"entity":name,"upload":name in allowed} for name in sorted(published | allowed, key=str.casefold)]
    name, _ = auth.scope(query["entity"],"society")
    # Preserve every order in the most recent capture per product, market and side.
    # A partial scan of one product never wipes out the other products.
    books = """WITH ranked AS (
        SELECT o.*, dense_rank() OVER (PARTITION BY market,category,item,side
            ORDER BY captured DESC,batch DESC) AS sequence
        FROM market_orders o JOIN market_imports i ON o.batch=i.id WHERE i.entity=?) """
    if "item" in query:
        categories = query["category"]
        category = categories[0] if isinstance(categories, list) else categories
        rows = db.execute(books+"""SELECT market,side,price,quantity,captured,sequence FROM ranked
            WHERE category=? AND item=? AND sequence<=2
            ORDER BY sequence,market,side,CASE WHEN side='Buy' THEN -price ELSE price END""",
                          (name, category, query["item"]))
        return [dict(row) for row in rows]
    rows = db.execute(books+"""SELECT market,category,item,
          max(CASE WHEN side='Buy' THEN price END) AS best_buy,
          min(CASE WHEN side='Sell' THEN price END) AS best_sell,
          max(CASE WHEN side='Buy' THEN captured END) AS buy_time,
          max(CASE WHEN side='Sell' THEN captured END) AS sell_time,
          count(*) AS orders FROM ranked WHERE sequence=1
          GROUP BY market,category,item ORDER BY category,item,market""", (name,))
    return [dict(r) for r in rows]
