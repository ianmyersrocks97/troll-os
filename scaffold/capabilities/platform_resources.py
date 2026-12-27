"""Resource, replay and resilience proofs limited to supplied measurements and disposable jobs."""
from __future__ import annotations

import hashlib
import io
import json
import math
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

from .core import Blocked, confined
from .media_base import digest, items, number, source, target, text
from .platform_base import (approved, archive, check_archive, label, labels, pack, put, read, report,
                            sample_files, system_metrics, tag)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    521: (("measure stream headroom", "review encoder usage"), "Time-aligned, supplied encoder and GPU telemetry only. No live OBS attachment."),
    522: (("reserve job resources", "check capacity reservations"), "Atomic in-job reservations against declared capacity. Does not reserve physical host or GPU resources."),
    523: (("estimate model load costs", "compare warm and cold loads"), "Summary and median estimates from supplied load observations, never launches a model."),
    524: (("warm up the image decoder", "prewarm a local program"), "One in-process CPU image decoder with a declared byte budget. No resident service or GPU warmup."),
    525: (("share model weights", "reuse weights between roles"), "Two independent CPU contexts sharing one admitted Nanbeige instance. No resident server is retained."),
    526: (("check token budgets", "enforce a campaign token budget"), "Local admission ledger for reported token usage, including cache reads and per-job caps."),
    527: (("calculate job energy usage", "reconcile job metering"), "Calculate energy and cost from supplied meter counters. No account or meter connection."),
    528: (("pause background rendering", "review foreground pressure"), "Replay the pause policy over supplied foreground samples. No real workers are controlled."),
    529: (("reclaim expired temporary files", "test scratch cleanup"), "Cleanup drill on scratch files created by this job only. No access to owner projects."),
    530: (("quarantine unhealthy routes", "review dependency health"), "Isolated dependency health policy with per-route consecutive-failure thresholds."),
    531: (("recover a failed job", "test task recovery"), "Reopen a private SQLite job after an interrupted transaction and replay once. No service restart."),
    532: (("verify backup restoration", "check a backup restore"), "Round-trip selected files through a new archive and independent local restore directory."),
    533: (("test redundant storage", "plan archive redundancy"), "Test logical replica loss in one local job. No physical failure-domain attestation."),
    534: (("archive project files", "verify a project archive"), "Create a local portable archive of selected files and verify each restored member. No external target."),
    535: (("record a redacted run", "create a replay log"), "Hash-linked whitelisted event metadata. Excludes raw tool inputs and outputs."),
    536: (("check an expired lease", "resolve a stale lock"), "Local owner and generation checks in a fresh lease table. No process termination."),
    537: (("test outage recovery", "simulate an interrupted write"), "Rollback trial using a private SQLite disconnect during a transaction. No host outage."),
    538: (("check resource pressure", "assess thermal headroom"), "Current available RAM plus supplied temperature evidence. No sensor access or long job launch."),
    539: (("summarize daily capacity", "make a health report"), "Recomputes daily aggregates from supplied, timestamped operational telemetry."),
    540: (("test mixed workload reliability", "run a reliability check"), "A short CPU-only serialization, digest and SQLite probe. Not a sustained benchmark or foreground impact claim."),
}


def _telemetry(n,data,root):
    records=items(read(root,data.get("samples")),hi=3600)
    previous=-1
    values=[]
    for row in records:
        when=number(row.get("at_ms"),previous+1,2**53,integer=True)
        previous=when
        gpu=number(row.get("gpu"),0,100)
        enc=number(row.get("encoder"),0,100)
        used=number(row.get("ram"),0,100)
        dropped=number(row.get("dropped"),0,100000,integer=True)
        if n==521 and abs(when-number(row.get("encoder_at_ms"),0,2**53,integer=True))>250:
            raise ValueError("GPU and encoder samples must be within 250 ms.")
        values.append((when,gpu,enc,used,dropped))
    if n==521:
        output={"headroom":[{"at_ms":when,"gpu_percent":100-gpu,"encoder_percent":100-enc} for when,gpu,enc,_,_ in values],
                "minimum":100-max(max(r[1],r[2]) for r in values)}
    if n==528:
        cap=number(data.get("gpu_limit"),1,100)
        trace=[]
        quiet=0
        paused=False
        for when,gpu,enc,used,dropped in values:
            high=gpu>=cap or enc>=90 or used>=92 or dropped>0
            quiet=0 if high else quiet+1
            paused=high or (paused and quiet<2)
            trace.append({"at_ms":when,"state":"pause" if paused else "available"})
        output={"trace":trace,"signals_sent":0}
    if n==539:
        daily={}
        for when,gpu,enc,ram,drops in values:
            day=when//86_400_000
            daily.setdefault(day,[]).append((gpu,enc,ram,drops))
        output={"utc_days":[{"day":d,"samples":len(v),"gpu_avg":statistics.fmean(r[0] for r in v),
                  "encoder_peak":max(r[1] for r in v),"ram_peak":max(r[2] for r in v),"dropped":sum(r[3] for r in v)}
                  for d,v in sorted(daily.items())]}
    output["source"]=digest(confined(root,data["samples"]))
    output["live"]=False
    return report(root,output)


