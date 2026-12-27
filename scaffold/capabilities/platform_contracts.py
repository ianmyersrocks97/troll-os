"""Local HIVE task contracts, receipts, recovery, typed bindings and portable artifacts."""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
import threading
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from .buildkit import offline_env
from .core import Blocked, confined
from .media_base import digest, items, number, source, target, text
from .platform_base import approved, archive, check_archive, label, labels, pack, put, read, report, sample_files, tag
from .process_lease import captured

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    501: (("check installed runtimes", "find the python runtime"), "Version and executable verification for the active Python interpreter only. No PATH or network inventory."),
    502: (("resolve an intent", "build a typed task contract"), "Harmonia-validated photo resizing and procedural rose illustration or animation requests. No automatic invocation."),
    503: (("build a tool manifest", "validate a local tool manifest"), "Create a validated manifest for a registered local HIVE capability. Does not publish externally."),
    504: (("invoke an approved mcp tool", "list local mcp tools"), "Pinned in-process MCP tool descriptor, request and result validation for a read-only text count. No remote transport."),
    505: (("check interface versions", "negotiate a compatible version"), "Explicit input and output kinds with PEP 440 compatibility ranges."),
    506: (("normalize a table artifact", "convert a csv table to json"), "Round-trip UTF-8 CSV tables through structured JSON. Cells remain strings."),
    507: (("resolve a local artifact", "verify an artifact reference"), "Verify a local content address and owner against an explicitly supplied inventory. No remote access."),
    508: (("order a workflow", "build a task graph"), "Typed, capacity-checked graph for supplied tasks. No dispatch."),
    509: (("bind workflow outputs", "connect typed task inputs"), "Validated typed bindings over a supplied task graph and locally owned artifacts."),
    510: (("resume a local pipeline", "resume a stopped workflow"), "Checkpoint and resume an isolated text transformation pipeline with durable, create-once records."),
    511: (("deduplicate task submissions", "test idempotent receipts"), "Uses HIVE's durable receipt writer on an isolated set of submissions. No external effect."),
    512: (("cancel a local worker", "test task cancellation"), "Controlled cancellation and cleanup of an owned cooperative worker. No host process control."),
    513: (("select a fallback route", "choose a compatible engine"), "Chooses an explicitly healthy local route with matching input, output and acceptance contract."),
    514: (("compare cli and api requests", "test a local command interface"), "Typed argument vector and in-process API for the same count operation. No shell or listening API."),
    515: (("preview an accessibility action", "review desktop selectors"), "Single exact role and label in an exported accessibility tree. Local draft state only."),
    516: (("preview a browser action", "review a web form selector"), "Exact approved origin and semantic form field on a supplied page snapshot. No browser launch or submission."),
    517: (("draft a form", "populate fields for review"), "Explicit non-secret field mapping to a draft. Never submits."),
    518: (("seek a local recording", "preview an audio library"), "Seek and decode an authorized local recording into a bounded WAV preview. No streaming endpoint."),
    519: (("reconcile offline files", "review device sync conflicts"), "Hashes selected local exports from two authorized sources and preserves divergent copies. No device connection."),
    520: (("export a portable bundle", "verify a portable data archive"), "Archive selected, authorized files with a separate restore check. No live profile or credential export."),
}


def _entry(identifier, role="plan"):
    from scaffold.harmonia.registry import validate_registry_entry
    return validate_registry_entry({"id":label(identifier),"role_id":label(role),"data_class_max":"P0",
        "emits_provenance":True,"handsfree_level":"H1","interruption_class":"batch","risk_tier":0})


