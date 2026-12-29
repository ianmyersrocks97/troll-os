"""HIVE-181–200 build and test web deliverables on the device.

Only our temporary servers are contacted. Client strings never become HTTP
targets, deployment destinations, dynamic script, credentials or host paths.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
import secrets
import socket
import sqlite3
from threading import Thread
import time
from zipfile import ZipFile

from .core import Blocked
from .execution import cancelled, stopped
from .development import _archive
from .productivity_base import (entries, integer, key, load, read, records, report, require, source,
                                text, tools, write)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_UNIX_HTTP = os.name == "posix" and hasattr(socket, "AF_UNIX") and hasattr(socket, "socketpair")
SPECS = {
    181: ("create a static website|build a web page", "Generates an offline reading page from a title, introduction and cards."),
    182: ("make a responsive layout|design a responsive page", "Responsive CSS grid with supplied text. A human can check the exported layout on target devices."),
    183: ("preview a local site|host a local page", "One local HTTP check of the selected HTML, over a private socket pair on Unix or loopback on Windows. Nothing stays hosted."),
    184: ("test an HTTP request|check an endpoint contract", "Tests only a local one-request JSON service. No credentials, URLs or outgoing calls accepted."),
    185: ("make a browser app|build a checklist app", "An interactive task checklist with reset and an accessible progress counter. No remote storage."),
    186: ("build a local API|make a database API", "SQLite task service with local ASGI transaction and validation tests. Deployment is separate."),
    187: ("check session authorization|test sign in policy", "Local PyJWT verification of test sessions, expiry and access levels with an ephemeral key. No account management."),
    188: ("create an offline web app|build a PWA", "Generates an installable web folder and versioned offline cache. Hosting and on-device installation remain separate."),
    189: ("check a container configuration|run a container", "Trollie cannot start containers without an approved isolated runtime and an image pinned by digest. For a local request test, say 'Demo of tool 184'."),
    190: ("prepare a reverse proxy|check a TLS route", "Local Caddy configuration for a .test name with an internal issuer. No certificates installed or proxy started."),
    191: ("stage a static site|prepare a website release", "A local, versioned staging archive and rollback copy. No external deployment."),
    192: ("prepare DNS records|check DNS records", "Generate a test-zone file and check names and TTL. No account or zone changes."),
    193: ("measure local web latency|check local request timings", "One to eight paced HTTP requests to a private socket pair on Unix or a temporary loopback server on Windows."),
    194: ("monitor local service health|check uptime", "Compute uptime and alert transitions over selected observations. No background process."),
    195: ("build a reusable component|make a disclosure component", "Native accessible disclosure widget with HTML snippet and working page."),
    196: ("repair a JSON integration|map API fields", "Map a supplied response to an expected field contract. No live counterpart is contacted."),
    197: ("make a page accessible|improve reading order", "Rebuild a selected static article with heading order and a skip link. Scripts, forms, links and images require separate review."),
    198: ("prepare a CI pipeline|build a static release check", "Local, portable CI check for a generated static site with required text assertions. No CI credentials or publication."),
    199: ("build a sandbox store|test a shop checkout", "An in-process practice cart and inventory ledger. No real payment or customer information."),
    200: ("test service rollback|rehearse a service release", "Switch isolated local component sets with transaction rollback on a failed health check. No operational cluster access."),
}


def _hash(value):
    return sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def _field(value, length=512):
    return escape(text(value, length))


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.labels = []
        self.closed = []
        self.content = []
        self.current = None
        self.unclassified_text = False

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag in ("h1", "h2", "h3", "h4", "p", "title"):
            if self.current:
                self.unclassified_text = True
            self.current = tag
            self.content = []

    def handle_data(self, data):
        if self.current:
            self.content.append(data)
        elif data.strip():
            self.unclassified_text = True

    def handle_endtag(self, tag):
        self.closed.append(tag)
        if tag == self.current:
            label = "".join(self.content).strip()
            if label:
                self.labels.append((tag, label))
            self.current = None


def _page_info(page):
    reader = _Reader()
    reader.feed(page)
    reader.close()
    return reader


_CSS = """
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#173f39;--accent:#985333;--paper:#faf8f1}
body{margin:0;background:var(--paper);color:var(--ink);font:1.13rem/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main,header{width:min(95%,66rem);margin:auto;padding:1.3rem}
header{display:flex;justify-content:space-between;border-bottom:1px solid #b6c8be;font-size:.84rem;letter-spacing:.06em}
h1{font:normal clamp(2.8rem,8vw,6.8rem)/1.04 Georgia,serif;letter-spacing:-.046em;margin:1em 0 .4em}
h2{margin:.35em 0;font:normal 1.7rem/1.2 Georgia,serif}
.lede{max-width:62ch;font-size:clamp(1.1rem,2.1vw,1.4rem);margin-bottom:2.5rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:1rem}
article,details,label{display:block;padding:1.3rem;border-top:3px solid var(--accent);background:#f0eee5}
label,summary{cursor:pointer}
label:has(:checked){background:#d9ebdd;text-decoration:line-through}
label{margin:.44em 0} input{width:1.4em;height:1.4em;accent-color:var(--ink)}
button{border:none;padding:.7em 1.2em;background:var(--ink);color:white;font:inherit;cursor:pointer}
a{color:inherit}button:focus-visible,a:focus-visible,summary:focus-visible,input:focus-visible{outline:3px solid var(--accent);outline-offset:4px}
small{color:var(--accent);font-weight:bold}output{display:inline-block;margin:1.2rem 1em}
@media(max-width:460px){main,header{padding:.7em} h1{margin-top:.7em} .grid{grid-template-columns:1fr}}
"""
_SCRIPT = """const form=document.querySelector('form')
const boxes=Array.from(form.querySelectorAll('input'))
function refresh(){form.querySelector('output').value=boxes.filter(b=>b.checked).length+' of '+boxes.length+' complete'}
form.addEventListener('change',refresh)
form.addEventListener('reset',()=>queueMicrotask(refresh))
refresh()
"""


def _page(n, d, root):
    if n == 197:
        original = _page_info(read(root, d["source"]))
        require(set(original.tags) <= {"html","head","meta","title","body","p","h1","h2","h3","h4","strong","em","main","article","div","span","section"})
        # Remove only the first heading by position. Repeated headings and
        # identical paragraphs may be intentional and stay in reading order.
        labels = [(k, value) for k, value in original.labels if k != "title"]
        require(not original.unclassified_text and original.current is None and labels
                and labels[0][0].startswith("h") and any(k == "p" for k, _ in labels),
                "Use a heading followed by paragraphs and section headings. Put all body text inside those elements.")
        title = _field(labels[0][1], 140)
        content = "".join(("<p>" + _field(value, 4000) + "</p>") if k == "p"
                          else ("<h2>" + _field(value) + "</h2>") for k, value in labels[1:])
        lead = ""
    else:
        content = ""
        title = _field(d["title"], 140)
        lead = '<p class="lede">' + _field(d["intro"], 1400) + '</p>'
    markup, head, script = [], "", ""
    if n in (185, 188):
        for item in entries(d["items"], 40):
            markup.append('<label><input type="checkbox"> '+_field(item, 180)+'</label>')
        content = '<form>' + "".join(markup) + '<button type="reset">Reset</button><output aria-live="polite"></output></form>'
        script = _SCRIPT
        if n == 188:
            head = '<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#173f39">'
            script += """if('serviceWorker' in navigator && location.protocol!=='file:'){
  navigator.serviceWorker.register('./worker.js',{scope:'./'}).catch(()=>{})
}
"""
    elif n == 195:
        content = '<details><summary>'+_field(d["summary"])+'</summary><p>'+_field(d["answer"])+'</p></details>'
    elif n != 197:
        for i, item in enumerate(records(d["cards"], "title text", 36), 1):
            markup.append(f'<article><small>{i:02}</small><h2>'+_field(item["title"],120)+'</h2><p>'+_field(item["text"],900)+'</p></article>')
        content = '<div class="grid">'+"".join(markup)+'</div>'
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
            + '<meta name="viewport" content="width=device-width,initial-scale=1">'+head+
            '<style>'+_CSS+'</style></head><body><header><strong>HIVE</strong><a href="#content">Skip to content</a></header>'
            +f'<main id="content" tabindex="-1"><h1>{title}</h1>{lead}{content}</main>'
            + ('<script>'+script+'</script>' if script else '') + '</body></html>')
    return page, content


def _pwa(page, title):
    from PIL import Image, ImageDraw
    from io import BytesIO
    output = {"index.html": page}
    icons = []
    for size in (192, 512):
        icon = Image.new("RGB", (size,size), "#173f39")
        draw = ImageDraw.Draw(icon)
        for x in (32, 68):
            draw.line((size*x//100, size//4, size*x//100, 3*size//4), fill="#faf8f1", width=size//10)
        draw.line((size*32//100,size//2,size*68//100,size//2), fill="#faf8f1", width=size//10)
        b = BytesIO()
        icon.save(b, format="PNG")
        filename = f"app-{size}.png"
        icons.append(dict(src=filename, type="image/png", sizes=f"{size}x{size}"))
        output[filename] = b.getvalue()
    manifest = dict(name=title, short_name=title[:12], display="standalone", start_url="./index.html", scope="./",
                    theme_color="#173f39", background_color="#faf8f1", icons=icons)
    output["manifest.webmanifest"] = json.dumps(manifest)
    files = ["./"+name for name in output]
    version = _hash("".join(_hash(v) for v in output.values()))[:20]
    output["worker.js"] = f"""const prefix='hive-checklist-'+self.registration.scope+'-'
const cacheId=prefix+'{version}'
const assets={json.dumps(files)}
""" + """self.addEventListener('install',event=>{
  event.waitUntil(caches.open(cacheId).then(cache=>cache.addAll(assets)).then(()=>self.skipWaiting()))
})
self.addEventListener('activate',event=>{
  event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith(prefix)&&k!==cacheId)
    .map(k=>caches.delete(k)))).then(()=>self.clients.claim()))
})
self.addEventListener('fetch',event=>{
  if(event.request.method!=='GET')return
  const url=event.request.url
  const key=url===self.registration.scope?'./index.html':assets.find(p=>new URL(p,self.registration.scope).href===url)
  if(key)event.respondWith(caches.open(cacheId).then(c=>c.match(key)).then(r=>r||fetch(event.request)))
})
"""
    return _archive(output)


def _ci(page, expected):
    terms = [text(item,100) for item in entries(expected,12)]
    require(all(escape(term) in page for term in terms))
    checker = """import hashlib, json, sys
