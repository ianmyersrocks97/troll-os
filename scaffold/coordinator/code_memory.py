"""Offline codebase-memory-mcp v0.13.0, invoked only after local T2 approval.

One private checkout per request. Project files are never imported. The derived
map, rather than the engine database (which can contain source), is reusable.
"""
from __future__ import annotations

import base64
from collections import Counter
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sqlite3
import stat
import tempfile
import threading
import time
import zipfile

from scaffold import code_scope as scope
from scaffold.capabilities import process_lease
from scaffold.creative.design import ActionError, RequestHint

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
CLI = Path("/usr/libexec/hexgenie/codebase-memory-mcp")
PIN = "5de0b8c9dcf511fe1960c5f42f1b06f3bb9426a3a1beb5e7b3c7bb12567b090e"
_BUSY = threading.Lock()
_MISSING = "Code memory needs the verified offline engine in the bootable Troll OS image."
_PICK = "Open Add files and choose a Code folder under your profile’s Downloads/HIVE folder, or attach a source ZIP. Then ask “Map this codebase”."
_INVALID = "Choose a source ZIP without links, encryption, duplicate or unsafe paths."
_LIMIT = "Select a smaller source folder, up to 1,000 files, 512 KiB each and 8 MiB in total."


def available():
    try:
        s = CLI.lstat()
        return stat.S_ISREG(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022 and s.st_size == 351650656
    except OSError:
        return False


def unpack(files, *, with_counts=False, technology=False):
    """Read bytes only. Never extract ZIP member paths or trust the declared size."""
    result, seen = {}, set()
    total = skipped = 0
    if len(files) == 1 and (m := re.fullmatch(r"project-skipped-([0-9]{1,8})\.zip", files[0]["name"])):
        skipped = int(m[1])

    def reserve(name):
        if (not name or ":" in name or "\\" in name or any(part in ("", ".", "..") for part in name.split("/"))
                or name.casefold() in seen):
            raise ActionError(_INVALID)
        seen.add(name.casefold())

    def add(name, data, *, metadata=False):
        nonlocal total, skipped
        reserve(name)
        total += len(data)
        if total > scope.MAX_BYTES or len(data) > scope.MAX_FILE:
            raise ActionError(_LIMIT)
        if not (metadata or scope.allowed_path(name, technology=technology)) or not scope.safe_source(data):
            skipped += 1
            return
        if len(result) >= scope.MAX_FILES:
            raise ActionError(_LIMIT)
        result[name] = data

    for item in files:
        data = base64.b64decode(item["b64"], validate=True)
        if not item["name"].lower().endswith(".zip"):
            add(item["name"], data)
            continue
        if len(files) != 1:
            raise ActionError("Choose one project archive at a time.")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if len(z.filelist) > 12000:
                    raise ActionError(_LIMIT)
                entries = z.filelist
                if technology:
                    entries = sorted(entries, key=lambda e: not scope.allowed_path(e.filename))
                for entry in entries:
                    mode = stat.S_IFMT(entry.external_attr >> 16)
                    if (entry.orig_filename != entry.filename or "\\" in entry.filename
                            or entry.flag_bits & 1 or entry.compress_type not in (0, 8)):
                        raise ActionError(_INVALID)
                    if entry.is_dir():
                        reserve(entry.filename[:-1])
                        if mode not in (0, stat.S_IFDIR) or entry.file_size:
                            raise ActionError(_INVALID)
                        continue
                    if mode not in (0, stat.S_IFREG):
                        raise ActionError(_INVALID)
                    metadata = technology and scope.audit_metadata(entry.filename)
                    if not metadata and not scope.allowed_path(entry.filename, technology=technology):
                        reserve(entry.filename)
                        skipped += 1
                        continue
                    if (technology and not scope.allowed_path(entry.filename)
                            and (entry.file_size > scope.MAX_FILE or total + entry.file_size > scope.MAX_BYTES
                                 or len(result) >= scope.MAX_FILES)):
                        reserve(entry.filename)
                        skipped += 1
                        continue
                    if entry.file_size > scope.MAX_FILE:
                        raise ActionError(_LIMIT)
                    with z.open(entry) as src:
                        add(entry.filename, src.read(scope.MAX_FILE + 1), metadata=metadata)
        except ActionError:
            raise
        except Exception:
            raise ActionError(_INVALID) from None
    if not result:
        raise ActionError(_PICK)
    return (result, skipped) if with_counts else result


def _check(stop):
    if stop():
        raise InterruptedError


def _call(work, args, stop):
    # A separate HOME also scopes upstream's local IPC and auto-exiting daemon.
    # No client installation, hooks, inherited path, plugin or network service.
    env = {"HOME": str(work), "TMPDIR": str(work), "CBM_RUNTIME_DIR": str(work), "LANG": "C.UTF-8", "PATH": "/nonexistent"}
    cmd = ["/usr/bin/python3", "-ISB", Path(__file__).with_name("code_worker.py"), args]
    with tempfile.TemporaryFile(dir=work) as sink:
        with process_lease.launch(cmd, work, env, max_mib=3072, stdin=subprocess.PIPE, stdout=sink) as child:
            try:
                deadline = time.monotonic() + 115
                while child.poll() is None:
                    _check(stop)
                    if time.monotonic() > deadline:
                        raise ActionError("The code scan timed out. Select a smaller folder.")
                    time.sleep(.08)
            finally:
                child.stdin.close()
                if child.poll() is None:
                    try:
                        child.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        raise ActionError("The code reader did not stop normally.") from None
            if child.returncode:
                raise ActionError("The local code indexer stopped. Try a smaller source folder.")
        sink.seek(0)
        return sink.read(65536)


def _graph(db, files, stats):
    # Read the pinned release's SQLite schema with fixed SELECTs only. Keep
    # symbol locations and links, never bodies, arbitrary properties or SQL.
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA query_only=ON")
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4 << 20)
        symbols = {}
        for key, kind, name, path, line in con.execute(
                "SELECT id,label,name,file_path,start_line FROM nodes WHERE start_line>0 "
                "AND label NOT IN ('Module','File') ORDER BY file_path,start_line,id"):
            if path in files and isinstance(name, str) and re.fullmatch(r"[\w.:$@#/+<>~-]{1,160}", name):
                symbols[key] = [name, path, int(line), kind]
                if len(symbols) > 18000:
                    raise ActionError(_LIMIT)
        links = []
        for a, b in con.execute("SELECT DISTINCT source_id,target_id FROM edges WHERE type='CALLS'"):
            if a in symbols and b in symbols:
                links.append([a, b])
                if len(links) > 45000:
                    raise ActionError(_LIMIT)
    if not symbols:
        raise ActionError("No code definitions were recognized. Try a folder with source functions or classes.")
    graph = {"symbols": {str(k): v for k, v in symbols.items()}, "links": links,
             "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
             "unresolved": int(stats.get("unresolved_calls_count", 0)),
             "partial": sum(int(stats.get(k, 0)) for k in
                            ("not_indexed_files_count", "parse_partial_count", "parse_unusable_count", "skipped_count"))}
    if len(json.dumps(graph)) > 3 << 20:
        raise ActionError(_LIMIT)
    return graph


