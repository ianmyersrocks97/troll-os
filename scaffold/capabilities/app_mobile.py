"""Offline calendar alarms, a tested media permission guard and portable mobile records."""
from __future__ import annotations

from contextlib import closing
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from .app_base import application_pack, emit
from .buildkit import isolated, offline_env
from .core import Blocked, confined
from .media_base import items, number, target, text
from .platform_base import approved, canonical, label, labels, report, tag

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS={
    209:(("make local calendar alarms","generate a reminder file"),"Generate a portable ICS with display alarms from named-zone local times. Does not schedule on a device or claim Android Doze or reboot behavior."),
    210:(("add camera permission handling","test microphone revocation"),"A local JavaScript permission guard and transition tests using supplied permission events. No system permission prompts, hardware streams or device access."),
    211:(("build an offline mobile database","create a local sqlite app store"),"Local SQLite notes database with a versioned migration, newer-revision merge and conflict queue. No remote sync or device deployment."),
}


def _alarms(data,root):
    from scaffold.stage6.planning import DailyPlanner
    from .productivity_personal import _events
    approved(data)
    lead=number(data.get("lead_minutes"),1,1440,integer=True)
    events=_events(data)
    calendar=DailyPlanner.export_ics(events)
    calendar=re.sub(r"(?m)^(DT(?:START|END):\d{8}T\d{6})\r$",r"\1Z\r",calendar)
    alarm=f"BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:Upcoming event\r\nTRIGGER:-PT{lead}M\r\nEND:VALARM\r\n"
    calendar=calendar.replace("\r\nEND:VEVENT\r\n","\r\n"+alarm+"END:VEVENT\r\n")
    times=[(row["start"]-timedelta(minutes=lead)).isoformat()+"Z" for row in events]
    return report(root,{"alarms_utc":times,"zone":data["zone"],"scheduled_on_device":False},emit(root,"reminders.ics",calendar))


# A caller can connect real PermissionStatus records. The guard itself cannot ask for permission
# or obtain hardware. Any transition invalidates in-flight authorizations, even grant after revoke.
_GUARD='''export class MediaPermissionGuard {
  #current = new Map();
  #epoch = 0;
  #stop;
  #cleanup = [];
  constructor(records, onStop) {
    if (typeof onStop !== "function") throw new TypeError("Provide a stop callback");
    const entries = Object.entries(records);
    if (!entries.length || entries.some(([key]) => !["camera","microphone"].includes(key)))
      throw new Error("Choose camera or microphone status objects");
    this.#stop = onStop;
    for (const [key, status] of entries) {
      const update = () => {
        this.#epoch += 1;
        this.#current.set(key, status.state === "granted");
        if (!this.allowed) this.#stop();
      };
      this.#current.set(key, status.state === "granted");
      status.addEventListener("change", update);
      this.#cleanup.push(() => status.removeEventListener("change", update));
    }
    if (!this.allowed) this.#stop();
  }
  get allowed() {
    return this.#current.size > 0 && [...this.#current.values()].every(Boolean);
  }
  request() {
    return this.allowed ? this.#epoch : null;
  }
  valid(ticket) {
    return this.allowed && ticket !== null && ticket === this.#epoch;
  }
  close() {
    for (const detach of this.#cleanup.splice(0)) detach();
    this.#current.clear();
    this.#epoch += 1;
    this.#stop();
  }
}
'''

_PERMISSION_TEST='''import {readFileSync} from "node:fs";
import {MediaPermissionGuard} from "./permission-guard.mjs";
const input=JSON.parse(readFileSync("permissions.json","utf8"));
const records=Object.fromEntries(input.targets.map(key=>[key,Object.assign(new EventTarget(),{state:"prompt"})]));
let stops=0;
const guard=new MediaPermissionGuard(records,()=>{stops++});
let lastTicket=null;
const trace=[];
for(const [key,state] of input.events){
  const status=records[key];
  status.state=state;
  status.dispatchEvent(new Event("change"));
  const oldValid=guard.valid(lastTicket);
  lastTicket=guard.request();
  trace.push({allowed:guard.allowed,old_valid:oldValid,new_valid:guard.valid(lastTicket),stops});
}
guard.close();
process.stdout.write(JSON.stringify({trace,closed:!guard.allowed&&!guard.valid(lastTicket),device_opened:false}));
'''