def _proposal(data,root):
    from scaffold.harmonia.membrane import validate_proposal
    from .media_images import COLORS
    request=text(data.get("request")).casefold().rstrip(".")
    resize=re.fullmatch(r"resize (?:my |the )?(?:image|photo) to (\d{1,4}) (?:pixels|px)",request)
    rose=re.fullmatch(r"(draw|paint|create|animate|make) (?:a )?([a-z]+) rose(?: with (\d{1,2}) petals)?( bloom)?",request)
    if resize:
        value=number(int(resize[1]),16,4096,integer=True)
        source(root,data.get("image"),(".png",".jpg",".jpeg",".webp"))
        name="HIVE-242"
        args={"image":data["image"],"long_edge":value}
    elif rose and rose[2] in COLORS:
        count=number(int(rose[3] or 15),5,32,integer=True)
        name="HIVE-315" if rose[1]=="animate" or rose[4] else "HIVE-253"
        args={"prompt":f"{rose[2]} rose with {count} petals"}
    else:
        raise ValueError("Choose a supported resize or rose request with valid parameters.")
    payload={"capability":name,"args":args}
    draft=validate_proposal({"id":"proposal."+tag(payload)[:16],"source":"hive","kind":"show",
        "interruption_class":"batch","risk_tier":0,"data_class":"P0","payload":payload,
        "provenance":{"rule_id":"local.intent","why_plain":"Review the resolved local creation request.","signals":[]},
        "overrides":["stop"]})
    return report(root,{"proposal":draft,"invoked":False})


def _manifest(data,root):
    from .operations import get_tool, reference
    tool=get_tool(data.get("id"))
    if tool.number not in (242,253,315,354):
        raise ValueError("Select a supported creation or caption interface.")
    descriptor=_entry(tool.id,"image" if tool.number in (242,253) else "craft")
    descriptor.update(entrypoint=reference(tool),aliases=list(tool.aliases),scope=tool.scope,limits=tool.limits)
    return report(root,{"manifest":descriptor,"sha256":tag(descriptor),"published":False})


def _count(value):
    raw=text(value,1200)
    return {"words":len(raw.split()),"characters":len(raw)}


def _mcp(data,root):
    from mcp import types
    from scaffold.harmonia.egress import check_egress
    descriptor=types.Tool(name="hive.word_count",description="Count words in a local string.",
        inputSchema={"type":"object","additionalProperties":False,"required":["text"],
                     "properties":{"text":{"type":"string","minLength":1,"maxLength":1200}}})
    inventory=types.ListToolsResult(tools=[descriptor])
    requested=data.get("tool")
    if requested!=descriptor.name or data.get("allow_local") is not True:
        raise Blocked("Only the pinned, read-only local word count is available.")
    params=data.get("arguments")
    if not isinstance(params,dict) or set(params)!={"text"}:
        raise ValueError("Supply a text argument only.")
    call=types.CallToolRequest(method="tools/call",params={"name":requested,"arguments":params})
    registry=_entry(call.params.name)
    check_egress(call.params.name,"P0",is_local=True,offline_switch=True)
    result=_count(call.params.arguments["text"])
    answer=types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(result))])
    return report(root,{"registry":registry,"available":[tool.name for tool in inventory.tools],
                        "transport":"in-process","result":json.loads(answer.content[0].text)})


def _select(n,data,root):
    from packaging.specifiers import SpecifierSet
    from packaging.version import Version
    if n==505:
        accepted=SpecifierSet(text(data.get("range"),64))
        contract=label(data.get("interface"))
        compatible=[Version(text(row["version"],32)) for row in items(data.get("versions"),hi=32)
                    if row.get("interface")==contract and Version(text(row["version"],32)) in accepted]
        if not compatible:
            raise Blocked("No compatible local interface version.")
        return report(root,{"interface":contract,"version":str(max(compatible))})
    contract=[label(v) for v in items(data.get("contract"),3,3)]
    routes=items(data.get("routes"),hi=16)
    for row in routes:
        if row.get("ready") is True and row.get("local") is True and row.get("contract")==contract:
            return report(root,{"chosen":label(row["id"]),"contract":contract,"invoked":False})
    raise Blocked("No healthy local route satisfies the supplied acceptance contract.")


def _csv(data,root):
    path=source(root,data.get("table"),(".csv",),256<<10)
    with path.open("r",encoding="utf-8-sig",newline="") as stream:
        table=list(csv.reader(stream,strict=True))
    if not 2<=len(table)<=1001 or not 1<=len(table[0])<=64 or any(len(row)!=len(table[0]) for row in table):
        raise ValueError("Use a rectangular table with one header and up to 1,000 data rows.")
    header=labels(table[0])
    records=[dict(zip(header,row)) for row in table[1:]]
    return report(root,{"columns":header,"count":len(records),"source":digest(path)},put(root,"normalized.json",records))


