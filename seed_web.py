"""Local-only HTTP interface for the SEED engine."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
import csv, io, json, sqlite3, zipfile
from pathlib import Path
from seed_analytics import connect, entities, import_zip, stats, browse
from seed_native import native_path
import ssm_update

def serve(db_path,port=8765,host="127.0.0.1"):
    native=native_path()
    if native:
        import subprocess
        subprocess.run([native,"--version"],check=True,timeout=10)
    if db_path==":memory:": raise ValueError("Web app requires a persistent database file")
    with connect(db_path):pass
    class Handler(BaseHTTPRequestHandler):
        def send(self,content,content_type,status=200,extra=None):
            if isinstance(content,str):content=content.encode()
            self.send_response(status);self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(content)));self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'")
            if extra:
                for k,v in extra.items():self.send_header(k,v)
            self.end_headers();self.wfile.write(content)
        def js(self,data,status=200):self.send(json.dumps(data,allow_nan=False),"application/json",status)
        def params(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{port}",f"localhost:{port}"}:raise ValueError("Local host required")
            u=urlparse(self.path)
            return u.path,{k:v[0] for k,v in parse_qs(u.query,keep_blank_values=True).items()}
        def args(self,p):
            return (p["entity"],p["kind"],int(p["start"]) if p.get("start") else None,int(p["end"]) if p.get("end") else None)
        def do_GET(self):
            try:
                path,p=self.params()
                if path=="/health":return self.js({"status":"ok","core":"rust" if native else "python-reference","version":ssm_update.VERSION})
                if path=="/api/version":return self.js({"current":ssm_update.VERSION,"repository":ssm_update.REPOSITORY})
                if path=="/api/update":return self.js(ssm_update.check())
                if path in ("/download/install.sh","/download/install.bat"):
                    filename=path.rsplit("/",1)[-1]
                    return self.send(Path(__file__).with_name(filename).read_bytes(),"application/octet-stream",extra={"Content-Disposition":f'attachment; filename="{filename}"'})
                if path=="/":return self.send(Path(__file__).with_name("dashboard.html").read_bytes(),"text/html; charset=utf-8")
                with connect(db_path) as db:
                    if path=="/api/entities":return self.js(entities(db))
                    if path=="/api/analytics":return self.js(stats(db,*self.args(p)))
                    if path in ("/api/rows","/api/export"):
                        e,k,a,b=self.args(p); table=p["table"]
                        rows=browse(db,e,k,table,a,b,p.get("q",""),1000000 if path.endswith("export") else int(p.get("limit",200)),0 if path.endswith("export") else int(p.get("offset",0)))
                        if path.endswith("rows"):return self.js(rows)
                        from seed_analytics import cols
                        buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=[c for c,_ in cols(table)]);w.writeheader();w.writerows(rows)
                        return self.send(buf.getvalue(),"text/csv; charset=utf-8",extra={"Content-Disposition":f'attachment; filename="{table}.csv"'})
                self.js({"error":"Not found"},404)
            except (ValueError,KeyError,sqlite3.Error,RuntimeError) as exc:self.js({"error":str(exc)},400)
        def do_POST(self):
            try:
                path,p=self.params()
                if path!="/api/import":return self.js({"error":"Not found"},404)
                if self.headers.get("Origin") not in {f"http://127.0.0.1:{port}",f"http://localhost:{port}"}:raise ValueError("Untrusted origin")
                size=int(self.headers.get("Content-Length","0"))
                if size<=0 or size>20*1024*1024:raise ValueError("ZIP size must be 1–20 MiB")
                with connect(db_path) as db:
                    r=import_zip(db,self.rfile.read(size),p["filename"],p["entity"],p["kind"],int(p["end_day"]) if p.get("end_day") else None)
                self.js(r)
            except (ValueError,KeyError,sqlite3.Error,zipfile.BadZipFile,RuntimeError,OverflowError) as exc:self.js({"error":str(exc)},400)
    server=ThreadingHTTPServer((host,port),Handler)
    print(f"SSM: http://127.0.0.1:{port} (local only)",flush=True)
    server.serve_forever()
