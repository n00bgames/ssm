"""Local SEED finance/statistics import and analytics engine; Python 3.11+, stdlib."""
from __future__ import annotations
import argparse, csv, hashlib, io, json, re, sqlite3, zipfile
from pathlib import Path
import math
import seed_native

SCHEMA = {
    "balance": "sim_hour:I sim_day:I closing_balance:I money_in:I money_out:I",
    "categories": "category:T money_in:I money_out:I",
    "transactions": "sim_hour:I sim_day:I direction:T amount:I category:T sender:T recipient:T resource:T resource_amount:N status:T",
    "stats": "sim_hour:I sim_day:I AverageDailyWage:R AverageMood:R BusinessCount:I EmploymentRate:R OnlinePlayerCount:I OpenJobPositions:I PopulationCapacity:I PopulationCount:I PriceIndex:R SocietyGDP:R WealthBusinesses:I WealthSeedlings:I WealthTreasury:I",
    "population_events": "sim_hour:I sim_day:I event_type:T count:I",
    "deaths": "sim_hour:I sim_day:I cause:T need:T count:I",
    "needs": "sim_hour:I sim_day:I need:T avg_satisfaction:R crisis_count:I",
    "skills": "sim_hour:I sim_day:I skill:T seedling_count:I avg_level:R max_level:I",
    "mood_reasons": "sim_hour:I sim_day:I source:T negative_contribution:R thought_count:I",
    "wealth_strata": "sim_hour:I sim_day:I bucket:T wealth_sum:I wealth_share:R",
    "resources": "sim_hour:I sim_day:I kind:T resource:T count:I",
}
FINANCE = {"balance", "categories", "transactions"}
STATISTICS = set(SCHEMA) - FINANCE
TYPE = {"I":"INTEGER","R":"REAL","N":"REAL","T":"TEXT"}
def cols(table):
    return [tuple(s.split(":")) for s in SCHEMA[table].split()]