def index(files, stop):
    from scaffold.capabilities.app_webkit import _confined
    if not _BUSY.acquire(False):
        raise ActionError("A project is already being mapped. Try again when it finishes.")
    try:
        _check(stop)
        if not available() or not _confined():
            raise ActionError(_MISSING)
        with CLI.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != PIN:
                raise ActionError(_MISSING)
        with tempfile.TemporaryDirectory(prefix="cb-") as tmp:
            work = Path(tmp)
            src = work / "code"
            src.mkdir(mode=0o700)
            for name, data in files.items():
                _check(stop)
                dest = src / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(data)
            _call(work, "configure", stop)
            raw = _call(work, "index", stop)
            answer = json.loads(raw)
            stats = answer["structuredContent"]
            if answer.get("isError") or stats.get("status") != "indexed" or not re.fullmatch(
                    r"[\w.-]+", stats["project"]):
                raise ActionError("The index is incomplete. Choose a smaller source folder.")
            db = work / ".cache/codebase-memory-mcp" / (stats["project"] + ".db")
            if not db.is_file() or db.resolve() != db:
                raise ActionError("The engine did not return a local project map.")
            return _graph(db, files, stats)
    except (InterruptedError, ActionError):
        raise
    except (OSError, KeyError, TypeError, ValueError, sqlite3.Error):
        raise ActionError("The local code map could not be read. No previous map was replaced.") from None
    finally:
        _BUSY.release()