def _resolve(data,root):
    approved(data)
    owner=label(data.get("owner"))
    expected=data.get("sha256")
    if not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected):
        raise ValueError("Supply a full SHA-256 artifact reference.")
    index=read(root,data.get("index"))
    matches=[row for row in items(index,hi=128) if row.get("owner")==owner and row.get("sha256")==expected]
    if len(matches)!=1:
        raise Blocked("No unique artifact is attributed to the selected local owner.")
    name=matches[0]["file"]
    path=source(root,name)
    if digest(path)!=expected:
        raise ValueError("The artifact does not match its recorded digest.")
    return report(root,{"owner":owner,"file":name,"sha256":expected,"size":path.stat().st_size})


def _graph(n,data,root):
    budget=number(data.get("capacity"),1,65536,integer=True)
    graph,outputs,bindings={},{},[]
    tasks=items(data.get("tasks"),hi=64)
    for row in tasks:
        name=label(row.get("id"))
        if name in graph:
            raise ValueError("Duplicate task ID.")
        number(row.get("memory"),1,budget,integer=True)
        outputs[name]=label(row.get("output"))
        graph[name]=[]
        for port in items(row.get("inputs",[]),0,32):
            upstream=label(port.get("from"))
            graph[name].append(upstream)
            bindings.append({"from":upstream,"to":name,"type":label(port.get("type"))})
    for edge in bindings:
        if outputs.get(edge["from"])!=edge["type"]:
            raise ValueError("Missing upstream task or incompatible input type.")
        if n==509:
            mapping=data.get("artifacts",{})
            artifact=mapping.get(edge["from"])
            allowed={"text":(".txt",),"table":(".csv",),"record":(".json",),"image":(".png",)}
            if edge["type"] not in allowed:
                raise ValueError("Use supported local artifact types.")
            path=source(root,artifact,allowed[edge["type"]],4<<20)
            if edge["type"]=="record":
                read(root,artifact)
            elif edge["type"]=="image":
                from .media_images import load
                load(root,artifact)
            else:
                path.read_text(encoding="utf-8")
            edge.update(file=artifact,sha256=digest(path))
    try:
        order=list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError("The task graph contains a dependency cycle.") from exc
    return report(root,{"order":order,"bindings":bindings,"max_memory":max(t["memory"] for t in tasks),"parallelism":1})


def _receipt(n,data,root):
    from scaffold.durable.receipt_effect import write_once,validate_file
    name=label(data.get("job"))
    document=text(data.get("input"),1200)
    receipt={"work_id":name,"status":"PASS","routes_used":["local.word_count"],"input_digest":tag(document),
             "usage":{"characters":len(document)},"verdict":_count(document)}
    path=target(root,"checkpoint.json")
    if n==511:
        executions=[write_once(path,receipt) for _ in range(number(data.get("submissions"),2,16,integer=True))]
        valid,reason,stored=validate_file(path,name)
        if not valid or stored!=receipt:
            raise ValueError("The written receipt failed validation.")
        return report(root,{"submissions":executions,"writes":executions.count("created")},path.name)
    if data.get("stages")!=["word_count","average_length"]:
        raise ValueError("Use the supported two-stage document measurement workflow.")
    write_once(path,receipt)
    # Restore the first result from disk. The second phase never executes the first effect again.
    valid,reason,prior=validate_file(path,name)
    if not valid or prior["input_digest"]!=tag(document):
        raise ValueError("No valid checkpoint for this input.")
    words=prior["verdict"]["words"]
    avg=sum(map(len,document.split()))/words
    return report(root,{"restored":"word_count","completed":"average_length","mean":avg,"writes":1},path.name)