def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS reports (
      id INTEGER PRIMARY KEY, entity TEXT NOT NULL, entity_kind TEXT NOT NULL,
      report_kind TEXT NOT NULL, filename TEXT NOT NULL, hash TEXT NOT NULL,
      start_hour INTEGER NOT NULL, end_hour INTEGER NOT NULL, end_day INTEGER NOT NULL,
      imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, archive BLOB NOT NULL,
      UNIQUE(entity,entity_kind,report_kind,hash),
      UNIQUE(entity,entity_kind,report_kind,end_day,end_hour)
    );
    CREATE INDEX IF NOT EXISTS report_span ON reports(entity,entity_kind,report_kind,start_hour,end_hour);
    """)
    for t in SCHEMA:
        fields = ", ".join(f'"{c}" {TYPE[k]}' for c,k in cols(t))
        db.execute(f"CREATE TABLE IF NOT EXISTS raw_{t}(report_id INTEGER REFERENCES reports(id), ordinal INTEGER NOT NULL, {fields}, PRIMARY KEY(report_id,ordinal))")
        if t!="categories":
            db.execute(f"CREATE INDEX IF NOT EXISTS ix_{t}_hour ON raw_{t}(report_id,sim_hour)")
            db.execute(f"""CREATE VIEW IF NOT EXISTS {t} AS SELECT r.entity,r.entity_kind,v.*
                FROM raw_{t} v JOIN reports r ON r.id=v.report_id
                WHERE NOT EXISTS (SELECT 1 FROM reports n WHERE n.entity=r.entity AND n.entity_kind=r.entity_kind
                AND n.report_kind=r.report_kind AND n.start_hour<=v.sim_hour AND n.end_hour>=v.sim_hour
                AND (n.end_day>r.end_day OR (n.end_day=r.end_day AND n.end_hour>r.end_hour)))""")
    db.commit()
    return db

def parse_archive(data, filename, end_day=None):
    if len(data)>20*1024*1024: raise ValueError("ZIP exceeds 20 MiB")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist()
        if len(infos)>11 or sum(i.file_size for i in infos)>100*1024*1024: raise ValueError("Archive exceeds safe bounds")
        names=[i.filename for i in infos]
        if len(set(names))!=len(names) or any(n not in {t+".csv" for t in SCHEMA} for n in names): raise ValueError("Unexpected or duplicate ZIP members")
        tables={n[:-4] for n in names}
        if tables==FINANCE: kind="finance"
        elif tables==STATISTICS: kind="statistics"
        else: raise ValueError("Unrecognized or incomplete report")
        result={}; hours=[]
        for t in tables:
            spec=cols(t); expected=[c for c,k in spec]
            with z.open(t+".csv") as file:
                reader=csv.reader(io.TextIOWrapper(file,encoding="utf-8-sig",newline=""))
                if next(reader,None)!=expected: raise ValueError(f"Unexpected header in {t}.csv")
                parsed=[]
                for i,row in enumerate(reader,2):
                    if len(row)!=len(spec): raise ValueError(f"{t}:{i} wrong column count")
                    clean=[]
                    for (c,k),v in zip(spec,row):
                        if k=="T": clean.append(v)
                        elif v=="":
                            if k=="N" or (t=="stats" and c in {"PriceIndex","SocietyGDP"}): clean.append(None)
                            else: raise ValueError(f"{t}:{i} missing {c}")
                        else:
                            x=int(v) if k=="I" else float(v)
                            if k=="I" and not -(2**63)<=x<2**63: raise ValueError(f"{t}:{i} integer outside SQLite range")
                            if k!="I" and not math.isfinite(x): raise ValueError(f"{t}:{i} nonfinite value")
                            clean.append(x)
                    if t!="categories":
                        if clean[0]<0 or clean[1]!=clean[0]//24: raise ValueError(f"{t}:{i} incorrect sim_day")
                        hours.append(clean[0])
                    parsed.append(tuple(clean))
                result[t]=parsed
    if not hours: raise ValueError("Report has no time coordinates")
    match=re.search(r"-day(\d+)\.zip$",filename,re.I)
    if end_day is None:
        if not match: raise ValueError("Provide export ending sim_day for nonstandard filename")
        end_day=int(match[1])
    start=(end_day-89)*24; end=max(hours)
    if start<0 or min(hours)<start or end//24>end_day: raise ValueError("Report timestamps outside declared 90-tau window")
    if end//24!=end_day: raise ValueError("No observation on declared final day; coverage is ambiguous")
    if kind=="finance": validate_finance(result)
    return kind,start,end,end_day,result

def validate_finance(tables):
    if seed_native.validate_finance(tables):
        return
    from collections import defaultdict
    byhour=defaultdict(lambda:[0,0]); bycat=defaultdict(lambda:[0,0])
    for h,d,direction,amount,category,*rest in tables["transactions"]:
        if direction not in ("in","out") or amount<0: raise ValueError("Unsupported transaction direction/amount")
        i=direction=="out"; byhour[h][i]+=amount; bycat[category][i]+=amount
    balances={r[0]:r for r in tables["balance"]}
    if len(balances)!=len(tables["balance"]): raise ValueError("Duplicate balance observation")
    if set(byhour)-set(balances): raise ValueError("Missing balance hour")
    for h,d,b,inc,out in balances.values():
        if byhour[h]!=[inc,out]: raise ValueError(f"Transaction/hour totals disagree at {h}")
    for a,b in zip(sorted(balances.values()),sorted(balances.values())[1:]):
        if b[2]-a[2]!=b[3]-b[4]: raise ValueError("Closing balance does not reconcile")
    categories={r[0]:list(r[1:]) for r in tables["categories"]}
    if len(categories)!=len(tables["categories"]) or dict(bycat)!=categories: raise ValueError("Category totals do not reconcile")

def import_zip(db,data,filename,entity,entity_kind,end_day=None):
    entity=entity.strip()
    if not entity or entity_kind not in ("business","society"): raise ValueError("Explicit entity name and type required")
    kind,start,end,day,tables=parse_archive(data,filename,end_day)
    if kind=="statistics" and entity_kind!="society": raise ValueError("Statistics reports belong to societies")
    digest=hashlib.sha256(data).hexdigest()
    scope=(entity,entity_kind,kind)
    old=db.execute("SELECT id FROM reports WHERE entity=? AND entity_kind=? AND report_kind=? AND hash=?",(*scope,digest)).fetchone()
    if old:return {"status":"already imported","id":old[0]}
    if db.execute("SELECT 1 FROM reports WHERE entity=? AND entity_kind=? AND report_kind=? AND end_day=? AND end_hour=?",(*scope,day,end)).fetchone():
        raise ValueError("Different export at same ending time; revision order ambiguous, no changes made")
    # Source rows never overwritten. Later observed coverage wins as a complete multiset,
    # including empty sparse event intervals. Compare overlapping complete historical hours;
    # reject changed data away from older terminal hour until explicitly adjudicated.
    from collections import Counter
    warnings=[]
    with db:
        for r in db.execute("SELECT id,start_hour,end_hour,end_day FROM reports WHERE entity=? AND entity_kind=? AND report_kind=? AND start_hour<=? AND end_hour>=?",(*scope,end,start)):
            lo=max(start,r["start_hour"]); hi=min(end,r["end_hour"])
            older_end=min(end,r["end_hour"])
            for t,rows in tables.items():
                if t=="categories":continue
                fields=",".join('"'+c+'"' for c,k in cols(t))
                existing=[tuple(v) for v in db.execute(f"SELECT {fields} FROM raw_{t} WHERE report_id=? AND sim_hour BETWEEN ? AND ?",(r["id"],lo,hi))]
                incoming=[v for v in rows if lo<=v[0]<=hi]
                native=seed_native.compare_overlap(existing,incoming,older_end)
                if native is None:
                    a=Counter(existing);b=Counter(incoming)
                    historic=sum(n for v,n in (a-b).items() if v[0]<older_end)+sum(n for v,n in (b-a).items() if v[0]<older_end)
                    existing_only=sum((a-b).values());incoming_only=sum((b-a).values())
                else:
                    historic,existing_only,incoming_only=native
                if historic:
                    raise ValueError(f"Unexpected historical overlap revision in {t} ({historic} differing occurrences); no changes made")
                if existing_only or incoming_only:
                    warnings.append(f"{t}: terminal-hour revision, {existing_only} existing / {incoming_only} incoming differing occurrences")
        cur=db.execute("INSERT INTO reports(entity,entity_kind,report_kind,filename,hash,start_hour,end_hour,end_day,archive) VALUES(?,?,?,?,?,?,?,?,?)",(*scope,filename,digest,start,end,day,data))
        rid=cur.lastrowid
        for t,rows in tables.items():
            placeholders=",".join("?" for _ in range(len(cols(t))+2))
            db.executemany(f"INSERT INTO raw_{t} VALUES({placeholders})",((rid,i,*row) for i,row in enumerate(rows,1)))
    return {"status":"imported","id":rid,"kind":kind,"coverage":[start,end],"rows":{t:len(v) for t,v in tables.items()},"warnings":warnings}

def records(db,sql,params=()):
    return [dict(r) for r in db.execute(sql,params)]
def entities(db):
    return records(db,"SELECT entity,entity_kind,COUNT(*) reports,MIN(start_hour) first_hour,MAX(end_hour) last_hour FROM reports GROUP BY entity,entity_kind ORDER BY entity")
def coverage(db,entity,kind):
    return records(db,"SELECT id,report_kind,filename,start_hour,end_hour,end_day,imported_at,hash FROM reports WHERE entity=? AND entity_kind=? ORDER BY start_hour,end_hour",(entity,kind))
def stats(db,entity,kind,start=None,end=None,*,parties=()):
    clauses=["entity=?","entity_kind=?"]; p=[entity,kind]
    if start is not None:clauses.append("sim_hour>=?");p.append(start)
    if end is not None:clauses.append("sim_hour<=?");p.append(end)
    where=" AND ".join(clauses)
    def q(sql):return records(db,sql.format(w=where),p)
    def latest(t,dim=""):
        return q(f"SELECT * FROM {t} WHERE {{w}} ORDER BY sim_hour DESC"+(", "+dim if dim else "")+" LIMIT 1")
    finance=q("SELECT COUNT(*) transactions,COALESCE(SUM(CASE WHEN direction='in' THEN amount ELSE 0 END),0) income,COALESCE(SUM(CASE WHEN direction='out' THEN amount ELSE 0 END),0) expenditure,COUNT(DISTINCT sim_day) active_taus FROM transactions WHERE {w}")[0]
    finance["net"]=finance["income"]-finance["expenditure"]
    finance["latest_balance"]=latest("balance")
    first=q("SELECT * FROM balance WHERE {w} ORDER BY sim_hour LIMIT 1")
    finance["opening_balance"]=first[0]["closing_balance"]-first[0]["money_in"]+first[0]["money_out"] if first else None
    finance["by_category"]=q("SELECT category,COUNT(*) events,SUM(CASE WHEN direction='in' THEN amount ELSE 0 END) income,SUM(CASE WHEN direction='out' THEN amount ELSE 0 END) expenditure,SUM(CASE WHEN direction='in' THEN amount ELSE -amount END) net FROM transactions WHERE {w} GROUP BY category ORDER BY income+expenditure DESC")
    finance["by_tau"]=q("SELECT sim_day,COUNT(*) events,SUM(CASE WHEN direction='in' THEN amount ELSE 0 END) income,SUM(CASE WHEN direction='out' THEN amount ELSE 0 END) expenditure,SUM(CASE WHEN direction='in' THEN amount ELSE -amount END) net FROM transactions WHERE {w} GROUP BY sim_day ORDER BY sim_day")
    # Never group by a hidden party, even if its name would be removed later.
    if "sender" in parties and "recipient" in parties:
        finance["counterparties"]=q("""SELECT CASE WHEN direction='in' THEN sender ELSE recipient END counterparty,
            COUNT(*) events,SUM(CASE WHEN direction='in' THEN amount ELSE 0 END) income,
            SUM(CASE WHEN direction='out' THEN amount ELSE 0 END) expenditure FROM transactions
            WHERE {w} GROUP BY counterparty ORDER BY income+expenditure DESC""")
    elif "sender" in parties:
        finance["senders"]=q("""SELECT sender,COUNT(*) events,SUM(amount) income FROM transactions
            WHERE {w} AND direction='in' GROUP BY sender ORDER BY income DESC""")
    elif "recipient" in parties:
        finance["recipients"]=q("""SELECT recipient,COUNT(*) events,SUM(amount) expenditure FROM transactions
            WHERE {w} AND direction='out' GROUP BY recipient ORDER BY expenditure DESC""")
    finance["resource_trades"]=q("SELECT resource,direction,COUNT(*) events,SUM(amount) total_value,SUM(resource_amount) quantity,CASE WHEN SUM(resource_amount)>0 AND COUNT(resource_amount)=COUNT(*) THEN SUM(amount)*1.0/SUM(resource_amount) END weighted_unit_value FROM transactions WHERE {w} AND resource!='' GROUP BY resource,direction ORDER BY total_value DESC")
    finance["balance_by_tau"]=q("SELECT sim_day,sim_hour,closing_balance FROM (SELECT sim_day,sim_hour,closing_balance,ROW_NUMBER() OVER(PARTITION BY sim_day ORDER BY sim_hour DESC) n FROM balance WHERE {w}) WHERE n=1 ORDER BY sim_day")
    finance["resource_prices_by_tau"]=q("SELECT sim_day,resource,direction,COUNT(*) events,SUM(amount) total_value,SUM(resource_amount) quantity,CASE WHEN SUM(resource_amount)>0 AND COUNT(resource_amount)=COUNT(*) THEN SUM(amount)*1.0/SUM(resource_amount) END weighted_unit_value FROM transactions WHERE {w} AND resource!='' GROUP BY sim_day,resource,direction ORDER BY sim_day,resource,direction")
    finance["status"]=q("SELECT status,COUNT(*) events,SUM(amount) value FROM transactions WHERE {w} GROUP BY status")
    series=q("SELECT * FROM stats WHERE {w} ORDER BY sim_hour")
    # Avoid averaging already-aggregated percentages as if they were individual observations.
    deltas={}
    if series:
        for key,_ in cols("stats")[2:]:
            a,b=series[0][key],series[-1][key]
            deltas[key]={"first":a,"latest":b,"change":b-a if a is not None and b is not None else None}
    def latest_group(t):
        last=latest(t)
        if not last:return []
        return q(f"SELECT * FROM {t} WHERE {{w}} AND sim_hour={int(last[0]['sim_hour'])}")
    resources=q("SELECT resource,kind,SUM(count) amount,COUNT(*) events FROM resources WHERE {w} AND kind!='stock' GROUP BY resource,kind ORDER BY resource,kind")
    stock_h=q("SELECT MAX(sim_hour) h FROM resources WHERE {w} AND kind='stock'")[0]["h"]
    stock=q(f"SELECT resource,SUM(count) quantity,sim_hour FROM resources WHERE {{w}} AND kind='stock' AND sim_hour={stock_h} GROUP BY resource,sim_hour ORDER BY quantity DESC") if stock_h is not None else []
    flow_summary=q("SELECT resource,SUM(CASE WHEN kind='made' THEN count ELSE 0 END) made,SUM(CASE WHEN kind='gathered' THEN count ELSE 0 END) gathered,SUM(CASE WHEN kind='used' THEN count ELSE 0 END) used,SUM(CASE WHEN kind='decayed' THEN count ELSE 0 END) decayed FROM resources WHERE {w} AND kind IN ('made','gathered','used','decayed') GROUP BY resource ORDER BY resource")
    for r in flow_summary:r["recorded_net_flow"]=r["made"]+r["gathered"]-r["used"]-r["decayed"]
    return {"entity":entity,"entity_kind":kind,"coverage":coverage(db,entity,kind),"finance":finance,
        "society":{"series":series,"metric_changes":deltas,
        "population_events":q("SELECT event_type,SUM(count) count FROM population_events WHERE {w} GROUP BY event_type"),
        "deaths":q("SELECT cause,need,SUM(count) count FROM deaths WHERE {w} GROUP BY cause,need"),
        "needs_latest":latest_group("needs"),"skills_latest":latest_group("skills"),"mood_latest":latest_group("mood_reasons"),"wealth_latest":latest_group("wealth_strata"),
        "resource_flows":resources,"resource_flow_summary":flow_summary,"stock_latest":stock}}


def history_columns(table, parties):
    """Use the same projection for search, displayed records and CSV headers."""
    if table not in SCHEMA or table == "categories":
        raise ValueError("Unknown history table")
    return [(c, k) for c, k in cols(table) if c not in ("sender", "recipient") or c in parties]


def category_clause(categories, params):
    """Match whole exported category names. An omitted filter includes every category."""
    if not categories:
        return ""
    params.extend(categories)
    return " AND category IN (" + ",".join("?" for _ in categories) + ")"


def chart_transactions(db, entity, kind, day, metric, offset=0, *, parties=(), categories=()):
    """Page through the same reconciled transactions used for a daily finance point."""
    if metric not in ("income", "expenditure", "net", "events", "closing_balance"):
        raise ValueError("Unknown finance metric.")
    if day < 0 or offset < 0:
        raise ValueError("Invalid day or page.")
    # Use the indexed hour range. Imports enforce sim_day == sim_hour // 24.
    where = "entity=? AND entity_kind=? AND sim_hour BETWEEN ? AND ?"
    params = [entity, kind, day * 24, day * 24 + 23]
    if metric in ("income", "expenditure"):
        where += " AND direction=?"
        params.append("in" if metric == "income" else "out")
    where += category_clause(categories, params)
    # The picker needs categories for the whole day, including later pages.
    groups = db.execute(f"""SELECT category,COUNT(*),
        SUM(CASE WHEN direction='in' THEN amount ELSE 0 END),
        SUM(CASE WHEN direction='out' THEN amount ELSE 0 END)
        FROM transactions WHERE {where} GROUP BY category""", params).fetchall()
    # Stable tie breaks retain distinct occurrences of identical payments across pages.
    fields = [c for c, _ in history_columns("transactions", parties) if c != "sim_day"]
    items = records(db, f"""SELECT {','.join(fields)} FROM transactions WHERE {where}
        ORDER BY amount DESC,sim_hour,report_id,ordinal LIMIT 25 OFFSET ?""", (*params, offset))
    return {"count": sum(r[1] for r in groups), "income": sum(r[2] for r in groups),
            "expenditure": sum(r[3] for r in groups), "items": items,
            "categories": [r[0] for r in groups]}


def browse(db,entity,kind,table,start=None,end=None,query="",limit=200,offset=0,*,parties=(),categories=()):
    columns=history_columns(table, parties)
    fields=[c for c,k in columns]
    clauses=["entity=?","entity_kind=?"]; p=[entity,kind]
    if start is not None:clauses.append("sim_hour>=?");p.append(start)
    if end is not None:clauses.append("sim_hour<=?");p.append(end)
    if query:
        searchable=[c for c,k in columns if k=="T"]
        if searchable:
            clauses.append("("+" OR ".join(f'instr(lower("{c}"),lower(?))>0' for c in searchable)+")")
            p.extend([query]*len(searchable))
    w=" AND ".join(clauses)
    if categories:
        if table != "transactions":
            raise ValueError("Category filters require transaction records.")
        w += category_clause(categories, p)
    return records(db,f"SELECT {','.join(fields)} FROM {table} WHERE {w} ORDER BY sim_hour DESC,report_id,ordinal LIMIT ? OFFSET ?",(*p,max(1,min(limit,1000000)),max(0,offset)))

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--db",default="seed.sqlite3")
    sub=ap.add_subparsers(dest="command",required=True)
    i=sub.add_parser("import");i.add_argument("file",type=Path);i.add_argument("--entity",required=True);i.add_argument("--kind",choices=["society","business"],required=True);i.add_argument("--end-day",type=int)
    sub.add_parser("entities")
    a=sub.add_parser("analytics");a.add_argument("--entity",required=True);a.add_argument("--kind",choices=["society","business"],required=True);a.add_argument("--start",type=int);a.add_argument("--end",type=int)
    s=sub.add_parser("serve");s.add_argument("--port",type=int,default=28467);s.add_argument("--host",choices=["127.0.0.1","0.0.0.0"],default="127.0.0.1",help="Use 0.0.0.0 only inside a locally published container")
    args=ap.parse_args()
    if args.command=="serve":
        from seed_web import serve
        serve(args.db,args.port,args.host);return
    with connect(args.db) as db:
        if args.command=="import":result=import_zip(db,args.file.read_bytes(),args.file.name,args.entity,args.kind,args.end_day)
        elif args.command=="entities":result=entities(db)
        else:result=stats(db,args.entity,args.kind,args.start,args.end,parties=("sender","recipient"))
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