_VERBS = {
    "map": "Show the code map",
    "find": "Find definitions and source lines",
    "callers": "Find what calls this code",
    "uses": "Find what this code calls",
    "impact": "Trace direct and indirect callers",
    "changes": "Compare with the saved code map",
    "forget": "Forget this profile’s saved code map",
}
_PROJECT = r"(?:(?:this|that|my|the|our|saved|current|last|a) ){0,2}(?:code ?base|repo(?:sitory)?|source code|code project|code map|code graph)"
_SYMBOL = r"(?:the |my )?(?:function |method |class )?([\w$.:]+(?: [\w$.:]+){0,5})"
_QUERIES = (
    ("callers", r"(?:who|what|which functions?) (?:calls?|uses?|depends? on|invokes?|runs?) "),
    ("callers", r"(?:show (?:me )?|find |list )?(?:all |the )?callers (?:of|for) "),
    ("uses", r"what (?:functions? |methods? )?does " + _SYMBOL + r"(?:\(\))? (?:call|use|depend on)"),
    ("impact", r"what (?:could |would |will |might )?(?:breaks?|be affected|gets? affected) if (?:i |we )?(?:change|touch|edit|rename|remove|tweak|refactor) "),
    ("impact", r"(?:show me |show |trace )?(?:the )?(?:impact|blast radius) (?:of|for) "),
    ("find", r"(?:find|locate|look up|search (?:the |my )?(?:code|codebase|repo|project) for|show me (?:everything |all the code )?(?:related|connected) to|where (?:is|are)|where's) "),
)


def known_symbol(jobs, pid, term):
    with closing(jobs.factory()) as ts:
        symbols = snapshot(ts, pid).get("symbols", {})
    return any(_clean(node[0]) == _clean(term) for node in symbols.values())


def _is_source(item):
    """A code file, or a ZIP with code in it. An archive of photos or notes belongs to other tools."""
    name = item.get("name")
    if not isinstance(name, str) or not name.lower().endswith(".zip"):
        return isinstance(name, str) and scope.allowed_path(name)
    try:
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(item["b64"], validate=True))) as z:
            return any(scope.allowed_path(entry) for entry in z.namelist())
    except (KeyError, TypeError, ValueError, zipfile.BadZipFile):
        return True  # Let unpack explain what is wrong with it.


def _has_manifest(item):
    """A ZIP without code that is still a code project, such as one with only its package list."""
    from scaffold.scout.technology import _DECLARED
    try:
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(item["b64"], validate=True))) as z:
            return any(_DECLARED.fullmatch(entry.casefold().rsplit("/", 1)[-1]) for entry in z.namelist())
    except (KeyError, TypeError, ValueError, zipfile.BadZipFile):
        return False


def _in_source(term, raw):
    """Attached code is not a cue by itself. The words must name something written in it."""
    from .operation_intent import attachments
    try:
        files = unpack(attachments(raw))
    except ActionError:
        return False
    return any(_clean(name) == _clean(term) for data in files.values()
               for name in set(re.findall(r"[\w$]+", data.decode("utf-8"))))


_SCOUT_TERM = re.compile(
    r"scout (?:this|my|the) (?:codebase|project|repo|folder|code) for "
    r"([a-z0-9][a-z0-9_.+#-]*(?: [a-z0-9][a-z0-9_.+#-]*){0,5})", re.I)


def _technology_search(files, term, stop, skipped):
    """Literal technology search with bounded citations and no source excerpts."""
    from scaffold.scout.technology import _kind
    # Normalize spoken names without letting user text become an expression.
    def words(value):
        return re.sub(r"[_. -]+", " ", value.casefold())

    needle = words(term)
    entries, total = [], 0
    for path, data in sorted(files.items()):
        _check(stop)
        kind = _kind(path.casefold()) or "reference"
        for line, raw in enumerate(data.decode("utf8").splitlines(), 1):
            if line % 256 == 0:
                _check(stop)
            if needle in words(raw):
                total += 1
                if len(entries) < 200:
                    entries.append(f"- {kind} " + chr(96) + f"{path}:{line}" + chr(96))
    return "\n".join(["# Technology Scout", "",
        f"{total} matching lines in {len(files)} selected files. {skipped} skipped.",
        "Showing up to 200 locations. These are text matches only. Installation, execution and wiring are unverified.",
        "", *entries, ""])