def _cancel(data,root):
    if data.get("cancel") is not True:
        raise ValueError("The bounded worker probe requires a cancellation request.")
    ready,stop,finished=threading.Event(),threading.Event(),threading.Event()
    with tempfile.TemporaryDirectory(dir=root,prefix=".cancel-") as folder:
        path=target(Path(folder),"scratch.txt")
        def work():
            try:
                with path.open("x",encoding="ascii") as stream:
                    stream.write("active")
                    stream.flush()
                    ready.set()
                    stop.wait(3.)
            finally:
                finished.set()
        thread=threading.Thread(target=work,daemon=True)
        thread.start()
        try:
            if not ready.wait(3.):
                raise Blocked("The isolated worker did not become ready.")
        finally:
            stop.set()
            thread.join(3.)
        if thread.is_alive() or not finished.is_set():
            raise Blocked("Worker stop was not confirmed.")
    return report(root,{"stop_acknowledged":True,"scratch_removed":not path.exists(),"processes_signalled":0})


def _cli(data,root):
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            raise ValueError("Use the local count argument vector.")
    parser=Parser(prog="hive-count",add_help=False,allow_abbrev=False)
    parser.add_argument("--text",required=True)
    args=items(data.get("argv"),2,2)
    if not all(isinstance(arg,str) for arg in args):
        raise ValueError("Choose a typed argument vector.")
    cli=_count(parser.parse_args(args).text)
    api=_count(data.get("body",{}).get("text"))
    if cli!=api or args[1]!=data["body"]["text"]:
        raise ValueError("The local API and argument vector must describe the same request.")
    return report(root,{"cli":cli,"api":api,"listener":False})


def _draft(n,data,root):
    approved(data)
    if n==517:
        record=read(root,data.get("record"))
        fields={}
        for field,source_key in items(data.get("mapping"),hi=12):
            if source_key not in ("title","category","notes","color") or field not in ("title","category","summary","color") or field in fields:
                raise ValueError("Use distinct, approved descriptive fields.")
            fields[field]=text(record.get(source_key),240)
        return report(root,{"draft":fields,"review":True,"submitted":False})
    if n==516:
        from .platform_policy import _origin
        origin=text(data.get("origin"),160)
        _origin(origin,base=True)
        if origin!=data.get("approved_origin"):
            raise Blocked("Only an exact, approved HTTPS origin is accepted for this offline preview.")
    fields=items(read(root,data.get("snapshot")),hi=64)
    name=text(data.get("label"),64)
    matches=[r for r in fields if r.get("role")=="textbox" and r.get("label")==name]
    if len(matches)!=1 or matches[0].get("editable") is not True or matches[0].get("kind")!="plain":
        raise Blocked("Select a unique, editable non-secret text field from the approved snapshot.")
    prior=matches[0].get("value","")
    edited=text(data.get("value"),160)
    return report(root,{"selector":{"role":"textbox","label":name},"previous_digest":tag(prior),
                        "draft_value":edited,"submitted":False,"host_modified":False})


def _seek(data,root):
    from .media_audio import sound,write_sound
    approved(data)
    samples,sr=sound(root,data.get("track"))
    start=number(data.get("start"),0,len(samples)/sr)
    end=number(data.get("end"),start+.01,min(len(samples)/sr,start+30))
    a,b=round(start*sr),round(end*sr)
    clip=write_sound(root,"preview.wav",samples[a:b],sr)
    return report(root,{"sample_range":[a,b],"rate":sr,"stream_opened":False},clip)


def _sync(data,root):
    approved(data)
    aliases=labels(data.get("peers"),lo=2,hi=2)
    paths=[source(root,name,(".txt",".json",".csv"),2<<20) for name in items(data.get("copies"),2,2)]
    hashes=[digest(p) for p in paths]
    names=[]
    for i,path in enumerate(paths):
        if i and hashes[0]==hashes[1]:
            continue
        dest=target(root,f"copy-{i+1}"+path.suffix.lower())
        with dest.open("xb") as stream:
            stream.write(path.read_bytes())
        names.append(dest.name)
    return report(root,{"peers":aliases,"digests":hashes,"conflict":len(set(hashes))>1,"sent":False},*names)


