"""Manual research viewer. Use the pinned interpreter with -IB, then desk or web."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import re
import secrets
import shutil
import socketserver
import sys
import textwrap
import threading
import time

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2])]
import genie
import genie_surface as ui
from genie import need


def content(view, panel):
    if panel == "progress":
        if view["job"]:
            yield f"HIVE {view['job']} | Ranked {view['step']}/2 | Attempts {view['attempts']}"
        yield view["message"]
        info = view["resources"]
        yield f"Viewer CPU {info['cpu']}s | Free disk {info['disk']} GiB | Available RAM {info['ram']} GiB"
        receipt = view["receipt"]
        if receipt:
            yield "Receipt / " + " / ".join(receipt["tools"])
            yield "Application SHA-256 " + receipt["application"]
            yield f"Model calls {receipt['calls']} | Input and output tokens unknown"
        yield "OS controls and paired devices unsupported."
    elif panel == "sources":
        for n, source in enumerate(view["sources"], 1):
            yield f"[{n}] {source['path']}"
            yield "Query / " + source["query"]
            yield "SHA-256 " + source["digest"]
        if not view["sources"]:
            yield view["message"]
    elif panel == "actions":
        if view["commands"]:
            yield "Inspect only. Run from scaffold/workspace via pinned Python -IB at the project root."
            yield from ("  " + command for command in view["commands"])
            yield "Drain or restart runs all queued work. Confirm cancellation or withdrawal on the desk."
        else:
            yield view["message"]
    else:
        yield view["message"]
        for n, row in enumerate(view["preview"], 1):
            yield f"[{n}] {row['section']}"
            yield row["text"]
            yield f"{row['path']} L{row['line']} | byte {row['offset']} + {row['length']}"


def screen(view, panel, page, cols, rows):
    width = min(96, max(40, cols-2))
    heading = [f"GENIE  /  Research   {view['scope']}   {view['state']}",
               "1  Recovery brief    2  CSV and PDF",
               "   ".join(ui.KEYS[key] + " " + ui.PANELS[key] for key in view["order"]),
               "-" * width, view["title"] + "  /  " + ui.PANELS[panel]]
    body = [line for item in content(view, panel)
            for line in textwrap.wrap(item, width, break_on_hyphens=False)]
    size = max(1, rows-len(heading)-4)
    last = max(0, (len(body)-1)//size)
    page = min(max(0, page), last)
    lines = heading + body[page*size:(page+1)*size] + [
        "-" * width, f"B Back  N Next  ({page+1}/{last+1})   R Refresh   Q Quit", "Key + Enter > "]
    return "\n".join(lines), page


def desk(journey, path):
    recipe, panel, page = "brief", None, 0
    reverse = {value: name for name, value in ui.KEYS.items()}
    while True:
        view = ui.snapshot(journey, path, recipe)
        panel = panel or view["order"][0]
        text, page = screen(view, panel, page, *shutil.get_terminal_size((80, 24)))
        print(("\033[2J\033[H" if sys.stdout.isatty() else "\n") + text, end="", flush=True)
        key = sys.stdin.readline()
        if not key or key.strip().upper() == "Q":
            return
        key = key.strip().upper()
        if key in ("1", "2"):
            recipe, page = ("brief" if key == "1" else "compare"), 0
        elif key in reverse:
            panel, page = reverse[key], 0
        elif key in ("N", "B"):
            page += 1 if key == "N" else -1
        # R or an unrecognized key simply revalidates the current view.


class Portal(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """Bind before W28 boot. The inherited audit policy then refuses all new binds and connects."""
    daemon_threads = True

    def __init__(self, home, path):
        self.home, self.path = home, path
        self.lock = threading.Lock()
        self.reading = threading.Lock()
        self.pending = self.token = None
        self.expiry = 0
        super().__init__(("127.0.0.1", 0), Request)
        self.host = "127.0.0.1:" + str(self.server_address[1])
        self.origin = "http://" + self.host

    def handle_error(self, request, client_address):
        pass  # Never log a request or request headers.

    def approve(self, answer):
        with self.lock:
            if self.pending:
                self.pending["yes"] = answer == "yes"
                self.pending["event"].set()

    def pair(self, reference):
        with self.lock:
            if self.pending:
                return None
            pending = self.pending = dict(event=threading.Event(), yes=False)
            print("Browser reference " + reference + " / Match your screen? Type yes to pair, no to refuse.",
                  flush=True)
        responded = pending["event"].wait(60)
        with self.lock:
            self.pending = None
            if not responded or not pending["yes"]:
                return None
            ui.guard(self.home, self.path)
            self.token = "Bearer " + secrets.token_urlsafe(32)
            self.expiry = time.monotonic() + 1800
            return self.token

    def authorized(self, header):
        with self.lock:
            return bool(self.token and time.monotonic() < self.expiry and header.isascii()
                        and secrets.compare_digest(header, self.token))


class Request(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.reply(code)

    def reply(self, code, body=b"", mime="application/json"):
        self.close_connection = True
        self.send_response_only(code)
        for name, value in (("Content-Type", mime + "; charset=utf-8"), ("Content-Length", str(len(body))),
                            ("Cache-Control", "no-store"), ("Connection", "close"),
                            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                            ("Cross-Origin-Resource-Policy", "same-origin"), ("X-Frame-Options", "DENY"),
                            ("Content-Security-Policy", CSP)):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def valid(self, post):
        s = self.server
        origin = self.headers.get_all("Origin", [])
        ui.guard(s.home, s.path)
        return (self.client_address[0] == "127.0.0.1" and self.headers.get_all("Host") == [s.host]
                and not self.headers.get_all("Transfer-Encoding") and self.request_version == "HTTP/1.1"
                and (origin == [s.origin] or not post and not origin)
                and (not post or self.headers.get_all("Sec-Fetch-Site") == ["same-origin"]))

    def do_GET(self):
        if self.valid(False) and self.path == "/" and not self.headers.get_all("Content-Length"):
            return self.reply(200, PAGE, "text/html")
        self.reply(403)

    def do_POST(self):
        s = self.server
        try:
            if not self.valid(True):
                return self.reply(403)
            size = self.headers.get_all("Content-Length", [])
            auth = self.headers.get_all("Authorization", [])
            if self.path == "/pair" and not auth and size == ["6"]:
                reference = self.rfile.read(6)
                if re.fullmatch(b"[0-9]{6}", reference):
                    token = s.pair(reference.decode())
                    if token:
                        return self.reply(200, ui.docs.encode(token))
            elif size == ["0"] and len(auth) == 1 and s.authorized(auth[0]):
                if self.path == "/disconnect":
                    with s.lock:
                        if s.token == auth[0]:
                            s.token = None
                    return self.reply(204)
                if self.path in ("/brief", "/compare"):
                    with s.reading:
                        if not s.authorized(auth[0]):
                            return self.reply(403)
                        value = ui.snapshot(s.journey, s.path, self.path[1:])
                        if s.authorized(auth[0]):
                            return self.reply(200, ui.docs.encode(value))
            self.reply(403)
        except Exception:
            self.reply(503)


def web(home, path):
    # Only the foreground process owns the listener. EOF, q or Ctrl+C closes it.
    with Portal(home, path) as server:
        server.journey, _ = genie.boot(home, viewer=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            print("Research viewer  " + server.origin + "/  |  Q + Enter closes", flush=True)
            while True:
                line = sys.stdin.readline()
                if not line or line.strip().lower() == "q":
                    return
                server.approve(line.strip().lower())
        finally:
            server.approve("no")
            server.shutdown()
            thread.join()


def launch(home, mode):
    need(Path.cwd() == genie.ROOT and HERE == genie.HERE.with_name("genie_dashboard.py")
         and Path(sys.executable) == genie.PYTHON and sys.flags.isolated and not sys.flags.optimize
         and sys.dont_write_bytecode and mode in ("web", "desk"), "run the pinned Python -IB from integration")
    path = ui.install(home)
    if mode == "web":
        web(home, path)
    else:
        journey, _ = genie.boot(home, viewer=True)
        desk(journey, path)


STYLE = """
:root{color-scheme:light;--ink:#142e2b;--sub:#47605b;--paper:#fffefa;--green:#126252;
 --line:#c9d7d2;--soft:#e2f2e9;--accent:#932e12}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;color:var(--ink);font:1rem/1.55 system-ui,sans-serif;background:#f3f5f1}
button,summary,a{font:inherit;cursor:pointer;color:var(--green)}
button{background:var(--paper);border:1px solid var(--line);border-radius:.6rem;min-height:44px;
 padding:.55rem 1rem;font-weight:650}
button:hover,a:hover,summary:hover{text-decoration:underline;text-underline-offset:4px}
button:disabled{cursor:wait}
button.primary,[aria-pressed=true]{background:var(--green);color:white;border-color:var(--green)}
:focus-visible{outline:3px solid var(--accent);outline-offset:4px}
main,header,footer{max-width:78rem;margin:auto;padding:1.25rem clamp(1rem,4vw,3rem)}
header,footer,.row,nav{display:flex;gap:.65rem;align-items:center;flex-wrap:wrap}
header,.row{justify-content:space-between}
header{border-bottom:1px solid var(--line)}
header strong{font-size:1.1rem;letter-spacing:-.03em;display:flex;gap:.7rem;align-items:center}
header svg{color:var(--green)}
small,.overline,code,footer,.note{color:var(--sub);font-size:.875rem}
.overline{font-size:.76rem;letter-spacing:.13em;text-transform:uppercase;font-weight:750}
h1,h2,h3,p,blockquote{margin:0}
h1,h2,h3{line-height:1.15;text-wrap:balance}
h1{font:500 clamp(2.2rem,5vw,3.8rem)/1.12 Georgia,serif;letter-spacing:-.04em;margin:.4rem 0 1.15rem}
h2{font-size:1.2rem;letter-spacing:-.025em}
h3{font-size:1.06rem;margin-bottom:.7rem}
#pairing{max-width:36rem;margin:5vh auto}
#pairing>*+*{margin-top:1.2rem}
#pairing button{width:100%}
#message{min-height:1.6rem;font-weight:600;color:var(--green);margin:.7rem 0}
#workspace{display:grid;grid-template-columns:minmax(16rem,.95fr) minmax(0,1.65fr);
 gap:1.2rem;align-items:start}