_AUDIT = re.compile(
    r"(?:(?:run |do |start )?(?:a |the )?(?:technology|tech|dependency) (?:audit|scan|search)(?: (?:on|of|for) (?:this|my|the) (?:project|repo|codebase|folder))?"
    r"|(?:scan|audit|check|scout|search) (?:this|my|the) (?:codebase|project|folder|repo|code) for (?:technologies|technology|tools|libraries|reusable (?:tools|code|adapters)|dependencies)"
    r"|what (?:tools|libraries|technologies|dependencies) (?:does (?:this|my|the) (?:project|repo|codebase) use|can (?:i|we) reuse (?:here|in this project)))", re.I)


def prepare(text, body, *, code_match=None, claimed=None):
    from .conversational import without_aside
    from .operation_intent import attachments
    s = " ".join(without_aside(text).strip(" .?!").split())
    mode = term = ""
    raw = body.get("input_files")
    if re.fullmatch(r"(?:audit (?:the )?(?:tools|technologies) (?:on|in) troll ?os"
                    r"|(?:run |do )?(?:a |the )?(?:tech|technology) audit (?:of|on) troll ?os"
                    r"|what (?:tools|technologies) (?:are installed|are built in|do i have) (?:on|in) troll ?os)", s, re.I):
        if raw:
            raise RequestHint("Remove attachments to audit Troll OS, or say Run a technology audit to check the attached project.")
        return {"action": "code_memory", "version": 1, "params": {
            "mode": "technology", "installed": True, "files": [], "term": ""}}
    audit = _AUDIT.fullmatch(s)
    search = _SCOUT_TERM.fullmatch(s) if not audit else None
    if audit or (search and len(search[1]) <= 72 and not re.search(r"\b(?:and|then|or|instead|but)\b", search[1], re.I)):
        if not raw:
            raise RequestHint("Choose Add files and a Code folder or source ZIP, then ask for a technology audit.")
        files = attachments(raw)
        selected, skipped = unpack(files, technology=True, with_counts=True)
        return {"action": "code_memory", "version": 1, "params": {
            "mode": "technology", "files": files, "term": search[1] if search else "", "count": len(selected), "skipped": skipped}}
    source = isinstance(raw, list) and bool(raw) and all(isinstance(item, dict) and _is_source(item) for item in raw)
    if raw and not source:
        if re.fullmatch(r"map (?:this|my|the) (?:folder|codebase|project)", s, re.I) and (
                isinstance(raw, list) and len(raw) == 1 and isinstance(raw[0], dict)
                and str(raw[0].get("name")).lower().endswith(".zip")) and _has_manifest(raw[0]):
            raise RequestHint("No eligible source to map. For package manifests, try Run a technology audit.")
        return None  # Another tool's file. A code map reads source only.
    project = _PROJECT
    if source:
        project = project.replace("|code project|", "|code project|project|folder|code|")

    if re.fullmatch(r"(?:help (?:with |me with )?|how (?:can|do) i use )(?:code memory|code maps?)", s, re.I):
        raise RequestHint(_PICK + " Try “What calls checkout?” or “What breaks if I change checkout?”")
    if re.fullmatch(r"(?:forget|delete|clear|remove) (?:my |the |this )?(?:saved )?(?:code map|code memory|codebase index|project index)", s, re.I):
        mode = "forget"
    elif re.fullmatch(r"(?:what(?:'s| has)? changed (?:in |since )?|compare |diff )" + project + r"(?: changed| to (?:the |my )?saved (?:map|version))?", s, re.I):
        mode = "changes"
    elif (re.fullmatch(r"(?:map|index|reindex|refresh) (?:this|my|the) code", s, re.I)
          or re.fullmatch(r"(?:map(?: out)?|scan|index|reindex|refresh|remember|analy[sz]e|explain|show(?: me)?|summari[sz]e|walk me through|break down) " + project +
                       r"(?: for me| for later| so (?:you|we) (?:can|don't have to) .{1,55})?", s, re.I)
          or re.fullmatch(r"(?:explain |show me )?how (?:does )?" + project + r" works?", s, re.I)):
        mode = "map"
    else:
        for action, prefix in _QUERIES:
            pat = prefix if action == "uses" else prefix + _SYMBOL
            if found := re.fullmatch(pat + r"(?: ?\(\))?", s, re.I):
                term = re.sub(r" (?:defined|declared|implemented|in (?:my |the |this )?(?:code|repo|project|codebase))$", "", found[1], flags=re.I)
                if (not re.fullmatch(r"[\w$.: ]{1,96}", term)
                        or re.search(r"\b(?:and|then|or|but|instead)\b", term, re.I)):
                    continue
                cue = (re.search(r"\b(?:repo|codebase|callers of)\b"
                                 r"|^where(?:'s| is| are) (?:the )?(?:(?:function|method|class) )?[\w$.:]+ (?:defined|declared|implemented)$"
                                 r"|\b(?:function|method) (?!(?:rooms?|halls?|venues?|today|tomorrow)$)[\w$.:]+$"
                                 r"|^what (?:methods|functions) does .+ call$|\(\)"
                                 r"|\b(?:search (?:my |the )?code for|in (?:my |the |this )?code)\b"
                                 r"|^what calls (?!(?:for|today|tonight|tomorrow|now|next|remain|happened)\b)[\w$.:]+$", s, re.I)
                       or re.search(r"\w_\w", term))
                if not (cue or (code_match and code_match(term)) or (source and _in_source(term, raw))):
                    continue
                mode = action
                break
    if not mode or (claimed and claimed()):
        return None
    files = attachments(body["input_files"]) if "input_files" in body else []
    if mode == "forget" and files:
        raise RequestHint("Remove the attached files before asking to forget a code map.")
    if mode == "changes" and not files:
        raise RequestHint("Attach a new snapshot of the same project to compare its source files.")
    if files and not available():
        raise RequestHint(_MISSING)
    selected, skipped = unpack(files, with_counts=True) if files else ({}, 0)
    return {"action": "code_memory", "version": 1,
            "params": {"mode": mode, "term": term, "files": files, "count": len(selected), "skipped": skipped}}