def run(n,data,root):
    if n==501:
        if data.get("runtime")!="python":
            raise ValueError("This probe is limited to the active Python runtime.")
        binary=Path(sys.executable).resolve(strict=True)
        with tempfile.TemporaryDirectory(dir=root,prefix=".runtime-") as folder:
            try:
                output=captured([binary,"-I","-S","-B","--version"],folder,offline_env(folder),10,
                                max_mib=256,max_processes=4)
            except InterruptedError:
                raise
            except (OSError,subprocess.TimeoutExpired) as exc:
                raise Blocked("The active interpreter health check could not complete.") from exc
        if output.returncode:
            raise Blocked("The active interpreter did not pass its health check.")
        return report(root,{"runtime":"python","version":output.stdout.decode("ascii").strip(),"sha256":digest(binary)})
    if n==502:
        return _proposal(data,root)
    if n==503:
        return _manifest(data,root)
    if n==504:
        return _mcp(data,root)
    if n in (505,513):
        return _select(n,data,root)
    if n==506:
        return _csv(data,root)
    if n==507:
        return _resolve(data,root)
    if n in (508,509):
        return _graph(n,data,root)
    if n in (510,511):
        return _receipt(n,data,root)
    if n==512:
        return _cancel(data,root)
    if n==514:
        return _cli(data,root)
    if n in (515,516,517):
        return _draft(n,data,root)
    if n==518:
        return _seek(data,root)
    if n==519:
        return _sync(data,root)
    if n==520:
        return archive(n,data,root)
    raise ValueError("Unknown contract operation.")



def verify(n,data,body,files,root):
    if n==501:
        return body["version"].startswith("Python "+sys.version.split()[0]) and body["sha256"]==digest(Path(sys.executable))
    if n==502:
        from scaffold.harmonia.membrane import validate_proposal
        proposal=validate_proposal(body["proposal"])
        return (not body["invoked"] and proposal["kind"]=="show" and
                proposal["payload"]["capability"]==data.get("expected_id",proposal["payload"]["capability"]))
    if n==503:
        from .operations import get_tool,reference
        doc=body["manifest"]
        return not body["published"] and doc["entrypoint"]==reference(get_tool(data["id"])) and tag(doc)==body["sha256"]
    if n in (504,514):
        raw=data["arguments"]["text"] if n==504 else data["body"]["text"]
        expected={"words":len(re.findall(r"\S+",raw)),"characters":len(raw.strip())}
        if n==504:
            return body["result"]==expected and data["tool"] in body["available"] and body["transport"]=="in-process"
        return body["cli"]==body["api"]==expected and not body["listener"]
    if n==505:
        from packaging.specifiers import SpecifierSet
        from packaging.version import Version
        possible=[Version(v["version"]) for v in data["versions"] if v["interface"]==data["interface"] and Version(v["version"]) in SpecifierSet(data["range"])]
        return body["version"]==str(max(possible))
    if n==506:
        result=read(root,files[0])
        with confined(root,data["table"]).open("r",encoding="utf-8-sig",newline="") as stream:
            rows=list(csv.DictReader(stream))
        return result==rows and body["count"]==len(rows) and body["source"]==digest(confined(root,data["table"]))
    if n==507:
        return (data["owner"]==body["owner"] and digest(confined(root,body["file"]))==body["sha256"]==data["sha256"]
                and body["size"]==confined(root,body["file"]).stat().st_size)
    if n in (508,509):
        order=body["order"]
        if len(order)!=len(data["tasks"]) or set(order)!={t["id"] for t in data["tasks"]} or body["max_memory"]>data["capacity"]:
            return False
        expected={(p["from"],t["id"],p["type"]) for t in data["tasks"] for p in t.get("inputs",[])}
        actual={(e["from"],e["to"],e["type"]) for e in body["bindings"]}
        return (expected==actual and all(order.index(a)<order.index(b) for a,b,_ in actual)
                and (n!=509 or all(e["sha256"]==digest(confined(root,data["artifacts"][e["from"]])) for e in body["bindings"])))
    if n in (510,511):
        from scaffold.durable.receipt_effect import validate_file
        document=text(data.get("input"),1200)
        ok,_,stored=validate_file(confined(root,files[0]),label(data.get("job")))
        if (not ok or stored["input_digest"]!=tag(document) or body["writes"]!=1
                or stored["verdict"]!=_count(document) or stored["usage"]!={"characters":len(document)}):
            return False
        if n==511:
            return body["submissions"]==["created"]+["exists_identical"]*(data["submissions"]-1)
        return body["mean"]==sum(map(len,document.split()))/len(document.split())
    if n==512:
        return body["stop_acknowledged"] and body["scratch_removed"] and not list(root.glob(".cancel-*"))
    if n==513:
        return not body["invoked"] and body["chosen"]==next(row["id"] for row in data["routes"] if row["ready"] and row["local"] and row["contract"]==data["contract"])
    if n in (515,516):
        original=next(r for r in read(root,data["snapshot"]) if r["label"]==data["label"])
        return (body["previous_digest"]==tag(original.get("value","")) and not body["submitted"] and not body["host_modified"]
                and body["draft_value"]==data["value"].strip())
    if n==517:
        record=read(root,data["record"])
        return body["review"] and not body["submitted"] and body["draft"]=={k:record[src].strip() for k,src in data["mapping"]}
    if n==518:
        import numpy as np
        from .media_audio import sound
        original,sr=sound(root,data["track"])
        preview,new_rate=sound(root,files[0])
        return sr==new_rate and not body["stream_opened"] and np.allclose(preview,original[round(data["start"]*sr):round(data["end"]*sr)],atol=.0001)
    if n==519:
        inputs={digest(confined(root,v)) for v in data["copies"]}
        return not body["sent"] and body["conflict"]==(len(inputs)>1) and {digest(confined(root,v)) for v in files}==inputs
    if n==520:
        return check_archive(n,data,body,files,root)
    return False