#rail{display:grid;gap:1.2rem;min-width:0}
section,.card{background:var(--paper);border:1px solid var(--line);border-radius:1rem;
 padding:clamp(1rem,2.5vw,1.65rem);min-width:0;overflow-wrap:anywhere;scroll-margin-top:1rem}
section>*+*{margin-top:.85rem}
#reader section{border-top:4px solid var(--green)}
#reader h2{font-size:1.5rem}
#jump{gap:1.1rem;margin-top:.4rem}
#jump a{font-size:.95rem;display:inline-flex;align-items:center;min-height:44px}
.tag{background:var(--soft);color:var(--green);font-size:.8rem;font-weight:750;
 padding:.25rem .65rem;border-radius:1rem;display:inline-block}
code{font-family:Consolas,monospace;display:block;overflow-wrap:anywhere}
progress{width:100%;height:.75rem;accent-color:var(--green);display:block}
details{font-size:.94rem}
summary{padding:.55rem 0;font-weight:650;min-height:44px}
article{border-top:1px solid var(--line);padding-top:1.2rem}
article+article{margin-top:1.25rem}
blockquote{font:1.17rem/1.64 Georgia,serif}
article details{margin-top:.65rem}
section>details+details{border-top:1px solid var(--line)}
footer{border-top:1px solid var(--line);justify-content:space-between}
@media(max-width:48rem){
 #workspace{grid-template-columns:1fr}
 #jump{justify-content:space-between;gap:.4rem}
 #jump a{font-size:.9rem}
 nav button{flex:1;padding-inline:.6rem}
 #choose{width:100%}
 #refresh{width:100%}
 header{padding-block:.85rem}
 header small{font-size:.8rem}
}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;animation:none!important;transition:none!important}}
"""

SHELL = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Research · HexGenieOS</title><style>STYLE</style></head><body>
<header><strong><svg aria-hidden="true" width="32" height="36" viewBox="0 0 32 36">
<path fill="currentColor" d="M16 0 32 9v18l-16 9L0 27V9z"/>
<path fill="white" d="M16 5q0 13 12 13-12 0-12 13 0-13-12-13Q16 18 16 5"/>
</svg>HexGenieOS</strong><small id="scope">Local research</small>
<button hidden id="leave">Disconnect</button></header>
<main>
<div id="pairing" class="card"><p class="overline">Pantheon &nbsp; / &nbsp; Research</p>
<h1>Research desk</h1>
<p>Read local reports, trace the cited lines and check verification. This viewer cannot run jobs.</p>
<button id="pair" class="primary">Connect to this computer</button>
<p class="note">Match the reference in your terminal. Approve only your own request.</p></div>
<div hidden id="dashboard">
<p class="overline">Research &nbsp; / &nbsp; Read only</p>
<h1 id="title">Research desk</h1><div class="row">
<nav id="choose" aria-label="Select report"><button id="brief">Recovery brief</button>
<button id="compare">CSV &amp; PDF</button></nav>
<button id="refresh">Refresh</button></div><nav id="jump" aria-label="Jump to section"></nav></div>
<p id="message" role="status" aria-live="polite"></p>
<div id="workspace" hidden><div id="rail"></div><div id="reader"></div></div>
<noscript>Local JavaScript is required to check access. Use the keyboard desk instead.</noscript>
</main><footer><span>Offline &middot; Local CPU only</span>
<details><summary>Resources and connectivity</summary>
<p id="resources">Connect to see local resource readings.</p>
<div id="receipt"></div>
<p>OS controls and paired devices unsupported.</p></details></footer>
<script>SCRIPT</script></body></html>"""

