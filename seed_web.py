"""SSM HTTP interface. Keep the published port on loopback behind the HTTPS proxy."""
from contextlib import closing
import csv
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
from urllib.parse import parse_qs, urlsplit
import zipfile

from seed_analytics import connect, entities, import_zip, stats, browse, history_columns, chart_transactions
from seed_native import native_path
import ssm_auth as auth
import ssm_backup
import ssm_demo
import ssm_crafting
import ssm_icons
import ssm_update
import ssm_deploy
import ssm_profiles as profiles
import ssm_scan
import ssm_interests
import ssm_newsroom
import ssm_pitches
import ssm_editorial
import ssm_issues
import ssm_stockpiles
import ssm_projects
import ssm_jobs
import ssm_government
import ssm_market
import ssm_branches
import ssm_stock_scan
import ssm_production
import ssm_properties
import ssm_maps
import ssm_registration as registration
import ssm_commands
import ssm_delete
import ssm_healthcare
import ssm_hospital
from ssm_showcase import Showcase

ROOT = Path(__file__).resolve().parent
DASHBOARD_ASSETS = ("/sections.js", "/sections.css", "/charts.js", "/healthcare.js", "/scheduler.js", "/jobs.js", "/government.js", "/market.js", "/crafting.js", "/interest-scanner.js", "/planner.js", "/progressions.js", "/projects.js", "/scan.js", "/stockpiles.js", "/branches.js", "/production.js", "/properties.js", "/maps.js", "/map-pins.js", "/sam-sweep.js", "/map-light.js", "/map-studio.js", "/map-import.js", "/map-stitch.js")
BRAND_ASSETS = {
    "/brand/ssm.svg": ("ssm.svg", "image/svg+xml"),
    "/brand/ssm-icon.svg": ("ssm-icon.svg", "image/svg+xml"),
    "/brand/production-example.png": ("production-example.png", "image/png"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
}


def make_server(db_path, port=28467, host="127.0.0.1"):
    native = native_path()
    if native:
        import subprocess
        subprocess.run([native, "--version"], check=True, timeout=10)
    if db_path == ":memory:":
        raise ValueError("Web app requires a persistent database file")
    with closing(connect(db_path)) as db:
        auth.initialize(db)
        ssm_deploy.initialize(db)
        profiles.initialize(db)
        ssm_jobs.initialize(db)
        ssm_government.initialize(db)
        ssm_market.initialize(db)
        ssm_interests.initialize(db)
        ssm_newsroom.initialize(db)
        ssm_editorial.initialize(db)
        ssm_issues.initialize(db)
        ssm_stockpiles.initialize(db)
        ssm_production.initialize(db)
        ssm_properties.initialize(db)
        ssm_hospital.initialize(db)
        ssm_maps.initialize(db)
        ssm_commands.initialize(db)
    limiter = auth.LoginLimiter()
    signup_limiter = auth.LoginLimiter()
    backup_limiter = auth.LoginLimiter()
    showcase = Showcase()
    demo_showcase = Showcase()

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_request(self, code="-", size="-"):
            # Omit query strings containing private names or search terms.
            self.log_message("%s %s %s", self.command, self.path.partition("?")[0], code)

        def send(self, content, content_type, status=200, extra=None, *, catalog_icon=False):
            if isinstance(content, str):
                content = content.encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "private, max-age=86400" if catalog_icon else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox" if catalog_icon else
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                             "style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'self'; img-src 'self' blob:")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(content)

        def js(self, data, status=200, extra=None):
            self.send(json.dumps(data, allow_nan=False), "application/json", status, extra)

        def send_backup(self, path):
            with path.open("rb") as stream:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
                self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
                self.send_header("Cache-Control", "private, no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                shutil.copyfileobj(stream, self.wfile, 1024 * 1024)

        def cookie(self, token):
            age = auth.SESSION_SECONDS if token else 0
            flags = "; Secure" if self.https else ""
            return {"Set-Cookie": f"{self.cookie_name}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}{flags}"}

        def body(self, limit):
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= limit or self.headers.get("Transfer-Encoding"):
                raise ValueError("Missing or oversized request body.")
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("Incomplete request.")
            return body

        def json_body(self, limit=16384):
            if self.headers.get_content_type() != "application/json":
                raise ValueError("JSON required.")
            data = json.loads(self.body(limit))
            if not isinstance(data, dict):
                raise ValueError("Expected an object.")
            return data

        def do_GET(self):
            self.dispatch(False)

        def do_POST(self):
            self.dispatch(True)

        def dispatch(self, post):
            try:
                hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
                if self.headers.get("Host") not in hosts:
                    raise auth.AuthError("Invalid host.")
                url = urlsplit(self.path)
                path = url.path
                params = {k: v if k == "category" else v[0]
                          for k, v in parse_qs(url.query, keep_blank_values=True).items()}
                self.https = self.headers.get("X-Forwarded-Proto") == "https"
                self.cookie_name = "__Host-ssm" if self.https else "ssm_local"
                cookie = SimpleCookie(self.headers.get("Cookie", "")).get(self.cookie_name)
                token = cookie.value if cookie else ""
                # The demo has no connection to live accounts.
                if path == "/demo" or path.startswith("/demo/"):
                    if token.startswith("pending."):
                        raise auth.AuthError("Sign out of your application before exploring the demo.")
                    if post:
                        raise auth.AuthError("The example world is read-only.")
                    if path == "/demo":
                        return self.send(b"", "text/plain", 302, {"Location": "/demo/"})
                    route = path.removeprefix("/demo")
                    if route == "/":
                        return self.send((ROOT / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
                    if route in DASHBOARD_ASSETS:
                        return self.asset(route)
                    if route == "/api/crafting":
                        return self.js(ssm_demo.crafting())
                    if route == "/api/crafting/icon":
                        return self.icon(params.get("id", ""), True)
                    if route not in ("/api/session", "/api/profiles", "/api/entities",
                            "/api/entity-profile", "/api/analytics", "/api/rows", "/api/export",
                            "/api/chart-transactions", "/api/healthcare", "/api/stockpiles", "/api/stockpiles/count",
                            "/api/stockpiles/planning", "/api/picture"):
                        raise auth.AuthError("Unavailable in the example world.")
                    with closing(ssm_demo.open_demo()) as demo:
                        return self.read_api(demo, ssm_demo.USER, route, params, demo_showcase)
                if not post:
                    if path in ("/issues.js", "/issues.css"):
                        return self.asset(path)
                    if path in BRAND_ASSETS:
                        filename, mime = BRAND_ASSETS[path]
                        return self.send((ROOT / "brand" / filename).read_bytes(), mime)
                    if path == "/health":
                        return self.js({"status": "ok", "core": "rust" if native else "python-reference",
                                        "version": ssm_update.VERSION})
                    if path == "/api/version":
                        return self.js({"current": ssm_update.VERSION, "repository": ssm_update.REPOSITORY})
                elif (self.headers.get("Origin") != "http://" + self.headers["Host"] or
                      self.headers.get("X-SSM-Request") != "1"):
                    raise auth.AuthError("Untrusted request.")
                with closing(sqlite3.connect(db_path, timeout=10)) as db:
                    db.row_factory = sqlite3.Row
                    db.execute("PRAGMA foreign_keys=ON")
                    address = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[-1].strip()
                    if post and path == "/api/logout":
                        with db:
                            db.execute("DELETE FROM sessions WHERE digest=?", (auth.digest(token),))
                            db.execute("DELETE FROM applicant_sessions WHERE digest=?", (auth.digest(token),))
                        return self.js({"ok": True}, extra=self.cookie(""))
                    if token.startswith("pending."):
                        draft = registration.applicant(db,token)
                        if draft:
                            if not post and path == "/":
                                return self.send((ROOT / "pending.html").read_bytes(), "text/html; charset=utf-8")
                            if not post and path == "/api/session":
                                return self.js({"user":None,"pending":True,"ready":True})
                            if path == "/api/application":
                                if post:
                                    data = self.json_body(8*1024*1024)
                                    return self.js(registration.save(db,token,data))
                                return self.js(registration.details(draft))
                            if not post and path == "/api/application/portrait":
                                picture = registration.applicant(db,token,picture=True)
                                if not picture or not picture[0]:
                                    raise auth.AuthError("No draft portrait.",404)
                                return self.send(picture[0],"image/png")
                            raise auth.AuthError("Registration pending. Only your main character is available.")
                        if path == "/" and not post:
                            return self.send((ROOT / "login.html").read_bytes(),"text/html; charset=utf-8",
                                             extra=self.cookie(""))
                    if post and path == "/api/register":
                        if auth.current(db,token):
                            raise auth.AuthError("Sign out first.")
                        data = self.json_body()
                        signup_limiter.check(address,str(data.get("username","")).strip().lower()[:64])
                        return self.js({"ok":True},extra=self.cookie(registration.register(db,data)))
                    if post and path == "/api/login":
                        if not auth.ready(db):
                            raise auth.AuthError("Host setup required.", 503)
                        data = self.json_body()
                        new = auth.login(db, data.get("identity"), data.get("password"), limiter, address)
                        return self.js({"ok": True}, extra=self.cookie(new))
                    user = auth.current(db, token)
                    if not post and path == "/":
                        page = "dashboard.html" if user else "login.html"
                        return self.send((ROOT / page).read_bytes(), "text/html; charset=utf-8")
                    if not post and path == "/api/session" and not user:
                        return self.js({"user": None, "ready": auth.ready(db)})
                    if not post and path == "/api/showcase":
                        return self.js(showcase.public(db))
                    if not post and path == "/api/issues":
                        return self.js(ssm_issues.listings(db, latest=params.get("latest") == "1"))
                    if not post and path == "/api/issues/page":
                        return self.send(ssm_issues.image(db, int(params["id"]), int(params["page"])), "image/jpeg")
                    if not post and (path == "/issues" or path.startswith("/issues/")):
                        key = path[8:] if path.startswith("/issues/") else ""
                        if key and not key.isdecimal():
                            raise auth.AuthError("Issue unavailable.", 404)
                        return self.send(ssm_issues.reader(db, int(key) if key else None), "text/html; charset=utf-8")
                    if not user:
                        raise auth.AuthError("Sign in required.", 401)
                    if path == "/api/registrations":
                        if post:
                            return self.js(registration.review(db,token,self.json_body()))
                        return self.js(registration.queue(db,user))
                    if post:
                        return self.write_api(db, user, path, params, token)
                    return self.read_api(db, user, path, params)
            except auth.AuthError as exc:
                self.js({"error": str(exc)}, exc.status)
            except (KeyError, TypeError, OverflowError, CookieError, RecursionError, UnicodeError):
                self.js({"error": "Invalid request."}, 400)
            except (ValueError, zipfile.BadZipFile, csv.Error) as exc:
                self.js({"error": str(exc)}, 400)
            except (sqlite3.Error, RuntimeError):
                self.js({"error": "Unable to process the request."}, 500)

        def asset(self, path):
            mime = "text/javascript" if path.endswith(".js") else "text/css"
            return self.send((ROOT / path[1:]).read_bytes(), mime + "; charset=utf-8")

        def icon(self, key, demo=False):
            data = ssm_demo.crafting_icon(key) if demo else ssm_icons.read(Path(db_path).parent, key)
            if data is None:
                return self.js({"error": "Icon unavailable."}, 404)
            mime = "image/png" if key.endswith(".png") else "image/svg+xml"
            return self.send(data, mime, catalog_icon=True)

        def read_api(self, db, user, path, p, catalog=showcase):
            if path in ("/api/maps", "/api/maps/tile"):
                tile = path.endswith("/tile")
                with db:
                    db.execute("BEGIN")
                    result = (ssm_maps.picture if tile else ssm_maps.read)(db,user,p)
                return self.send(result,"image/webp") if tile else self.js(result)
            if path=="/api/properties/photo":
                with db:
                    db.execute("BEGIN")
                    picture = ssm_properties.read_photo(db,user,int(p["id"]))
                return self.send(picture,"image/webp")
            if path in ("/api/properties", "/api/properties/stockpiles", "/api/properties/stockpiles/count"):
                with db:
                    db.execute("BEGIN")
                    result = (ssm_properties.directory(db,user) if path=="/api/properties" else
                              ssm_properties.inventory(db,user,p,path.endswith("/count")))
                return self.js(result)
            if path == "/api/discord":
                return self.js(ssm_commands.pair_status(db, user["id"]))
            if path in DASHBOARD_ASSETS:
                return self.asset(path)
            if path == "/api/crafting/icon":
                return self.icon(p.get("id", ""))
            if path == "/api/crafting":
                try:
                    data = Path(db_path).with_name(ssm_crafting.FILENAME).read_bytes()
                except FileNotFoundError:
                    return self.js(None)
                except OSError:
                    return self.js({"error": "Unable to read the crafting catalog."}, 503)
                return self.send(ssm_interests.catalog(db, data), "application/json")
            if path == "/api/jobs":
                return self.js(ssm_jobs.read(db, user["id"], p.get("id")))
            if path == "/api/market":
                return self.js(ssm_market.read(db, user, p))
            if path == "/api/government":
                with db:
                    db.execute("BEGIN")
                    result = ssm_government.read(db, user, p)
                return self.js(result)
            if path == "/api/profiles":
                if p.get("view") == "skills":
                    return self.js(profiles.skill_roster(db, user))
                details = profiles.details(db, user)
                if catalog is demo_showcase:
                    for item in details["businesses"]:
                        item.update(edit=False, editLogo=False)
                return self.js({**details, "directory": catalog.directory(db)})
            if path == "/api/entity-profile":
                return self.js(catalog.profile(db, p["entity"], p["kind"]))
            if path == "/api/picture":
                return self.send(profiles.read_picture(db, user, p), "image/png")
            if path == "/api/session":
                targets = [{"entity": name, "kind": kind} for (name, kind), caps
                           in auth.permissions(db, user).items() if "reports.post" in caps]
                result = {"user":user, "postTargets":targets}
                if catalog is not demo_showcase and user["role"] in registration.RANKS:
                    result["registrationCount"] = db.execute("SELECT count(*) FROM registrations").fetchone()[0]
                return self.js(result)
            if path == "/api/entities":
                rights = auth.permissions(db, user)
                return self.js([item for item in entities(db) if user["role"] == "host" or
                                "reports.view" in rights.get((item["entity"], item["entity_kind"]), set())])
            if path == "/api/projects":
                with db:
                    db.execute("BEGIN")
                    result = ssm_projects.read(db, user, p)
                return self.js(result)
            if path in ("/api/stockpiles", "/api/stockpiles/count", "/api/stockpiles/planning", "/api/production"):
                with db:
                    db.execute("BEGIN")
                    reader = {"/api/production": ssm_production.read,
                              "/api/stockpiles/count": ssm_branches.count,
                              "/api/stockpiles/planning": ssm_stockpiles.planning}.get(path, ssm_stockpiles.summary)
                    result = reader(db, user, p)
                return self.js(result)
            if path == "/api/hospital-stock":
                with db:
                    db.execute("BEGIN")
                    result = ssm_hospital.handle(db, user, p)
                return self.js(result)
            if path == "/api/healthcare":
                with db:
                    db.execute("BEGIN")
                    data = ssm_healthcare.summary(db, user, p["entity"], p["kind"],
                        int(p["start"]) if p.get("start") else None,
                        int(p["end"]) if p.get("end") else None)
                return self.js(data)
            if path in ("/api/chart-transactions", "/api/analytics", "/api/rows", "/api/export"):
                # Resolve report and field permissions in the same snapshot as the data.
                with db:
                    db.execute("BEGIN")
                    name, kind, parties = auth.report_access(db, user, p["entity"], p["kind"])
                    start = int(p["start"]) if p.get("start") else None
                    end = int(p["end"]) if p.get("end") else None
                    if path == "/api/chart-transactions":
                        result = chart_transactions(db, name, kind, int(p["day"]), p["metric"],
                                                    int(p.get("offset", 0)), parties=parties,
                                                    categories=p.get("category", ()))
                    elif path == "/api/analytics":
                        result = stats(db, name, kind, start, end, parties=parties)
                    else:
                        table = p["table"]
                        result = browse(db, name, kind, table, start, end, p.get("q", ""),
                                        1000000 if path == "/api/export" else int(p.get("limit", 200)),
                                        int(p.get("offset", 0)), parties=parties,
                                        categories=p.get("category", ()))
                if path != "/api/export":
                    return self.js(result)
                buf = io.StringIO()
                writer = csv.DictWriter(buf, fieldnames=[c for c, _ in history_columns(table, parties)])
                writer.writeheader()
                writer.writerows(result)
                return self.send(buf.getvalue(), "text/csv; charset=utf-8",
                                 extra={"Content-Disposition": f'attachment; filename="{table}.csv"'})
            auth.host_only(user)
            if path == "/api/admin/map-settings":
                return self.js(ssm_maps.upload_settings(db))
            if path == "/api/admin/issues":
                return self.js(ssm_issues.listings(db, admin=True))
            if path == "/api/admin/issues/page":
                return self.send(ssm_issues.image(db, int(p["id"]), int(p["page"]), admin=True), "image/jpeg")
            if path == "/api/admin/issues/preview":
                return self.send(ssm_issues.reader(db, int(p["id"]), admin=True), "text/html; charset=utf-8")
            if path == "/api/admin/editorial":
                if p.get("story"):
                    return self.js(ssm_editorial.read_story(db, int(p["story"]), p.get("history") == "1"))
                return self.js(ssm_editorial.desk(db, int(p.get("offset", 0))))
            if path == "/api/admin/editorial/proof":
                return self.js(ssm_editorial.proof(db))
            if path == "/api/admin/newsroom":
                archive = p.get("archive") == "1"
                result = ssm_newsroom.inbox(db, archive, int(p.get("before", 2**63-1)))
                result["ideas"] = [] if archive or p.get("before") else ssm_pitches.ideas(db)
                return self.js(result)
            if path == "/api/admin/newsroom/page":
                page = db.execute("SELECT picture FROM newsroom_pages WHERE id=?", (int(p["id"]),)).fetchone()
                if not page:
                    return self.js({"error": "Page unavailable."}, 404)
                return self.send(page[0], "image/jpeg")
            if path == "/api/admin/backups":
                return self.js(ssm_backup.listing(db))
            if path == "/api/admin/images":
                return self.js(profiles.review_queue(db))
            if path == "/api/admin/image":
                record = profiles.pending_image(db,int(p["id"]))
                mime = "image/webp" if record["kind"] in ("lot","building") else "image/png"
                return self.send(record["picture"],mime)
            if path == "/api/admin/showcase":
                return self.js(showcase.settings(db))
            if path == "/api/admin/owners":
                return self.js(profiles.owners(db))
            if path == "/api/admin":
                return self.js(auth.admin_data(db))
            if path == "/api/update":
                return self.js(ssm_update.check())
            if path == "/api/deployment":
                return self.js(ssm_deploy.check(db))
            if path == "/api/deployment/status":
                return self.js(ssm_deploy.status(db))
            if path in ("/download/install.sh", "/download/install.bat"):
                filename = path.rsplit("/", 1)[-1]
                return self.send((ROOT / filename).read_bytes(), "application/octet-stream",
                                 extra={"Content-Disposition": f'attachment; filename="{filename}"'})
            self.js({"error": "Not found"}, 404)

        def write_api(self, db, user, path, p, token):
            if path in ("/api/maps", "/api/maps/tile", "/api/admin/map-settings"):
                auth.host_only(user)
                image = None
                if path.endswith("/tile"):
                    limit = ssm_maps.upload_settings(db)["uploadMiB"] * 1024 * 1024
                    raw = self.body(limit)
                    image = profiles.screenshot(raw,tile=True,max_bytes=limit)
                else:
                    # Up to 300 pins with notes, profile links and Unicode labels.
                    p = self.json_body(2*1024*1024 if path=="/api/maps" else 16384)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db,token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.",401)
                    if path == "/api/admin/map-settings":
                        result = ssm_maps.set_upload_limit(db,fresh,p)
                    else:
                        if image and len(raw) > ssm_maps.upload_settings(db)["uploadMiB"] * 1024 * 1024:
                            raise ValueError("Map limit changed. Reload the map and try again.")
                        result = ssm_maps.change(db,fresh,p,image)
                return self.js(result)
            if path=="/api/properties/photo":
                key,action = int(p["id"]),p["action"]
                ssm_properties.access(db,user,key,True)
                picture = (profiles.screenshot(self.body(profiles.MAX_SCREENSHOT))[0]
                           if action=="submit" else None)
                if action!="submit":
                    self.json_body()
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db,token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.",401)
                    result = ssm_properties.change_photo(db,fresh,key,action,picture)
                return self.js(result)
            if path in ("/api/properties", "/api/properties/stockpiles"):
                change = ssm_properties.save if path=="/api/properties" else ssm_properties.change_inventory
                data = self.json_body(16*1024*1024 if path.endswith("/stockpiles") else 128*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.",401)
                    result = change(db,fresh,data)
                return self.js(result)
            if path == "/api/properties/stockpiles/scan":
                key = int(p["property"])
                mode = p.get("mode","container")
                if mode not in ("inventory","container"):
                    raise ValueError("Choose a storage screenshot.")
                ssm_properties.access(db,user,key,True)
                data = self.body(8*1024*1024)
                fresh = auth.current(db,token)
                if not fresh:
                    raise auth.AuthError("Sign in required.",401)
                ssm_properties.access(db,fresh,key,True)
                return self.js(ssm_stock_scan.scan(data,Path(db_path).parent,mode))
            if path == "/api/stockpiles/scan":
                ssm_branches.access(db, user, p, True)
                data = self.body(8*1024*1024)
                fresh = auth.current(db, token)
                if not fresh:
                    raise auth.AuthError("Sign in required.", 401)
                ssm_branches.access(db, fresh, p, True)
                return self.js(ssm_stock_scan.scan(data, Path(db_path).parent, p.get("mode","container")))
            if path == "/api/market":
                name, _ = auth.require(db, user, "society.market", p["entity"], "society")
                parsed = ssm_market.parse(self.body(8*1024*1024), name)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = ssm_market.store(db, fresh, name, parsed)
                return self.js(result)
            if path in ("/api/government", "/api/government/finance"):
                upload = path.endswith("/finance")
                if upload:
                    scope = ssm_government.access(db, user, p)
                    ssm_government.finance_access(db, user, scope, int(p["department"]))
                    data = ssm_government.parse(self.body(20*1024*1024), p["filename"])
                else:
                    data = self.json_body(64*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = (ssm_government.store(db, fresh, p, data) if upload else
                              ssm_government.change(db, fresh, data))
                return self.js(result)
            if path == "/api/jobs":
                data = self.json_body(2*1024*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = ssm_jobs.change(db, fresh["id"], data)
                return self.js(result)
            if path == "/api/production":
                data = self.json_body(512*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = ssm_production.change(db, fresh, data)
                return self.js(result)
            if path == "/api/projects":
                data = self.json_body(512*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = ssm_projects.change(db, fresh, data)
                return self.js(result)
            if path in ("/api/hospital-stock", "/api/stockpiles/csv"):
                data = self.json_body(4*1024*1024 if path.endswith("/csv") else 512*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    if path == "/api/hospital-stock":
                        result = ssm_hospital.handle(db, fresh, data, write=True)
                    else:
                        result = ssm_branches.preview_csv(db, fresh, data)
                return self.js(result)
            if path == "/api/stockpiles":
                # Drafts may contain up to 100 bounded JPEG review previews.
                data = self.json_body(16*1024*1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = ssm_stockpiles.change(db, fresh, data)
                return self.js(result)
            if path == "/api/discord":
                data = self.json_body()
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    result = ssm_commands.pair(db, fresh["id"], data.get("action"))
                return self.js(result)
            if path == "/api/scan":
                return self.js(ssm_scan.scan(p["kind"], self.body(8 * 1024 * 1024)))
            if path == "/api/cultivators":
                return self.js(profiles.edit_cultivator(db, user["id"], self.json_body()))
            if path == "/api/business/society":
                return self.js(profiles.assign_society(db, user, self.json_body()))
            if path == "/api/seedlings":
                return self.js(profiles.save(db, user["id"], self.json_body(8 * 1024 * 1024)))
            if path == "/api/seedlings/delete":
                return self.js(profiles.delete(db, user["id"], self.json_body()["id"]))
            if path in ("/api/picture", "/api/picture/remove"):
                data = None if path.endswith("/remove") else self.body(profiles.MAX_IMAGE)
                fresh = auth.current(db, token)
                if not fresh:
                    raise auth.AuthError("Sign in required.", 401)
                return self.js(profiles.write_picture(db, fresh, p, data))
            if path == "/api/import":
                name, kind = auth.require(db, user, "reports.post", p["entity"], p["kind"])
                data = self.body(20 * 1024 * 1024)
                # Recheck after receiving the upload, serializing against grant revocation.
                db.execute("BEGIN IMMEDIATE")
                fresh = auth.current(db, token)
                if not fresh:
                    raise auth.AuthError("Sign in required.", 401)
                auth.require(db, fresh, "reports.post", name, kind)
                result = import_zip(db, data, p["filename"], name, kind,
                                    int(p["end_day"]) if p.get("end_day") else None)
                if "reports.view" not in auth.permissions(db, fresh).get((name, kind), set()) and fresh["role"] != "host":
                    return self.js({"status": "accepted"})
                return self.js(result)
            if path == "/api/password":
                auth.change_password(db, user, self.json_body())
                return self.js({"ok": True}, extra=self.cookie(""))
            auth.host_only(user)
            if path == "/api/admin/interests/scan":
                return self.js(ssm_interests.scan(self.body(8 * 1024 * 1024), p.get("mode", "auto")))
            if path == "/api/admin/interests":
                data = self.json_body(512 * 1024)
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    auth.host_only(fresh)
                    result = ssm_interests.save(db, data, Path(db_path).with_name(ssm_crafting.FILENAME))
                return self.js(result)
            if path in ("/api/admin/editorial", "/api/admin/issues", "/api/admin/issues/upload"):
                upload = path == "/api/admin/issues/upload"
                data = ssm_issues.prepare(self.body(ssm_issues.LIMIT + 4096)) if upload else self.json_body()
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    auth.host_only(fresh)
                    if upload:
                        result = ssm_issues.save(db, data)
                    elif path == "/api/admin/issues":
                        result = ssm_issues.change(db, data)
                    else:
                        result = ssm_editorial.update(db, data)
                return self.js(result)
            if path == "/api/admin/newsroom":
                data = self.json_body()
                if type(data["archive"]) is not bool:
                    raise ValueError("Invalid archive state.")
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    fresh = auth.current(db, token)
                    if not fresh:
                        raise auth.AuthError("Sign in required.", 401)
                    auth.host_only(fresh)
                    db.execute("UPDATE newsroom SET archived=? WHERE id=?", (data["archive"], int(data["id"])))
                return self.js({"ok": True})
            if path in ("/api/admin/backups", "/api/admin/backups/download"):
                data = self.json_body()
                fresh = auth.current(db, token)
                if not fresh:
                    raise auth.AuthError("Sign in required.", 401)
                auth.host_only(fresh)
                if path.endswith("/download"):
                    return self.send_backup(ssm_backup.download(db, token, data, backup_limiter))
                return self.js(ssm_backup.create(db))
            if path == "/api/admin/images":
                return self.js(profiles.review(db, self.json_body(), token))
            if path == "/api/admin/delete/preview":
                with db:
                    db.execute("BEGIN")
                    return self.js(ssm_delete.preview(db, self.json_body()))
            if path == "/api/admin/delete":
                return self.js(ssm_delete.remove(db, self.json_body(), token))
            if path == "/api/deployment":
                return self.js(ssm_deploy.enqueue(db, self.json_body()["target"]), 202)
            if path == "/api/admin/showcase":
                return self.js(showcase.save(db, self.json_body()))
            if path == "/api/admin/owners":
                return self.js(profiles.set_owner(db, self.json_body()))
            if path == "/api/admin/accounts":
                return self.js({"id": auth.save_account(db, self.json_body())})
            if path == "/api/admin/rules":
                auth.save_rules(db, self.json_body())
                return self.js({"ok": True})
            self.js({"error": "Not found"}, 404)

    return ThreadingHTTPServer((host, port), Handler)


def serve(db_path, port=28467, host="127.0.0.1"):
    with make_server(db_path, port, host) as server:
        print(f"SSM: http://127.0.0.1:{port}", flush=True)
        server.serve_forever()