from pathlib import Path
from html import escape
base=Path(__file__).resolve().parent
spec=json.loads((base/'checks.json').read_text(encoding='utf-8'))
page=(base/'index.html').read_bytes()
if hashlib.sha256(page).hexdigest()!=spec['sha256'] or any(escape(s) not in page.decode('utf-8') for s in spec['terms']):
    sys.exit('Build refused: content or hash changed')
print('Content and digest verified')
"""
    return _archive({"index.html":page, "verify.py":checker, "checks.json":json.dumps(dict(terms=terms, sha256=_hash(page))),
                     "README.txt":"Run python verify.py before promotion. A changed hash or missing heading blocks the build.\n"})


@contextmanager
def _temporary_site(content, mime):
    secret = "/" + secrets.token_urlsafe(24)
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(1)
            super().setup()

        def do_GET(self):
            allowed = self.path == secret and self.client_address[0] in ("127.0.0.1", "socketpair")
            body = content if allowed else b""
            self.send_response(200 if allowed else 404)
            self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    def request(conn, transport):
        stopped(cancelled)
        with closing(conn):
            conn.request("GET", secret)
            response = conn.getresponse()
            raw = response.read(len(content) + 1)
            require(response.status == 200 and raw == content and response.getheader("Content-Type") == mime)
            return dict(status=response.status, digest=_hash(raw), length=len(raw), bind=transport)

    if _UNIX_HTTP:
        # The standalone service only permits AF_UNIX. An unnamed peer runs
        # the same HTTP handler, with no port, filesystem or network address.
        def check_local():
            try:
                left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
            except OSError:
                raise Blocked("The OS did not grant a private local socket pair.") from None

            def serve_once():
                with right:
                    try:
                        Handler(right, ("socketpair", 0), None)
                    except OSError:
                        pass  # the other endpoint closed or timed out
            with left, right:
                left.settimeout(3)
                conn = HTTPConnection("localhost", timeout=3)
                conn.sock = left
                thread = Thread(target=serve_once, daemon=True)
                thread.start()
                try:
                    return request(conn, "AF_UNIX")
                finally:
                    left.close()
                    thread.join(timeout=2)
                    require(not thread.is_alive(), "The private HTTP service did not stop.")
        yield check_local
        return

    try:
        server = HTTPServer(("127.0.0.1", 0), Handler)
    except OSError:
        raise Blocked("The current OS service policy does not grant a temporary loopback socket.") from None
    with server:
        thread = Thread(target=server.serve_forever, args=(.04,), daemon=True)
        thread.start()
        try:
            def check():
                return request(HTTPConnection("127.0.0.1", server.server_port, timeout=3), "127.0.0.1")
            yield check
        finally:
            server.shutdown()
            thread.join(timeout=2)


def _web_probe(n, d, root):
    require(not any(field in d for field in ("url","host","headers","secret","password","token","port","path")))
    if n == 184:
        document = {key(k): text(v,96) for k,v in d["fields"].items()}
        require(1 <= len(document) <= 12)
        data = json.dumps(document).encode()
        mime = "application/json"
    else:
        data = source(root, d["source"], (".html",), maximum=512000).read_bytes()
        mime = "text/html"
    trials = integer(d["requests"],1,8) if n == 193 else 1
    times = []
    with _temporary_site(data, mime) as check:
        for i in range(trials):
            stopped(cancelled)
            if i:
                time.sleep(.15)
            start = time.perf_counter_ns()
            result = check()
            times.append((time.perf_counter_ns()-start)/1e6)
    result.update(latencies_ms=times, attempts=trials, errors=0, closed=True)
    if n == 184:
        result.update(fields=sorted(document))
    return result


def _local_api(d):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        db.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY, title TEXT UNIQUE NOT NULL)")
        @api.post("/tasks")
        def add(payload: dict):
            from fastapi import HTTPException
            try:
                values = [text(v, 120) for v in entries(payload.get("titles"),20)]
            except ValueError:
                raise HTTPException(422, "Use titles.") from None
            try:
                with db:
                    db.executemany("INSERT INTO tasks(title) VALUES(?)", ((v,) for v in values))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Duplicate task.") from None
            return {"added":len(values)}

        @api.get("/tasks")
        def read_tasks():
            return {"titles":[row[0] for row in db.execute("SELECT title FROM tasks ORDER BY id")]}

        values = [text(v, 120) for v in entries(d["titles"],20)]
        require(len(set(values)) == len(values))
        with TestClient(api) as client:
            created = client.post("/tasks", json=dict(titles=values))
            require(created.status_code == 200 and created.json()["added"] == len(values))
            other = "rollback-" + secrets.token_hex(6)
            conflict = client.post("/tasks", json=dict(titles=[other,values[0]]))
            require(conflict.status_code == 409)
            saved = client.get("/tasks").json()["titles"]
            require(saved == values)
            return {"created":len(values), "read":saved, "contract":api.openapi(), "conflict":409, "atomic":True}


def _session_check(d):
    import jwt
    secret = secrets.token_bytes(32)
    audience = "hive-local-test"
    def permitted(role, expiry):
        now = int(time.time())
        value = jwt.encode(dict(sub="example", aud=audience, role=role, iat=now-120, exp=now+expiry), secret, algorithm="HS256")
        try:
            claims = jwt.decode(value, secret, algorithms=["HS256"], audience=audience,
                                options={"require":["sub","iat","exp","aud"]})
        except jwt.InvalidTokenError:
            return False
        return claims["role"] == d["required"]
    required = key(d["required"])
    visitor = key(d["visitor"])
    require(required != visitor)
    results = {"member": permitted(required,300), "visitor":permitted(visitor,300), "expired":permitted(required,-60)}
    require(results == {"member":True, "visitor":False, "expired":False})
    return results


def _name(value):
    name = text(value, 90).lower()
    require(name.endswith(".test") and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?", part)
                                          for part in name.split(".")), "Choose a local name ending in .test.")
    return name


def _health(d):
    samples = [integer(s,100,599) for s in entries(d["statuses"], 512)]
    threshold = integer(d["alert_after"],1,32)
    failures, up, events = 0, 0, []
    for i,s in enumerate(samples):
        if 200 <= s < 400:
            up += 1
            if failures >= threshold:
                events.append({"index":i,"kind":"recovered"})
            failures = 0
        else:
            failures += 1
            if failures == threshold:
                events.append({"index":i,"kind":"outage"})
    return {"checks":len(samples), "fraction_up":up/len(samples), "events":events, "alert":failures>=threshold}


def _cart(d):
    total = integer(d["stock"],1,1000)
    quantity = integer(d["quantity"],1,total)
    price = integer(d["cents"],1,1000000)
    description = text(d["title"], 100)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE item(name TEXT, available INTEGER CHECK (available >= 0))")
        db.execute("CREATE TABLE receipt(id TEXT PRIMARY KEY, total INTEGER)")
        db.execute("INSERT INTO item VALUES(?,?)",(description,total))
        db.commit()
        def place(order_id, count, member):
            if not member:
                return 403
            try:
                with db:
                    db.execute("UPDATE item SET available=available-?", (count,))
                    db.execute("INSERT INTO receipt VALUES(?,?)",(order_id,price*count))
            except sqlite3.IntegrityError:
                return 409
            return 201
        statuses = [place("guest",quantity,False), place("sandbox",quantity,True), place("sandbox",quantity,True),
                    place("oversell",total,True)]
        balance = db.execute("SELECT available FROM item").fetchone()[0]
        receipts = db.execute("SELECT count(*),sum(total) FROM receipt").fetchone()
        require(receipts == (1, price*quantity) and balance == total-quantity)
        return dict(sandbox=True, item=description, remaining=balance, total_cents=receipts[1],
                    live_payments=0, statuses=statuses)


def _deploy(d):
    stages = records(d["services"],"name current next healthy",16,unique="name")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE active(name TEXT PRIMARY KEY, version TEXT)")
        db.executemany("INSERT INTO active VALUES (?,?)", [(key(s["name"]),key(s["current"])) for s in stages])
        db.commit()
        failed = []
        for s in stages:
            require(type(s["healthy"]) is bool and s["current"] != s["next"])
            db.execute("UPDATE active SET version=? WHERE name=?", (key(s["next"]),s["name"]))
            if not s["healthy"]:
                failed.append(s["name"])
        if failed:
            db.rollback()
        else:
            db.commit()
        active = dict(db.execute("SELECT name,version FROM active"))
        return {"active":active,"failed":failed,"rollback":bool(failed)}


def operation(n, d, root):
    if n in (181,182,185,188,195,197,198):
        page, content = _page(n,d,root)
        if n == 188:
            return {"files":[write(root,"offline.zip",_pwa(page,d["title"]))]}
        if n == 198:
            return {"files":[write(root,"release-check.zip",_ci(page,d["required"]))]}
        files = [write(root,"index.html",page)]
        if n == 195:
            files.append(write(root,"component.html",content))
        return {"files": files}
    if n in (183,184,193):
        result = _web_probe(n,d,root)
    elif n == 186:
        result = _local_api(d)
    elif n == 187:
        result = _session_check(d)
    elif n == 189:
        require(re.fullmatch("sha256:[0-9a-f]{64}",d["digest"]))
        raise Blocked("No approved isolated OCI execution lease and image are mounted in this job.")
    elif n == 190:
        host, port = _name(d["domain"]), integer(d["port"],1024,65535)
        return {"files":[write(root, "Caddyfile", f"{host} {{\n    tls internal\n    reverse_proxy 127.0.0.1:{port}\n}}\n")]}
    elif n == 191:
        rows = {name: source(root,d[name],(".html",)).read_bytes() for name in ("current","previous")}
        require(rows["current"] != rows["previous"])
        contents = {f"{name}/index.html":value for name,value in rows.items()}
        contents["staging.json"] = json.dumps({k:_hash(v) for k,v in rows.items()})
        return {"files":[write(root,"staging.zip",_archive(contents))]}
    elif n == 192:
        host, ttl = _name(d["zone"]), integer(d["ttl"],60,86400)
        targets = {}
        for r in records(d["records"],"name target",32,unique="name"):
            label = _name(text(r["name"],48)+"."+host)
            addr = text(r["target"],15)
            require(addr.startswith("192.0.2.") and addr.rsplit(".",1)[1].isdigit()
                    and 1 <= int(addr.rsplit(".",1)[1]) <= 254)
            targets[label] = addr
        return {"files":[write(root,"records.zone","".join(f"{k}. {ttl} IN A {v}\n" for k,v in sorted(targets.items())))]}
    elif n == 194:
        result = _health(d)
    elif n == 196:
        mapped = {}
        require(type(d["response"]) is dict)
        for row in records(d["fields"], "source target", 32,unique="target"):
            item = d["response"][key(row["source"])]
            require(type(item) in (str,int,float,bool))
            mapped[key(row["target"])] = item
        result = {"mapping":d["fields"],"output":mapped}
    elif n == 199:
        result = _cart(d)
    elif n == 200:
        result = _deploy(d)
    else:
        raise ValueError("Unsupported operation.")
    return {"files":[report(root, "result", result)]}


def verify(n,d,out,root):
    filename = out["files"][0]
    if n in (181,182,185,195,197):
        page = read(root, filename)
        reader = _page_info(page)
        if not (reader.tags.count("h1") == 1 and reader.closed.count("main") == 1
                and reader.tags.count("script") == (1 if n == 185 else 0)
                and 'href="#content"' in page and "viewport" in page and "@media" in page):
            return False
        if n == 185:
            return reader.tags.count("input") == len(d["items"]) and "refresh()" in page
        if n == 195:
            return read(root,"component.html") in page and reader.tags.count("summary") == 1
        if n == 197:
            original = [(kind, value) for kind, value in _page_info(read(root, d["source"])).labels
                        if kind != "title"]
            expected = [("p" if tag == "p" else ("h1" if i == 0 else "h2"), value)
                        for i, (tag, value) in enumerate(original)]
            return [(k, v) for k, v in reader.labels if k != "title"] == expected
        return ("h1", d["title"].strip()) in reader.labels and reader.tags.count("article") == len(d["cards"])
    if n in (188,191,198):
        with ZipFile(source(root,filename)) as z:
            if z.testzip() is not None:
                return False
            if n == 188:
                manifest = json.loads(z.read("manifest.webmanifest"))
                worker = z.read("worker.js").decode()
                return (manifest["name"] == d["title"] and "cache.addAll" in worker and "caches.delete" in worker
                        and all(icon["src"] in worker and z.read(icon["src"]).startswith(b"\x89PNG") for icon in manifest["icons"])
                        and b"serviceWorker.register" in z.read("index.html"))
            if n == 191:
                hashes = json.loads(z.read("staging.json"))
                return all(hashes[k] == _hash(z.read(f"{k}/index.html")) == _hash(read(root,d[k])) for k in ("current","previous"))
            rules = json.loads(z.read("checks.json"))
            return (rules["sha256"] == _hash(z.read("index.html")) and rules["terms"] == d["required"]
                    and b"sys.exit" in z.read("verify.py"))
    if n == 190:
        return read(root,filename) == f"{_name(d['domain'])} {{\n    tls internal\n    reverse_proxy 127.0.0.1:{d['port']}\n}}\n"
    if n == 192:
        parsed = [s.split() for s in read(root,filename).splitlines()]
        return (all(row[1:4] == [str(d["ttl"]), "IN", "A"] for row in parsed) and
                {name:ip for name,_,_,_,ip in parsed} == {_name(r["name"]+"."+d["zone"])+".":r["target"] for r in d["records"]})
    v = load(root,filename)
    if n in (183,184,193):
        expected = json.dumps(d["fields"]).encode() if n == 184 else source(root, d["source"]).read_bytes()
        transport = "AF_UNIX" if _UNIX_HTTP else "127.0.0.1"
        return (v["status"] == 200 and v["closed"] is True and v["errors"] == 0 and v["bind"] == transport
                and len(v["latencies_ms"]) == v["attempts"] == (d["requests"] if n == 193 else 1)
                and all(type(ms) in (int, float) and 0 <= ms < 60_000 for ms in v["latencies_ms"])
                and v["length"] == len(expected) and v["digest"] == _hash(expected))
    if n == 186:
        return v["atomic"] and v["read"] == d["titles"] and v["conflict"] == 409 and "/tasks" in v["contract"]["paths"]
    if n == 187:
        return v == {"member":True,"visitor":False,"expired":False}
    if n == 194:
        return v == _health(d)
    if n == 196:
        return all(v["output"][r["target"]] == d["response"][r["source"]] for r in d["fields"])
    if n == 199:
        return (v["statuses"] == [403,201,409,409] and v["total_cents"] == d["cents"]*d["quantity"]
                and v["remaining"] == d["stock"]-d["quantity"] and v["live_payments"] == 0)
    if n == 200:
        field = "next" if all(s["healthy"] for s in d["services"]) else "current"
        return v["active"] == {s["name"]:s[field] for s in d["services"]} and v["rollback"] == (field=="current")
    return False


def example(n, root):
    doc = dict(title="Orchard journal", intro="A season traced through the trees.",
               cards=[dict(title="Buds", text="Mark the first open bud on each tree."),
                      dict(title="Blossoms", text="Log the date of the first full bloom."),
                      dict(title="Fruit", text="Check if the seeds have turned brown.")])
    if n in (181,182,185,188,195,198):
        return dict(doc, items=["Count trees","Measure the trunk","Record new fruit"],
                    summary="Where do I start?", answer="Choose one branch and check it weekly.", required=["Orchard journal"])
    if n in (183,191,193,197):
        name = write(root,"article.html","<html><body><h3>Field notes</h3><p>The first bloom.</p><h4>May</h4><p>New leaves.</p></body></html>")
        if n == 191:
            return dict(previous=write(root,"earlier.html","<h1>Field notes</h1>"), current=name)
        return dict(source=name, **({"requests":4} if n == 193 else {}))
    return {
        184:dict(fields=dict(title="Orchard", work="inspection")),
        186:dict(titles=["Prune","Water"]),
        187:dict(required="editor",visitor="visitor"),
        189:dict(digest="sha256:"+_hash("isolated local test reference")),
        190:dict(domain="notes.test",port=8091),
        192:dict(zone="orchard.test", ttl=300, records=[dict(name="web",target="192.0.2.8")]),
        194:dict(statuses=[200,200,503,502,503,200,503],alert_after=2),
        196:dict(response={"entry_id":29,"display":"Apple"},fields=[
            dict(source="entry_id",target="id"), dict(source="display",target="label")]),
        199:dict(stock=5,quantity=2,cents=870,title="Notebook"),
        200:dict(services=[dict(name="entries",current="1",next="2",healthy=True),
                           dict(name="export",current="1",next="2",healthy=False)]),
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