def _permissions(data,root):
    approved(data)
    targets=labels(data.get("targets"),hi=2)
    if not set(targets)<={"camera","microphone"}:
        raise ValueError("This guard accepts camera and microphone permissions only.")
    events=[]
    for row in items(data.get("events"),hi=100):
        key,state=items(row,2,2)
        if key not in targets or state not in ("prompt","granted","denied","revoked"):
            raise ValueError("Supply events only for the requested permission states.")
        events.append([key,state])
    settings={"targets":targets,"events":events}
    # Windows paths are relative on POSIX. Never search for a runtime in the job tree.
    node=Path("C:/Program Files/nodejs/node.exe" if os.name=="nt" else "/usr/bin/node")
    if not node.is_file():
        raise Blocked("The local JavaScript runtime is unavailable.")
    with tempfile.TemporaryDirectory(dir=root,prefix=".permissions-") as tmp:
        scratch=Path(tmp)
        (scratch/"permission-guard.mjs").write_bytes(_GUARD.encode())
        (scratch/"permissions.json").write_bytes(canonical(settings))
        (scratch/"test.mjs").write_bytes(_PERMISSION_TEST.encode())
        result=isolated([node,"test.mjs"],scratch,offline_env(scratch),15)
        if result.returncode:
            raise ValueError("The on-device permission guard did not complete its transition test.")
        evidence=json.loads(result.stdout)
    return report(root,evidence,emit(root,"permission-guard.mjs",_GUARD),emit(root,"test.mjs",_PERMISSION_TEST),
                  emit(root,"permissions.json",canonical(settings)))


def _observations(data):
    start={}
    for row in items(data.get("existing"),lo=0,hi=256):
        key=label(row.get("id"))
        if key in start:
            raise ValueError("Existing records need distinct IDs.")
        start[key]=text(row.get("title"),200)
    changes=[]
    for row in items(data.get("pending"),hi=256):
        changes.append((label(row.get("id")),text(row.get("title"),200),number(row.get("revision"),1,10**9,integer=True)))
    return start,changes


def _store(data,root):
    approved(data)
    if data.get("policy")!="strictly-newer":
        raise ValueError("Only a strictly newer revision may replace a local note.")
    original,changes=_observations(data)
    path=target(root,"mobile.sqlite")
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("CREATE TABLE notes (id TEXT PRIMARY KEY, title TEXT NOT NULL)")
        db.executemany("INSERT INTO notes VALUES (?,?)",original.items())
        db.execute("PRAGMA user_version=1")
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("ALTER TABLE notes ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
        db.execute("CREATE TABLE conflicts (id TEXT, revision INTEGER, candidate TEXT, PRIMARY KEY (id,revision,candidate))")
        db.execute("PRAGMA user_version=2")
        if dict(db.execute("SELECT id,title FROM notes"))!=original:
            raise ValueError("The migration changed an existing record.")
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        trace=[]
        for key,title,revision in changes:
            current=db.execute("SELECT title,revision FROM notes WHERE id=?",(key,)).fetchone()
            if not current or current[1]<revision:
                db.execute("INSERT INTO notes VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,revision=excluded.revision",
                           (key,title,revision))
                trace.append("applied")
            elif revision<current[1]:
                trace.append("stale")
            elif current[0]==title:
                trace.append("duplicate")
            else:
                db.execute("INSERT OR IGNORE INTO conflicts VALUES (?,?,?)",(key,revision,title))
                trace.append("conflict")
    with closing(sqlite3.connect(path)) as db:
        rows=db.execute("SELECT id,title,revision FROM notes ORDER BY id").fetchall()
        if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):
            raise ValueError("The portable database failed its integrity check.")
    return report(root,{"schema":2,"count":len(rows),"digest":tag(rows),"trace":trace,"synced":False},path.name)