def describe(p):
    if p["mode"] == "technology":
        if p.get("installed"):
            return ("Technology Scout: compare 100 reference operations with the installed Troll OS registry, "
                    "local dependencies and kept model records. Save a report. No tools run or files changed outside Results.")
        what = "search for the named technology in" if p["term"] else "check 100 reference operations against"
        return (f"Technology Scout: {what} {p['count']} local source and metadata files. "
                f"{p['skipped']} skipped. Save an offline report. No execution, downloads or code map changes.")
    msg = _VERBS[p["mode"]]
    if p["mode"] == "forget":
        return msg + ". Previous result files remain in job history."
    if p["files"]:
        return (f"{msg} · Scan {p['count']} source file(s) offline. "
                f"{p['skipped']} file(s) skipped. "
                "Save names, paths, file hashes and links in this profile, replacing the previous map.")
    return msg + " · Last saved snapshot for this profile. Files may have changed."


def _key(pid):
    return "intent/code-map/" + pid


def snapshot(ts, pid):
    ts.for_intents(pid)
    return ts.store.get(_key(pid)) or {}


def bind(jobs, pid, p):
    with closing(jobs.factory()) as ts:
        prior = snapshot(ts, pid)
    if p["mode"] != "technology" and not prior and (not p["files"] or p["mode"] == "changes"):
        raise RequestHint("No project is mapped in this profile yet. " + _PICK)
    p["previous"] = prior.get("version")


def publish(ts, pid, p, update):
    if snapshot(ts, pid).get("version") != p["previous"]:
        raise ActionError("The saved project changed. Ask again to use its current map.")
    if update is not None:
        ts.store.set(_key(pid), update)


def _clean(name):
    return re.sub(r"[\W_]+", "", name.casefold())