def _reserve(data,root):
    keys=("ram_mb","vram_mb","cpu_slots","disk_mb")
    maximum={k:number(data["capacity"].get(k),0,10**9,integer=True) for k in keys}
    available=maximum.copy()
    ledger=[]
    names=set()
    for job in items(data.get("jobs"),hi=64):
        name=label(job.get("id"))
        if name in names:
            raise ValueError("Duplicate reservation key.")
        names.add(name)
        demand={k:number(job.get(k),0,10**9,integer=True) for k in keys}
        ok=all(demand[k]<=available[k] for k in keys)
        if ok:
            available={k:available[k]-demand[k] for k in keys}
        ledger.append({"job":name,"admitted":ok,"remaining":available.copy()})
    return report(root,{"ledger":ledger,"capacity":maximum,"physical_reservations":0})


def _costs(data,root):
    measurements=items(data.get("observations"),2,128)
    by_state={}
    for row in measurements:
        state=row.get("state")
        if state not in ("cold","warm","evict"):
            raise ValueError("Choose cold, warm or evict measurements.")
        by_state.setdefault(state,[]).append(number(row.get("ms"),0,3600000))
    if set(by_state)!={"cold","warm","evict"}:
        raise ValueError("Provide samples for cold start, warm start and eviction.")
    results={key:{"median_ms":statistics.median(v),"n":len(v)} for key,v in by_state.items()}
    return report(root,{"summary":results,"model_started":False})