def run(n,data,root):
    return {209:_alarms,210:_permissions,211:_store}[n](data,root)


def example(n,root):
    if n==209:
        return {"authorized":True,"id":"studio","title":"Open the studio","local_start":"2026-03-07T08:00:00",
                "zone":"America/Los_Angeles","lead_minutes":10,"minutes":30,"every_days":1,"count":3}
    if n==210:
        return {"authorized":True,"targets":["camera","microphone"],"events":[["camera","granted"],["microphone","denied"],
                ["microphone","granted"],["camera","revoked"],["camera","granted"],["microphone","prompt"]]}
    if n==211:
        return {"authorized":True,"policy":"strictly-newer","existing":[{"id":"A","title":"Seed"}],
                "pending":[{"id":"A","title":"Bloom","revision":2},{"id":"A","title":"Bloom","revision":2},
                           {"id":"A","title":"Flower","revision":2},{"id":"A","title":"Seed","revision":1},
                           {"id":"B","title":"Planter","revision":1}]}
    raise ValueError("Unknown mobile feature.")


def verify(n,d,b,files,root):
    if n==209:
        from scaffold.stage6.planning import DailyPlanner
        from .productivity_personal import _events
        raw=confined(root,files[0]).read_bytes().decode("utf-8")
        calendar=DailyPlanner.parse_ics(raw)
        rows=_events(d)
        times=[(r["start"]-timedelta(minutes=d["lead_minutes"])).isoformat()+"Z" for r in calendar]
        return (files==["reminders.ics"] and len(calendar)==len(rows)==raw.count("BEGIN:VALARM\r\n")==raw.count("ACTION:DISPLAY\r\n")
                ==raw.count(f'TRIGGER:-PT{d["lead_minutes"]}M\r\n') and all(got[k]==row[k] for got,row in zip(calendar,rows)
                for k in ("uid","start","end","summary")) and b=={"zone":d["zone"],"alarms_utc":times,"scheduled_on_device":False})
    if n==210:
        active=set()
        expected=[]
        stops=1
        for key,state in d["events"]:
            if state=="granted":
                active.add(key)
            else:
                active.discard(key)
            allowed=active==set(d["targets"])
            stops+=int(not allowed)
            expected.append({"allowed":allowed,"new_valid":allowed,"old_valid":False,"stops":stops})
        return (files==["permission-guard.mjs","test.mjs","permissions.json"] and
                confined(root,files[0]).read_bytes()==_GUARD.encode() and confined(root,files[1]).read_bytes()==_PERMISSION_TEST.encode()
                and json.loads(confined(root,files[2]).read_text(encoding="utf-8"))=={"events":d["events"],"targets":d["targets"]}
                and b=={"closed":True,"device_opened":False,"trace":expected})
    if n==211:
        start,changes=_observations(d)
        expected={key:(title,1) for key,title in start.items()}
        conflicts=set()
        trace=[]
        for key,title,revision in changes:
            previous,version=expected.get(key,(None,0))
            if revision>version:
                expected[key]=(title,revision)
                trace.append("applied")
            elif revision<version:
                trace.append("stale")
            elif previous==title:
                trace.append("duplicate")
            else:
                conflicts.add((key,revision,title))
                trace.append("conflict")
        desired=sorted((k,*v) for k,v in expected.items())
        uri=confined(root,files[0]).as_uri()+"?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri,uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            if (db.execute("PRAGMA user_version").fetchone()!=(2,) or db.execute("PRAGMA integrity_check").fetchone()!=("ok",)
                    or db.execute("SELECT id,title,revision FROM notes ORDER BY id").fetchall()!=desired
                    or set(db.execute("SELECT id,revision,candidate FROM conflicts"))!=conflicts):
                return False
        return files==["mobile.sqlite"] and b=={"schema":2,"count":len(desired),"trace":trace,"digest":tag(desired),"synced":False}
    return False


TOOLS=application_pack(SPECS,run,example,verify)