SCRIPT = """
'use strict';
(() => {
  const by = id => document.getElementById(id);
  const names = {progress:'Progress', sources:'Sources', actions:'Actions', preview:'Preview'};
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function details(label, ...children) {
    const node = el('details');
    node.append(el('summary', label), ...children);
    return node;
  }
  function panel(key, view) {
    const node = el('section');
    node.id = key;
    node.tabIndex = -1;
    node.setAttribute('aria-labelledby', key+'-label');
    const heading = el('h2', names[key]);
    heading.id = key+'-label';
    const row = el('div', undefined, 'row');
    row.append(heading);
    node.append(row);
    if (key === 'progress') {
      row.append(el('span', view.state, 'tag'));
      if (view.job) {
        const meter = el('progress');
        meter.max = 2; meter.value = view.step;
        meter.setAttribute('aria-label', 'Sources ranked');
        node.append(meter, el('p', view.step+' of 2 ranked · Attempts '+view.attempts),
                    el('code', 'HIVE / '+view.job));
      }
      node.append(el('p', view.message, 'note'));
    } else if (key === 'sources' && view.sources.length) {
      view.sources.forEach((s, i) => node.append(details('['+(i+1)+'] '+s.path,
        el('p', 'Query / '+s.query), el('code', 'SHA-256 '+s.digest))));
    } else if (key === 'actions' && view.commands.length) {
      node.append(el('p', 'Inspect commands for the local desk.', 'note'),
        details('Show commands', el('p', 'From the project root, use pinned Python with -IB and scaffold/workspace/ before the script name.'),
                ...view.commands.map(c => el('code', c)),
                el('p', 'Drain and restart run all queued work. Confirm cancellation or withdrawal on the desk.', 'note')));
    } else if (key === 'preview' && view.preview.length) {
      row.append(el('span', view.message, 'tag'));
      view.preview.forEach((p, i) => {
        const article = el('article');
        article.append(el('h3', p.section), el('blockquote', p.text),
          details('['+(i+1)+'] '+p.path+' · L'+p.line,
            el('code', 'Byte '+p.offset+' + '+p.length), el('code', 'SHA-256 '+p.sha256)));
        node.append(article);
      });
    } else node.append(el('p', view.message));
    return node;
  }
  let bearer, previous, seq = 0, recipe = 'brief', timer, request;
  function clear() {
    previous = null;
    by('resources').textContent = 'Local readings unavailable.';
    by('receipt').replaceChildren();
    by('workspace').hidden = true;
    for (const id of ['rail', 'reader', 'jump']) by(id).replaceChildren();
  }
  function render(view) {
    by('message').textContent = view.state === 'UNAVAILABLE' ? view.message : '';
    const fingerprint = JSON.stringify({...view, resources:null});
    if (previous !== fingerprint) clear();
    const {cpu,disk,ram} = view.resources;
    const amount = n => n === null ? 'unavailable' : n+' GiB';
    by('resources').textContent = 'Viewer CPU '+cpu+' s | Free disk '+amount(disk)+' | Available RAM '+amount(ram);
    if (previous === fingerprint) return;
    if (view.receipt) {
      const r = view.receipt;
      by('receipt').append(el('p', 'Verified tools / '+r.tools.join(' | ')),
        el('code', 'Application SHA-256 '+r.application),
        el('p', 'Model calls '+r.calls+' | Input and output tokens unknown.'));
    }
    previous = fingerprint;
    by('scope').textContent = view.scope+' · Local';
    by('title').textContent = view.title;
    view.order.forEach((key, i) => {
      const link = el('a', names[key]);
      link.href = '#'+key;
      by('jump').append(link);
      by(i === view.order.length-1 ? 'reader' : 'rail').append(panel(key, view));
    });
    by('workspace').hidden = false;
  }
  function stop() {
    seq++;
    clearTimeout(timer);
    if (request) request.abort();
    clear();
  }
  function lock(message) {
    stop();
    bearer = null;
    by('dashboard').hidden = by('leave').hidden = true;
    by('pairing').hidden = by('pair').disabled = false;
    by('message').textContent = message;
    by('scope').textContent = 'Local research';
    by('title').textContent = 'Research desk';
  }
  const post = (path, options) => fetch(path, {method:'POST', cache:'no-store', credentials:'omit',
    mode:'same-origin', redirect:'error', ...options});
  async function refresh(manual = false) {
    if (!bearer) return;
    if (manual) {
      stop();
      by('message').textContent = 'Checking access and verification…';
      by('title').textContent = recipe === 'brief' ? 'Recovery and cancellation' : 'CSV and PDF output contracts';
    }
    const id = ++seq;
    request = new AbortController();
    const limit = setTimeout(() => { if (seq === id) request.abort(); }, 12000);
    for (const key of ['brief','compare']) by(key).setAttribute('aria-pressed', String(recipe === key));
    try {
      const response = await post('/'+recipe, {headers:{Authorization:bearer}, signal:request.signal});
      if (id !== seq) return;
      if (response.status === 403) return lock('Access expired. Connect again to refresh.');
      if (!response.ok) throw Error();
      const view = await response.json();
      if (id === seq) render(view);
    } catch {
      if (id !== seq) return;
      clear();
      by('message').textContent = 'Offline or unavailable. Check the local desk, then refresh.';
    } finally {
      clearTimeout(limit);
      if (id === seq) timer = setTimeout(() => refresh(), 6000);
    }
  }
  by('pair').onclick = async () => {
    by('pair').disabled = true;
    const ref = String(crypto.getRandomValues(new Uint32Array(1))[0] % 1000000).padStart(6,'0');
    by('message').textContent = 'Reference '+ref+' · Type yes in the matching terminal within 60 seconds.';
    try {
      const response = await post('/pair', {body:ref});
      if (!response.ok) return lock('Pairing refused or timed out. Try again when ready.');
      bearer = await response.json();
      by('pairing').hidden = true;
      by('dashboard').hidden = by('leave').hidden = false;
      by('refresh').focus();
      refresh(true);
    } catch { lock('Offline. Reopen the viewer from the local terminal.'); }
  };
  by('leave').onclick = () => {
    post('/disconnect', {headers:{Authorization:bearer}}).catch(() => {});
    lock('Disconnected.');
    by('pair').focus();
  };
  for (const id of ['brief','compare']) by(id).onclick = () => { recipe = id; refresh(true); };
  by('refresh').onclick = () => refresh(true);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stop();
    else if (bearer) refresh(true);
  });
  window.addEventListener('pagehide', () => lock('Connect again to check access.'));
})();
"""


def hash_source(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


PAGE = SHELL.replace("STYLE", STYLE).replace("SCRIPT", SCRIPT).encode()
CSP = ("default-src 'none'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
       "form-action 'none'; connect-src 'self'; script-src " + hash_source(SCRIPT) + "; style-src " + hash_source(STYLE))


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        fixtures = args[:1] == ["fixtures"]
        mode, = (args[1:] if fixtures else args) or ["desk"]
        launch(genie.BASE / ("desk" if fixtures else "local"), mode)
    except KeyboardInterrupt:
        pass
    except Exception:
        print("Research unavailable. Check STOP and permissions, or start genie.py local desk.", file=sys.stderr)
        sys.exit(2)