def answer(graph, mode, term, previous):
    nodes = {int(k): v for k, v in graph["symbols"].items()}
    links, files = graph["links"], graph["files"]
    lines = [f"Code map   /   {len(files)} selected files · {len(nodes)} symbols · {len(links)} call links",
             "Snapshot " + graph["version"][:10] + " · Static analysis. Dynamic calls and external code may be missing."]
    if graph.get("skipped"):
        lines.append(f"{graph['skipped']} file(s) skipped before indexing. Results cover selected source only.")
    if graph["partial"] or graph["unresolved"]:
        lines.append(f"Index warnings · {graph['partial']} skipped or partial entries · {graph['unresolved']} unresolved calls")
    if mode == "changes":
        old = previous["files"]
        added = sorted(files.keys() - old.keys())
        removed = sorted(old.keys() - files.keys())
        changed = sorted(k for k in files.keys() & old.keys() if files[k] != old[k])
        lines += ["", f"{len(added)} added · {len(changed)} changed · {len(removed)} absent from this selection",
                  "Differences are between the two supplied snapshots. No author or deletion is inferred."]
        for label, group in (("Changed", changed), ("Added", added), ("Absent", removed)):
            lines.extend(label + " · " + name for name in group)
    if mode in ("map", "changes"):
        lines += ["", "Most referenced definitions"]
        lines.extend(f"{nodes[k][0]}  ·  {nodes[k][1]}:{nodes[k][2]}  ·  {n} caller(s)"
                     for k, n in Counter(b for a, b in links).most_common(10))
        if not links:
            lines.append("No internal call links were resolved.")
        lines += ["", "Call paths  ·  caller → target"]
        lines.extend(f"{nodes[a][0]} → {nodes[b][0]}   ({nodes[a][1]} → {nodes[b][1]})" for a,b in links[:80])
        if len(links) > 80:
            lines.append(f"Showing 80 of {len(links)} links. Ask about a function for more detail.")
        lines += ["", "Definitions"]
        lines.extend(f"{kind} {name}  ·  {path}:{line}" for name,path,line,kind in list(nodes.values())[:200])
        if len(nodes) > 200:
            lines.append(f"Showing 200 of {len(nodes)} definitions.")
    else:
        key = _clean(term)
        found = [k for k,v in nodes.items() if _clean(v[0]) == key]
        if not found and key:
            found = [k for k,v in nodes.items() if key in _clean(v[0]) or mode == "find" and key in _clean(v[1])]
        lines += ["", _VERBS[mode] + " · " + term]
        if not found:
            lines.append("No matching definition. Try a shorter name or refresh the project.")
        if len(found) > 10:
            lines.append(f"Showing 10 of {len(found)} matches. Use a more specific name.")
        for k in found[:10]:
            name,path,line,kind = nodes[k]
            lines.append(f"\n{kind} {name} · {path}:{line}")
            if mode == "find":
                continue
            seen, frontier = {k}, {k}
            for depth in range(1, 7 if mode == "impact" else 2):
                dest = ({b for a,b in links if a in frontier} if mode == "uses"
                        else {a for a,b in links if b in frontier}) - seen
                if not dest:
                    if depth == 1:
                        lines.append("No matching internal call links were recorded.")
                    break
                tag = "Calls" if mode == "uses" else "Called by" if depth == 1 else f"Indirect caller · {depth} hops"
                lines.extend(f"  {tag}   {nodes[j][0]} · {nodes[j][1]}:{nodes[j][2]}" for j in sorted(dest)[:30])
                if len(dest)>30:
                    lines.append(f"  Showing 30 of {len(dest)} links at this level.")
                seen |= dest
                frontier = dest
        if mode == "impact":
            lines.append("Review callers up to six hops away. These are potential effects, not confirmed breakages.")
    lines += ["", "Ask Trollie  ·  What calls NAME?  /  What does NAME call?  /  Forget my code map"]
    return "\n".join(lines) + "\n"


def run(p, out, stop, state):
    previous = state["prior"]
    if previous.get("version") != p["previous"]:
        raise ActionError("The saved project changed. Ask again.")
    if p["mode"] == "technology" and p.get("installed"):
        from scaffold.scout.technology import installed_report
        text = installed_report(stop)
    elif p["mode"] == "technology":
        from scaffold.scout.technology import audit
        _check(stop)
        files, skipped = unpack(p["files"], technology=True, with_counts=True)
        text = (_technology_search(files, p["term"], stop, skipped) if p["term"]
                else audit(files, stop, skipped=skipped))
    elif p["mode"] == "forget":
        state["update"] = {}
        text = "The saved code map was cleared. Existing result files remain in job history.\n"
    else:
        graph = previous
        if p["files"]:
            graph = index(unpack(p["files"]), stop)
            graph["skipped"] = p["skipped"]
            graph["version"] = hashlib.sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest()
            state["update"] = graph
        text = answer(graph, p["mode"], p["term"], previous)
    _check(stop)
    name = "code-map.txt"
    if p["mode"] == "technology":
        name = "technology-search.md" if p["term"] else "HIVE_Technology_Audit_501-600.md"
    dest = out / name
    dest.write_text(text, encoding="utf-8")
    return dest