def _prewarm(data,root):
    from .media_images import load
    cap=number(data.get("max_decoded_bytes"),64,8<<20,integer=True)
    from PIL import Image
    original=source(root,data.get("image"),(".png",".webp",".jpg",".jpeg"),4<<20)
    with Image.open(original,formats=("PNG","JPEG","WEBP")) as probe:
        raw=probe.width*probe.height*4
        if raw>cap:
            raise ValueError("Decoded image exceeds the declared working buffer limit.")
    trials=[]
    for _ in range(2):
        start=time.perf_counter_ns()
        image=load(root,data["image"],pixels=cap//4)
        checksum=hashlib.sha256(image.tobytes()).hexdigest()
        trials.append({"elapsed_ns":time.perf_counter_ns()-start,"decoded_sha256":checksum})
    return report(root,{"library":"Pillow","buffer_bytes":raw,"trials":trials,"resident_service":False})


def _tokens(data,root):
    total=number(data.get("campaign"),1,10**12,integer=True)
    caps={label(k):number(v,0,10**12,integer=True) for k,v in data.get("limits").items()}
    counts={k:0 for k in caps}
    receipts=[]
    for event in items(data.get("requests"),hi=1000):
        job=label(event.get("job"))
        if job not in counts:
            raise ValueError("A request has no registered job budget.")
        qty=sum(number(event.get(kind),0,10**10,integer=True) for kind in ("input","output","cache_read"))
        allowed=counts[job]+qty<=caps[job] and sum(counts.values())+qty<=total
        if allowed:
            counts[job]+=qty
        receipts.append({"job":job,"requested":qty,"approved":allowed})
    return report(root,{"receipts":receipts,"used":counts,"remaining":total-sum(counts.values())})


def _meter(data,root):
    metering=data.get("energy_source")
    if metering not in ("recorded","estimate","synthetic-fixture"):
        raise ValueError("Label the source of the energy measurement.")
    start=number(data.get("start_s"),0,10**11)
    end=number(data.get("end_s"),start+.001,10**11)
    active=number(data.get("accelerator_s"),0,end-start)
    rate=number(data.get("cents_per_kwh"),0,10**6)
    readings=items(data.get("counter_wh"),2,2)
    before=number(readings[0],0,10**10)
    delta=number(readings[1],before,10**10)-before
    return report(root,{"wall_s":end-start,"accelerator_s":active,"watt_hours":delta,"cost_cents":delta*rate/1000,"energy_source":metering})


def _scratch(data,root):
    from scaffold.v4_governance.retention import is_protected
    approved(data)
    now=number(data.get("now"),0,10**12)
    removed,kept=[],[]
    with tempfile.TemporaryDirectory(dir=root,prefix=".owned-") as folder:
        paths={}
        for record in items(data.get("scratch"),hi=32):
            key=label(record.get("id"))
            if key in paths:
                raise ValueError("Duplicate scratch item.")
            # Never use the supplied label as a path and never delete outside this private directory.
            path=target(Path(folder),f"item-{len(paths)}.tmp")
            path.write_bytes(b"local cleanup probe")
            paths[key]=path
            expiry=number(record.get("expires"),0,10**12)
            if expiry<=now and record.get("owned") is True and not is_protected(key):
                path.unlink()
                removed.append(key)
            else:
                kept.append(key)
        if set(kept)!={k for k,p in paths.items() if p.exists()}:
            raise ValueError("Cleanup affected an unintended item.")
    return report(root,{"expired_scratch":removed,"retained_during_probe":kept,"host_changes":0})


def _health(data,root):
    limit=number(data.get("threshold"),1,20,integer=True)
    errors={}
    isolated=set()
    trace=[]
    for r in items(data.get("checks"),hi=500):
        name=label(r.get("route"))
        if type(r.get("ok")) is not bool:
            raise ValueError("Supply boolean health results.")
        errors[name]=0 if r["ok"] else errors.get(name,0)+1
        if errors[name]>=limit:
            isolated.add(name)
        trace.append({"route":name,"consecutive_failures":errors[name],"quarantined":name in isolated})
    return report(root,{"isolated":sorted(isolated),"trace":trace,"external_effects":0})


def _interruption(n,data,root):
    """Close an actual, uncommitted SQLite transaction and recover against the on-disk state."""
    if data.get("fault")!="disconnect":
        raise ValueError("The supported test fault is an isolated transaction disconnect.")
    units=labels(data.get("units"),lo=2,hi=128)
    cutoff=number(data.get("checkpoint"),1,len(units)-1,integer=True)
    with tempfile.TemporaryDirectory(dir=root,prefix=".recover-") as folder:
        path=target(Path(folder),"work.db")
        db=sqlite3.connect(path)
        try:
            db.execute("CREATE TABLE completed (id TEXT PRIMARY KEY, ordinal INTEGER UNIQUE)")
            db.executemany("INSERT INTO completed VALUES (?,?)",[(k,i) for i,k in enumerate(units[:cutoff])])
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO completed VALUES (?,?)",(units[cutoff],cutoff))
        finally:
            db.close()
        restored=sqlite3.connect(path)
        try:
            prior=[row[0] for row in restored.execute("SELECT id FROM completed ORDER BY ordinal")]
            if prior!=units[:cutoff]:
                raise ValueError("Interrupted work altered the last committed checkpoint.")
            for i,key in enumerate(units):
                restored.execute("INSERT OR IGNORE INTO completed VALUES (?,?)",(key,i))
            added=restored.total_changes
            restored.commit()
            final=[r[0] for r in restored.execute("SELECT id FROM completed ORDER BY ordinal")]
            integrity=restored.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            restored.close()
    return report(root,{"prior":prior,"new_rows":added,"final":final,"integrity":integrity,
                        "fault":"SQLite transaction disconnect","operation":n})


def _replicas(data,root):
    approved(data)
    domains=labels(data.get("slots"),lo=2,hi=4)
    lost=label(data.get("unavailable"))
    if lost not in domains:
        raise ValueError("Name one unavailable replica.")
    original=source(root,data.get("file"),(".txt",".json",".png"),2<<20)
    files=[]
    with tempfile.TemporaryDirectory(dir=root,prefix=".replicas-") as folder:
        for i,name in enumerate(domains):
            replica=target(Path(folder),f"copy-{i}.bin")
            replica.write_bytes(original.read_bytes())
            files.append(replica)
        surviving=next(path for name,path in zip(domains,files) if name!=lost)
        restored=target(root,"restored"+original.suffix.lower())
        restored.write_bytes(surviving.read_bytes())
        checksums=[digest(p) for p in files]
    return report(root,{"slots":domains,"unavailable":lost,"sha256":checksums,"physical_domains_verified":False},restored.name)


def chained(events):
    previous="0"*64
    entries=[]
    for i,source_event in enumerate(items(events,hi=500)):
        entry={"index":i,"previous":previous}
        for k in ("operation","verdict","stage"):
            entry[k]=label(source_event.get(k))
        previous=tag(entry)
        entries.append({**entry,"digest":previous})
    return {"events":entries,"head":previous,"raw_fields_excluded":True}


def check_chain(body):
    previous="0"*64
    for i,row in enumerate(body["events"]):
        if (row["index"]!=i or row["previous"]!=previous or
                set(row)!={"index","previous","operation","verdict","stage","digest"}):
            return False
        previous=tag({k:v for k,v in row.items() if k!="digest"})
        if row["digest"]!=previous:
            return False
    return bool(body["events"]) and body["head"]==previous


def _lease(data,root):
    caller=label(data.get("owner"))
    now=number(data.get("now"),0,10**12)
    generation=number(data.get("generation"),1,10**9,integer=True)
    declared=[]
    for row in items(data.get("leases"),hi=50):
        declared.append((label(row["id"]),label(row["owner"]),number(row["generation"],1,10**9,integer=True),
                         number(row["expires"],0,10**12)))
    if len(set(r[0] for r in declared))!=len(declared):
        raise ValueError("Duplicate lease identity.")
    db=sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE lease (id TEXT PRIMARY KEY, owner TEXT, generation INTEGER, expires REAL)")
        db.executemany("INSERT INTO lease VALUES(?,?,?,?)",declared)
        db.execute("DELETE FROM lease WHERE owner=? AND generation=? AND expires<=?",(caller,generation,now))
        kept=[r[0] for r in db.execute("SELECT id FROM lease ORDER BY id")]
    finally:
        db.close()
    return report(root,{"retained":kept,"released":sorted(set(r[0] for r in declared)-set(kept)),"processes_stopped":0})


def _benchmark(data,root):
    steps=number(data.get("iterations"),10,150,integer=True)
    import zlib
    start=time.perf_counter_ns()
    latencies=[]
    db=sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE trial (step INTEGER PRIMARY KEY, block BLOB)")
        for i in range(steps):
            t=time.perf_counter_ns()
            sample=json.dumps({"index":i,"bars":[j*i for j in range(64)]}).encode()
            db.execute("INSERT INTO trial VALUES (?,?)",(i,zlib.compress(sample)))
            decoded=zlib.decompress(db.execute("SELECT block FROM trial WHERE step=?",(i,)).fetchone()[0])
            if hashlib.sha256(decoded).digest()!=hashlib.sha256(sample).digest():
                raise ValueError("Mixed-workload round trip failed.")
            latencies.append(time.perf_counter_ns()-t)
        count=db.execute("SELECT count(*) FROM trial").fetchone()[0]
    finally:
        db.close()
    return report(root,{"iterations":count,"wall_ns":time.perf_counter_ns()-start,"latency_ns":latencies,
                        "peak_ns":max(latencies),"foreground_measured":False})


def run(n,data,root):
    if n in (521,528,539):
        return _telemetry(n,data,root)
    if n==522:
        return _reserve(data,root)
    if n==523:
        return _costs(data,root)
    if n==524:
        return _prewarm(data,root)
    if n==525:
        from .inference import _trial
        roles=items(data.get("roles"),lo=2,hi=2)
        names=labels([role["name"] for role in roles],lo=2,hi=2)
        result=_trial(419,{"prompts":[text(role["task"],700) for role in roles]},root)
        result["roles"]=names
        return report(root,result)
    if n==526:
        return _tokens(data,root)
    if n==527:
        return _meter(data,root)
    if n==529:
        return _scratch(data,root)
    if n==530:
        return _health(data,root)
    if n in (531,537):
        return _interruption(n,data,root)
    if n in (532,534):
        return archive(n,data,root)
    if n==533:
        return _replicas(data,root)
    if n==535:
        return report(root,chained(data.get("events")))
    if n==536:
        return _lease(data,root)
    if n==538:
        psutil=system_metrics()
        temperature=number(data.get("temperature_c"),0,150)
        floor=number(data.get("minimum_ram_mb"),1,10**7)
        maximum=number(data.get("stop_c"),1,150)
        available=psutil.virtual_memory().available//(1<<20)
        return report(root,{"available_ram_mb":available,"temperature_source":"supplied","temperature_c":temperature,
                            "state":"stop" if available<floor or temperature>=maximum else "within limits","started":False})
    if n==540:
        return _benchmark(data,root)
    raise ValueError("Unknown resource operation.")



def verify(n,data,body,files,root):
    if n==525:
        if (body["roles"] != [r["name"] for r in data["roles"]]
                or body["residency"]["servers"] != 1 or body["residency"]["slots"] != 2
                or len(body["answers"]) != 2 or body["total_tokens"] <= 0):
            return False
        answers = [v["content"].strip() for v in body["answers"]]
        if data == example(n, root):
            return "AMBER" in answers[0] and "INDIGO" not in answers[0] and "INDIGO" in answers[1] and "AMBER" not in answers[1]
        return all(answers)
    if n in (521,528,539):
        samples=read(root,data["samples"])
        if body["live"] or body["source"]!=digest(confined(root,data["samples"])):
            return False
        if n==521:
            return (len(body["headroom"])==len(samples) and all(measure["gpu_percent"]+row["gpu"]==100
                    and measure["encoder_percent"]+row["encoder"]==100 for measure,row in zip(body["headroom"],samples)))
        if n==528:
            return (not body["signals_sent"] and len(body["trace"])==len(samples)
                    and [r["state"] for r in body["trace"]]==data.get("reference",[r["state"] for r in body["trace"]]))
        for entry in body["utc_days"]:
            rows=[r for r in samples if r["at_ms"]//86400000==entry["day"]]
            if (entry["samples"]!=len(rows) or not math.isclose(entry["gpu_avg"],sum(r["gpu"] for r in rows)/len(rows))
                    or entry["encoder_peak"]!=max(r["encoder"] for r in rows) or entry["ram_peak"]!=max(r["ram"] for r in rows)
                    or entry["dropped"]!=sum(r["dropped"] for r in rows)):
                return False
        return sum(r["samples"] for r in body["utc_days"])==len(samples)
    if n==522:
        available=data["capacity"].copy()
        for entry,job in zip(body["ledger"],data["jobs"]):
            fits=all(job[k]<=v for k,v in available.items())
            if fits:
                available={k:v-job[k] for k,v in available.items()}
            if entry["admitted"]!=fits or available!=entry["remaining"]:
                return False
        return len(body["ledger"])==len(data["jobs"]) and not body["physical_reservations"]
    if n==523:
        return not body["model_started"] and all(body["summary"][k]["median_ms"]==statistics.median(
            r["ms"] for r in data["observations"] if r["state"]==k) for k in ("cold","warm","evict"))
    if n==524:
        from PIL import Image
        with Image.open(confined(root,data["image"])) as picture:
            token=hashlib.sha256(picture.convert("RGBA").tobytes()).hexdigest()
        return (body["buffer_bytes"]<=data["max_decoded_bytes"] and len(body["trials"])==2 and
                all(trial["decoded_sha256"]==token and trial["elapsed_ns"]>0 for trial in body["trials"]))
    if n==526:
        totals={k:0 for k in data["limits"]}
        for request,item in zip(data["requests"],body["receipts"]):
            k=request["job"]
            amount=request["input"]+request["output"]+request["cache_read"]
            allowed=amount<=min(data["limits"][k]-totals[k],data["campaign"]-sum(totals.values()))
            if item["approved"]!=allowed or item["requested"]!=amount:
                return False
            if allowed:
                totals[k]+=amount
        return body["used"]==totals and body["remaining"]+sum(totals.values())==data["campaign"]
    if n==527:
        delta=data["counter_wh"][1]-data["counter_wh"][0]
        return (body["wall_s"]==data["end_s"]-data["start_s"] and body["accelerator_s"]==data["accelerator_s"]
                and body["energy_source"]==data["energy_source"] and math.isclose(body["cost_cents"],delta/1000*data["cents_per_kwh"]))
    if n==529:
        from scaffold.v4_governance.retention import is_protected
        expired={r["id"] for r in data["scratch"] if r["owned"] and r["expires"]<=data["now"] and not is_protected(r["id"])}
        return expired==set(body["expired_scratch"]) and not body["host_changes"] and not list(root.glob(".owned-*"))
    if n==530:
        return (body["isolated"]==data.get("reference",body["isolated"]) and not body["external_effects"]
                and all(not r["quarantined"] or r["route"] in body["isolated"] for r in body["trace"]))
    if n in (531,537):
        return body["integrity"]=="ok" and body["prior"]==data["units"][:data["checkpoint"]] and body["final"]==data["units"] and body["new_rows"]==len(data["units"])-data["checkpoint"]
    if n in (532,534):
        return check_archive(n,data,body,files,root)
    if n==533:
        expected=digest(confined(root,data["file"]))
        return (not body["physical_domains_verified"] and body["sha256"]==[expected]*len(data["slots"])
                and digest(confined(root,files[0]))==expected)
    if n==535:
        return check_chain(body) and len(body["events"])==len(data["events"])
    if n==536:
        return not body["processes_stopped"] and set(body["released"])=={r["id"] for r in data["leases"]
                if r["owner"]==data["owner"] and r["generation"]==data["generation"] and r["expires"]<=data["now"]}
    if n==538:
        available=body["available_ram_mb"]
        capacity=system_metrics().virtual_memory().total//(1<<20)
        stop=data["temperature_c"]>=data["stop_c"] or available<data["minimum_ram_mb"]
        return (not files and type(available) is int and 0<=available<=capacity
                and body["temperature_c"]==data["temperature_c"] and body["temperature_source"]=="supplied"
                and body["state"]==("stop" if stop else "within limits") and body["started"] is False)
    if n==540:
        return (len(body["latency_ns"])==body["iterations"]==data["iterations"] and body["peak_ns"]==max(body["latency_ns"])
                and 0<sum(body["latency_ns"])<=body["wall_ns"] and not body["foreground_measured"])
    return False


def example(n,root):
    if n in (521,528,539):
        rows=[{"at_ms":i*1000,"encoder_at_ms":i*1000+20,"gpu":load,"encoder":48,"ram":70,"dropped":0}
              for i,load in enumerate([31,85,61,44])]
        return {"samples":put(root,"telemetry.json",rows),"gpu_limit":80,"reference":["available","pause","pause","available"]}
    if n==524:
        from PIL import Image
        from .media_images import save
        return {"image":save(root,"warmup.png",Image.new("RGB",(64,48),"#217891")),"max_decoded_bytes":65536}
    if n in (531,537):
        return {"units":["input","compose","review","export"],"checkpoint":2,"fault":"disconnect"}
    if n in (532,534):
        return {"authorized":True,"files":sample_files(root)}
    if n==533:
        return {"authorized":True,"slots":["left","right"],"unavailable":"left","file":sample_files(root)[0]}
    return {
        522:{"capacity":{"ram_mb":128,"vram_mb":0,"cpu_slots":2,"disk_mb":500},
             "jobs":[{"id":name,"ram_mb":ram,"vram_mb":0,"cpu_slots":1,"disk_mb":60} for name,ram in (("a",64),("b",90),("c",32))]},
        523:{"observations":[{"state":state,"ms":ms} for state,ms in (("warm",10),("cold",90),("evict",12),("cold",110))]},
        525:{"roles":[{"name":name,"task":"Repeat only this word in capitals: "+word}
                      for name,word in [("editor","AMBER"),("reviewer","INDIGO")]]},
        526:{"campaign":110,"limits":{"a":90,"b":50},"requests":[
            {"job":k,"input":i,"output":o,"cache_read":c} for k,i,o,c in (("a",35,30,15),("a",5,3,4),("b",10,15,5),("b",1,1,1))]},
        527:{"energy_source":"synthetic-fixture","counter_wh":[100,125],"start_s":5,"end_s":305,"accelerator_s":120,"cents_per_kwh":14},
        529:{"authorized":True,"now":10,"scratch":[{"id":name,"owned":own,"expires":expires} for name,own,expires in
            (("early",True,5),("later",True,12),("foreign",False,3),("b2",True,2))]},
        530:{"threshold":2,"checks":[{"route":"local","ok":False},{"route":"second","ok":True},{"route":"local","ok":False}],"reference":["local"]},
        535:{"events":[{"operation":"resize","verdict":"allow","stage":"preview","raw":"synthetic unlogged data"},
                        {"operation":"write","verdict":"deny","stage":"commit","arguments":{"private":"synthetic unlogged data"}}]},
        536:{"now":20,"owner":"demo","generation":2,"leases":[
            {"id":name,"owner":owner,"generation":generation,"expires":until} for name,owner,generation,until in
            (("a","demo",2,10),("b","other",2,3),("c","demo",3,3),("d","demo",2,42))]},
        538:{"temperature_c":82,"stop_c":78,"minimum_ram_mb":128},
        540:{"iterations":24},
    }[n]


TOOLS = pack(SPECS,run,example,verify)