def example(n,root):
    if n==506:
        path=target(root,"data.csv")
        path.write_text('item,notes\n001,"calm, green"\n002,"stone"\n',encoding="utf-8")
        return {"table":path.name}
    if n==507:
        name=sample_files(root)[0]
        sha=digest(confined(root,name))
        row={"owner":"demo","file":name,"sha256":sha}
        return {"owner":"demo","sha256":sha,"index":put(root,"index.json",[row]),"authorized":True}
    if n in (508,509):
        jobs=[{"id":"read","memory":32,"output":"text"},
              {"id":"count","memory":64,"output":"record","inputs":[{"from":"read","type":"text"}]}]
        args={"tasks":jobs[::-1],"capacity":128}
        if n==509:
            args.update(artifacts={"read":sample_files(root)[0]})
        return args
    if n in (515,516):
        field={"role":"textbox","kind":"plain","label":"Title","editable":True,"value":"Draft"}
        return {"snapshot":put(root,"field.json",[field]),"authorized":True,"label":"Title","value":"Orchard",
                "origin":"https://workshop.invalid","approved_origin":"https://workshop.invalid"}
    if n==517:
        return {"authorized":True,"record":put(root,"brief.json",{"title":"Garden","notes":"Color study"}),
                "mapping":[["title","title"],["summary","notes"]]}
    if n==518:
        from .media_audio import example as audio_example
        return {"track":audio_example(324,root)["audio"],"start":.25,"end":.75,"authorized":True}
    if n in (519,520):
        names=sample_files(root)
        if n==519:
            return {"authorized":True,"peers":["east","west"],"copies":names}
        return {"authorized":True,"files":names}
    return {
        501:{"runtime":"python"},
        502:{"request":"Animate a blue rose with 21 petals","expected_id":"HIVE-315"},
        503:{"id":"HIVE-253"},
        504:{"tool":"hive.word_count","arguments":{"text":"Run the caption checks"},"allow_local":True},
        505:{"range":">=1.3,<2","interface":"image-v1","versions":[{"interface":"image-v1","version":"1.4"},
             {"interface":"image-v1","version":"2.0"},{"interface":"audio-v1","version":"1.9"}]},
        510:{"job":"demo-restart","input":"Orchard lighting review","stages":["word_count","average_length"]},
        511:{"job":"demo-repeat","input":"Independent render","submissions":3},
        512:{"cancel":True},
        513:{"contract":["png","png","resize-v1"],"routes":[
            {"id":"offline","ready":False,"local":True,"contract":["png","png","resize-v1"]},
            {"id":"incompatible","ready":True,"local":True,"contract":["png","jpeg","resize-v1"]},
            {"id":"verified","ready":True,"local":True,"contract":["png","png","resize-v1"]}]},
        514:{"argv":["--text","Local demo"],"body":{"text":"Local demo"}},
    }[n]


TOOLS = pack(SPECS,run,example,verify)
