"""Literal owner requests, both with and without an operation number."""
from __future__ import annotations

import base64
import hashlib
import json
import zipfile

import pytest

from scaffold.capabilities import app_tools, platform_tools
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.platform_language import ActionError, parse
from scaffold.coordinator import operation_intent

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = {t.number:t for family in (app_tools,platform_tools) for t in family.TOOLS}
FILES = ["notes.txt","design.json"]
EVENTS = ["events.json"]
STATS = ["telemetry.json"]
LOCAL = "I authorize local processing, "
CONSENT = "I consent to local processing, "
VIEWS = [f"{side}-{i}.png" for i in range(4) for side in ("left","right")]
INDEXED = b"Orchard lighting plan\n"
DIGEST = hashlib.sha256(INDEXED).hexdigest()
# Public verification fixture from platform_policy.example(549). No private key is stored.
SIGNED_TEXT = b"Orchard release proof\n"
PUBLIC_BYTES = bytes.fromhex("3973686d46ee0d39051f7a1a77289c25288a2d34fa4a94fcdad8b62ade35b5e9")
SIGNATURE = bytes.fromhex("9df4bd3865ff585175d7243825edb8ea13a29cfab200be50257a5679b8781ad5"
                          "00a66a4803951ee7f5e30ad3c3db21ac05864c5b37bcf968742992a126cae40e")
ART_DIGEST = hashlib.sha256(SIGNED_TEXT).hexdigest()
PUBLIC_DIGEST = hashlib.sha256(PUBLIC_BYTES).hexdigest()
# Known inputs for an unsigned test manifest of the bundled scale template.
REVISION = "4e8b364e04c9e0b00c0a3077d461525cdc792d95"
PREVIOUS = "3a9f74b657445f50bc63d54c147a3957630a8b55675a857a21a818eb34bf2733"

CASES = [
    (201,"TEE, make a command-line calculator that multiplies a number by four and subtracts one",[],
     {"template":"scale","multiplier":4,"offset":-1}),
    (202,"Create a desktop calculator that doubles the input and adds five",[],
     {"template":"scale","multiplier":2,"offset":5}),
    (203,"Build a Windows executable that triples a number and adds two",[],{"template":"scale","multiplier":3,"offset":2}),
    (204,"Build a portable Windows installer for 4x - 3",[],{"template":"scale","multiplier":4,"offset":-3}),
    (205,"I authorize this local build, build an unsigned Android offline receipt APK targeting API 35",[],
     {"preset":"offline-receipt","api":35,"authorized":True,"unsigned":True}),
    (207,LOCAL+"inspect my unsigned Android offline receipt APK",["input.apk"],
     {"api":35,"unsigned":True,"preset":"offline-receipt","apk":"input.apk","authorized":True}),
    (208,LOCAL+"package my mobile scale page for 3x + 2 as an unsigned Android APK",["mobile.html"],
     {"page":"mobile.html","api":35,"unsigned":True,"authorized":True,"multiplier":3,"offset":2}),
    (209,LOCAL+'export a reminder file "Open the workshop" with id Studio starting 2030-03-09 08:00 America/Los_Angeles for 20 minutes every 1 day for 3 times with an alert 15 minutes before',
     [],{"authorized":True,"id":"Studio","title":"Open the workshop","zone":"America/Los_Angeles","count":3,"lead_minutes":15}),
    (210,LOCAL+"simulate media permission changes: camera granted; microphone denied; microphone granted; camera revoked",[],
     {"authorized":True,"targets":["camera","microphone"],"events":[["camera","granted"],["microphone","denied"],["microphone","granted"],["camera","revoked"]]}),
    (211,LOCAL+'create a local SQLite notes database with strictly newer revisions: A "Early"; A revision 2 "Ready"; A revision 2 "Alternate"',[],
     {"authorized":True,"existing":[{"id":"A","title":"Early"}],"pending":[{"id":"A","revision":2,"title":"Ready"},{"id":"A","revision":2,"title":"Alternate"}]}),
    (212,LOCAL+f"prepare an unsigned scale update version 2.1.0 at revision {REVISION} for 4x + 5 replacing version 1.0.0 for 2x + 1 with SHA256 {PREVIOUS}",[],
     {"phase":"prepare","version":"2.1.0","authorized":True,"previous":{"template":"scale","multiplier":2,"offset":1,"version":"1.0.0","sha256":PREVIOUS}}),
    (213,"Make a responsive calculator mockup using my layout for 7x - 4",["mockup.json"],{"mockup":"mockup.json","multiplier":7,"offset":-4}),
    (214,"Create a mobile calculator from my desktop scale specification",["desktop.json"],{"desktop":"desktop.json"}),
    (215,"Check this mobile scale page for 3x + 2 at 360x740 and 1024x820",["input.html"],
     {"page":"input.html","viewports":[[360,740],[1024,820]],"template":"scale","multiplier":3,"offset":2}),
    (216,"Fix invalid integer handling in the HIVE calculator template for 9x - 6",[],
     {"fixture":True,"operation":"read_integer","error":"ValueError","template":"scale","multiplier":9,"offset":-6}),
    (217,"Create a local color classifier with classes: Ocean #006080 and #008899; Sunset #ffa616 and #fa8119; validation: Ocean #047781; Sunset #ff8d31",[],
     {"samples":[{"class":"Ocean","color":"#006080"},{"class":"Ocean","color":"#008899"},
                 {"class":"Sunset","color":"#ffa616"},{"class":"Sunset","color":"#fa8119"}],
      "test_swatches":[{"expected":"Ocean","color":"#047781"},{"expected":"Sunset","color":"#ff8d31"}]}),
    (218,"I authorize this local build, package my Game Forge project as an unsigned Android APK for API 35",["game.json"],
     {"project":"game.json","api":35,"unsigned":True,"authorized":True}),
    (219,"Build a cross-platform calculator that multiplies the input by eight and adds one",[],
     {"template":"scale","multiplier":8,"offset":1}),
    (220,LOCAL+f"prepare an unsigned calculator release version 1.0.0 from revision {REVISION} for 2x + 1",[],
     {"phase":"prepare","version":"1.0.0","revision":REVISION,"authorized":True,"multiplier":2,"offset":1}),
    (221,"Check my CPU and memory usage with 3 samples",[],{"samples":3}),
    (222,"Compare installed Python versions against Pillow 11.1.0 and numpy 2.2.4",[],{"pins":[["Pillow","11.1.0"],["numpy","2.2.4"]]}),
    (224,LOCAL+"filter my exported events from 2026-01-02T09:00:00Z to 2026-01-02T10:03:00Z",EVENTS,
     {"events":"events.json","authorized":True,"after":"2026-01-02T09:00:00+00:00","before":"2026-01-02T10:03:00+00:00"}),
    (230,LOCAL+"summarize my exported traffic counters",["counters.json"],{"capture":"counters.json","authorized":True}),
    (231,"Check Python isolation",[],{"check":"isolated-python"}),
    (236,LOCAL+"find recurring errors in my event log",EVENTS,{"events":"events.json","authorized":True}),
    (238,LOCAL+"build an event timeline with gaps over 60 seconds and shift editor by -4 seconds",EVENTS,
     {"events":"events.json","gap_seconds":60,"offset_seconds":{"editor":-4},"authorized":True}),
    (239,LOCAL+"run a restore drill on these files",FILES,{"files":FILES,"authorized":True}),
    (501,"What is my active Python version?",[],{"runtime":"python"}),
    (506,"Normalize this CSV into keyed JSON records",["data.csv"],{"table":"data.csv"}),
    (510,'Checkpoint a local word count job Garden with average word length: "Three ordinary words."',[],
     {"job":"Garden","stages":["word_count","average_length"],"input":"Three ordinary words."}),
    (511,'Test duplicate handling for a word count job Notes with 4 submissions: "Once is enough."',[],
     {"job":"Notes","submissions":4,"input":"Once is enough."}),
    (514,'Compare local CLI and API word counts for "An early spring day."',[],
     {"argv":["--text","An early spring day."],"body":{"text":"An early spring day."}}),
    (517,LOCAL+"make a local form draft from my record mapping title to title and notes to summary",["brief.json"],
     {"record":"brief.json","mapping":[["title","title"],["summary","notes"]],"authorized":True}),
    (518,LOCAL+"preview my audio library track from 0.3 to 1.4 seconds",["source.wav"],
     {"track":"source.wav","start":.3,"end":1.4,"authorized":True}),
    (519,LOCAL+"compare my two local copies from Studio and Cabin",FILES,{"copies":FILES,"peers":["Studio","Cabin"],"authorized":True}),
    (520,LOCAL+"make a portable bundle of these files",FILES,{"files":FILES,"authorized":True}),
    (521,"Check GPU and encoder headroom using my telemetry",STATS,{"samples":"telemetry.json"}),
    (524,"Prewarm the image decoder using this photo with a 256 KiB buffer",["warmup.png"],
     {"image":"warmup.png","max_decoded_bytes":262144}),
    (528,"Simulate background pauses from my telemetry with a 77% GPU limit",STATS,{"samples":"telemetry.json","gpu_limit":77}),
    (532,LOCAL+"test a backup restore on these files",FILES,{"files":FILES,"authorized":True}),
    (534,LOCAL+"prepare an archival copy of my files",FILES,{"files":FILES,"authorized":True}),
    (538,"Assess thermal headroom at 69 C with a cutoff of 81 C and at least 2048 MiB free RAM",[],
     {"temperature_c":69,"stop_c":81,"minimum_ram_mb":2048}),
    (539,"Summarize my telemetry by UTC day",STATS,{"samples":"telemetry.json"}),
    (540,"Run a local SQLite benchmark for 32 rounds",[],{"iterations":32}),
]

CASES.extend([
    (502,"Preview a resize proposal for my image at 640 pixels",["warmup.png"],
     {"request":"Resize image to 640 pixels","image":"warmup.png"}),
    (503,"Show the local tool manifest for photo resizing",[],{"id":"HIVE-242"}),
    (504,LOCAL+'use the local MCP word count on "Wet stones by the pond."',[],
     {"tool":"hive.word_count","allow_local":True,"arguments":{"text":"Wet stones by the pond."}}),
    (505,"Pick the newest palette interface version at least 1.3 and below 2 among 1.4, 1.6.2 and 2.1",[],
     {"interface":"palette","range":">=1.3,<2","versions":[{"interface":"palette","version":s} for s in ("1.4","1.6.2","2.1")]}),
    (507,LOCAL+f"verify the local artifact index for owner North with SHA256 {DIGEST}",["index.json","notes.txt"],
     {"index":"index.json","owner":"North","sha256":DIGEST,"authorized":True}),
    (508,"Plan a local task graph with 256 MB capacity: Label 80 MB produces record from Read; Read 32 MB produces text",[],
     {"capacity":256,"tasks":[{"id":"Label","memory":80,"output":"record","inputs":[{"from":"Read","type":"text"}]},
                              {"id":"Read","memory":32,"output":"text"}]}),
    (509,"Check my task graph with 320 MB: Notes 45 MB produces text using file; Index 100 MB produces record from Notes",["notes.txt"],
     {"capacity":320,"artifacts":{"Notes":"notes.txt"},"tasks":[{"id":"Notes","memory":45,"output":"text"},
                 {"id":"Index","memory":100,"output":"record","inputs":[{"from":"Notes","type":"text"}]}]}),
    (512,"Test cooperative cancellation in an isolated worker",[],{"cancel":True}),
    (513,"Choose a local fallback for png to png under contract resize-v1: Main unavailable; Crop ready for png to jpg under resize-v1; Tiny ready",[],
     {"contract":["png","png","resize-v1"],"routes":[
         {"id":"Main","ready":False,"local":True,"contract":["png","png","resize-v1"]},
         {"id":"Crop","ready":True,"local":True,"contract":["png","jpg","resize-v1"]},
         {"id":"Tiny","ready":True,"local":True,"contract":["png","png","resize-v1"]}]}),
    (515,LOCAL+'preview an accessibility snapshot edit of "Title" to "Garden Study"',["field.json"],
     {"snapshot":"field.json","label":"Title","value":"Garden Study","authorized":True}),
    (516,LOCAL+'draft a web form snapshot edit of "Title" to "Pond Study" on HTTPS host gallery.invalid with approved host gallery.invalid',["field.json"],
     {"snapshot":"field.json","label":"Title","value":"Pond Study","authorized":True,
      "origin":"https://gallery.invalid","approved_origin":"https://gallery.invalid"}),
    (522,"Check job capacity with 512 MB RAM, 0 MB VRAM, 3 CPU slots and 1000 MB disk: Audio needs 320 MB RAM, 0 MB VRAM, 1 CPU slot and 350 MB disk; Video needs 240 MB RAM, 0 MB VRAM, 1 CPU slot and 250 MB disk",[],
     {"capacity":{"ram_mb":512,"vram_mb":0,"cpu_slots":3,"disk_mb":1000},
      "jobs":[{"id":"Audio","ram_mb":320,"vram_mb":0,"cpu_slots":1,"disk_mb":350},
              {"id":"Video","ram_mb":240,"vram_mb":0,"cpu_slots":1,"disk_mb":250}]}),
    (523,"Compare model load times: cold 260 ms, warm 19 ms, cold 240 ms and eviction 41 ms",[],
     {"observations":[{"state":s,"ms":ms} for s,ms in (("cold",260),("warm",19),("cold",240),("evict",41))]}),
    (526,"Check a token budget of 1400 with job limits Draft 750 and Polish 900: Draft 400 input, 320 output and 10 cached; Polish 400 input, 300 output and 20 cached",[],
     {"campaign":1400,"limits":{"Draft":750,"Polish":900},"requests":[
         {"job":"Draft","input":400,"output":320,"cache_read":10},{"job":"Polish","input":400,"output":300,"cache_read":20}]}),
    (527,"Estimate job energy cost from estimated readings 820 Wh to 930 Wh over 0 seconds to 600 seconds with 250 seconds of accelerator time at 17 cents per kWh",[],
     {"energy_source":"estimate","counter_wh":[820,930],"start_s":0,"end_s":600,"accelerator_s":250,"cents_per_kwh":17}),
    (529,LOCAL+"simulate scratch cleanup at time 40: Cache owned expires at 15; Shared unowned expires at 20; Last owned expires at 60",[],
     {"authorized":True,"now":40,"scratch":[{"id":"Cache","owned":True,"expires":15},
          {"id":"Shared","owned":False,"expires":20},{"id":"Last","owned":True,"expires":60}]}),
    (530,"Replay route health with 2 consecutive failures to isolate: West failed, East passed and West failed",[],
     {"threshold":2,"checks":[{"route":"West","ok":False},{"route":"East","ok":True},{"route":"West","ok":False}]}),
    (531,"Test job recovery from a SQLite disconnect after step 2: Scan, Layout, Review and Finish",[],
     {"fault":"disconnect","checkpoint":2,"units":["Scan","Layout","Review","Finish"]}),
    (533,LOCAL+"simulate replica loss for this file with slots Main, Backup and Archive losing Main",["notes.txt"],
     {"file":"notes.txt","slots":["Main","Backup","Archive"],"unavailable":"Main","authorized":True}),
    (535,"Create a redacted replay log: Resize passed at preview; Resize blocked at delivery",[],
     {"events":[{"operation":"Resize","verdict":"passed","stage":"preview"},{"operation":"Resize","verdict":"blocked","stage":"delivery"}]}),
    (536,"Simulate lease expiry for Studio generation 3 at time 75: Tile owner Studio generation 3 expires at 70; Clip owner Studio generation 4 expires at 50",[],
     {"owner":"Studio","generation":3,"now":75,"leases":[
         {"id":"Tile","owner":"Studio","generation":3,"expires":70},{"id":"Clip","owner":"Studio","generation":4,"expires":50}]}),
    (537,"Simulate outage recovery after a disconnect after step 1: Record, Verify and Deliver",[],
     {"fault":"disconnect","checkpoint":1,"units":["Record","Verify","Deliver"]}),
])

CASES.extend([
    (601,CONSENT+'save a local transcript draft of my completed push-to-talk recording after press and release with reference "Open the photo editor."',["utterance.wav"],
     {"consent":True,"save_transcript":True,"recording":"utterance.wav","buttons":["press","release"],"stop":False,"reference":"Open the photo editor."}),
    (602,'Save the first 2 stock voice sentences as separate WAV files: "The garden is ready. The path is clear. The lights are on."',[],
     {"save_audio":True,"stop_after":2,"script":"The garden is ready. The path is clear. The lights are on."}),
    (603,CONSENT+"find speech activity in this recording",["sample.wav"],{"recording":"sample.wav","consent":True}),
    (604,CONSENT+'save aligned captions for these WAV files: Desk at 4050 ms offset 50 ms reference "Make a blue rose with twenty one petals."; Booth at 20 ms offset 20 ms reference "Open the photo editor."',
     ["request.wav","utterance.wav"],{"consent":True,"save_transcript":True,"sources":[
         {"file":"request.wav","source":"Desk","timestamp_ms":4050,"offset_ms":50,"reference":"Make a blue rose with twenty one petals."},
         {"file":"utterance.wav","source":"Booth","timestamp_ms":20,"offset_ms":20,"reference":"Open the photo editor."}]}),
    (605,CONSENT+"simulate a sensor queue at 1000 ms with capacity 2 and max age 100 ms: Lamp sequence 1 at 910 ms level 0.2; Lamp sequence 1 at 950 ms level 0.4; Hall sequence 4 at 610 ms level 0.1",[],
     {"consent":True,"now_ms":1000,"capacity":2,"max_age_ms":100,"events":[
         {"source":"Lamp","seq":1,"at_ms":910,"level":.2},{"source":"Lamp","seq":1,"at_ms":950,"level":.4},
         {"source":"Hall","seq":4,"at_ms":610,"level":.1}]}),
    (606,CONSENT+"estimate clock drift from pairs in ms: 100 to 110, 200 to 210.1 and 300 to 310.2",[],
     {"consent":True,"pairs":[[100,110],[200,210.1],[300,310.2]]}),
    (607,CONSENT+"save a privacy-masked image with rectangles: 25 by 28 at 6,5; 5 by 8 at 50,20",["frame.png"],
     {"consent":True,"save_masked":True,"frame":"frame.png","masks":[[6,5,25,28],[50,20,5,8]]}),
    (608,CONSENT+"track the #ff7300 object marker in my PNGs with offsets Left 1,2; Right 12,-2; times 0, 125, 250 and 375 ms",VIEWS,
     {"consent":True,"objects_only":True,"marker":"#ff7300","cameras":[{"id":"Left","offset":[1,2]},{"id":"Right","offset":[12,-2]}],
      "frames":[{"at_ms":i*125,"views":{"Left":VIEWS[2*i],"Right":VIEWS[2*i+1]}} for i in range(4)]}),
    (609,LOCAL+CONSENT+"find observation tags blue and pot in approved records A and B: A at 600 ms tagged blue and pot; B at 400 ms tagged green and pot",[],
     {"authorized":True,"consent":True,"allow":["A","B"],"query":["blue","pot"],
      "observations":[{"id":"A","at_ms":600,"tags":["blue","pot"]},{"id":"B","at_ms":400,"tags":["green","pot"]}]}),
    (610,CONSENT+"replay recorded sensor events at 2x speed: Desk #2 at 400 ms level 0.6; Desk #1 at 200 ms level 0.1",[],
     {"consent":True,"speed":2,"events":[{"source":"Desk","seq":2,"at_ms":400,"level":.6},{"source":"Desk","seq":1,"at_ms":200,"level":.1}]}),
    (611,LOCAL+"check my local CPU architecture and offline speech support",[],{"authorized":True,"scope":"this-host"}),
    (614,LOCAL+"compare local workstation profiles for P0 with deadline 150 ms and budget 3: Studio approved available 55 ms cost 1; Cabin unapproved available 30 ms cost 0",[],
     {"authorized":True,"classification":"P0","consider_external":False,"deadline_ms":150,"budget":3,"profiles":[
         {"id":"Studio","location":"workstation","approved":True,"available":True,"latency_ms":55,"cost":1},
         {"id":"Cabin","location":"workstation","approved":False,"available":True,"latency_ms":30,"cost":0}]}),
    (615,LOCAL+f"reconcile offline receipts from approved devices Desk and Cabin: Art on Desk done SHA256 {DIGEST}; Art on Cabin failed SHA256 {DIGEST}",[],
     {"authorized":True,"devices":["Desk","Cabin"],"receipts":[{"id":"Art","device":"Desk","state":"done","sha256":DIGEST},
         {"id":"Art","device":"Cabin","state":"failed","sha256":DIGEST}]}),
    (616,CONSENT+"simulate a stale-data latch with maximum age 200 ms: 100 ms, disconnected, 60 ms and 20 ms reviewed resume",[],
     {"consent":True,"max_age_ms":200,"samples":[{"connected":True,"age_ms":100,"reviewed_resume":False,"stop":False},{"connected":False},
         {"connected":True,"age_ms":60,"reviewed_resume":False,"stop":False},{"connected":True,"age_ms":20,"reviewed_resume":True,"stop":False}]}),
    (617,"Plan a tabletop route on a 6 by 4 grid from 0,0 to 5,0 in 10 moves avoiding 2,0 and 2,1",[],
     {"mode":"simulation","grid":[6,4],"start":[0,0],"goal":[5,0],"max_moves":10,"blocked":[[2,0],[2,1]]}),
    (618,"Simulate a virtual light sensor: reading 65%, read, fault, read, disconnect, reconnect and read",[],
     {"mode":"simulation","model":"virtual-light","script":[{"event":"reading","value":65}]+
         [{"event":s} for s in ("read","fault","read","disconnect","connect","read")]}),
    (619,"Simulate virtual brightness control at 60% with a 12% step limit: 0%, 25%, 80%, stale and 10%",[],
     {"mode":"simulation","target":.6,"change_limit":.12,"observations":[{"state":"fresh","light":0},{"state":"fresh","light":.25},
         {"state":"fresh","light":.8},{"state":"stale"},{"state":"fresh","light":.1}]}),
    (620,LOCAL+CONSENT+"summarize offline status for approved devices Hall and Studio with max age 500 ms and latency 80 ms: Hall offline; Studio P2 ready age 70 ms latency 20 ms",[],
     {"authorized":True,"consent":True,"goal":"status","stop":False,"approved_devices":["Hall","Studio"],
      "max_age_ms":500,"limit_ms":80,"devices":[{"id":"Hall","online":False},
         {"id":"Studio","online":True,"class":"P2","status":"ready","age_ms":70,"latency_ms":20}]}),
])

CASES.extend([
    (541,LOCAL+"verify read-only file scope for this selected file",["notes.txt"],
     {"authorized":True,"file":"notes.txt","allow":["notes.txt"]}),
    (542,"Check the declared HTTPS redirect chain studio.invalid and media.invalid against approved hosts studio.invalid and media.invalid",[],
     {"origins":["https://studio.invalid","https://media.invalid"],"chain":["https://studio.invalid","https://media.invalid"]}),
    (543,LOCAL+"review the stage phase for local action label Resize",[],{"mode":"stage","action":"Resize","authorized":True}),
    (544,"Compare a synthetic approval Print for Studio with 2 units against a request Print for Studio with 4 units",[],
     {"fixture":True,"approved":{"target":"Print","recipient":"Studio","units":2},
      "request":{"target":"Print","recipient":"Studio","units":4}}),
    (545,"Simulate local permission expiry for scope Preview lasting 30 seconds: check Preview at 4s; queued Preview at 30s",[],
     {"scope":"Preview","ttl":30,"events":[{"action":"check","at":4,"scope":"Preview"},{"action":"queued","at":30,"scope":"Preview"}]}),
    (546,"Rehearse permission revocation for scope Art lasting 25 seconds: check Art at 1s; revocation at 7s; queued Art at 10s",[],
     {"scope":"Art","ttl":25,"events":[{"action":"check","at":1,"scope":"Art"},{"action":"revoke","at":7},
                                     {"action":"queued","at":10,"scope":"Art"}]}),
    (547,"Filter untrusted display records: count 37; score 10; label Green",[],
     {"records":[{"kind":"count","value":37},{"kind":"score","value":10},{"kind":"label","value":"Green"}]}),
    (548,LOCAL+"review my dependency inventory against offline advisories allowing licenses MIT and BSD-3-Clause",
     ["inventory.json","alerts.json"],{"authorized":True,"inventory":"inventory.json","advisories":"alerts.json","licenses":["MIT","BSD-3-Clause"]}),
    (549,LOCAL+f"verify the detached Ed25519 signature for artifact SHA256 {ART_DIGEST} and trusted public key SHA256 {PUBLIC_DIGEST}",
     ["artifact.txt","example.pub","example.sig"],{"authorized":True,"artifact":"artifact.txt","public_key":"example.pub","signature":"example.sig",
      "sha256":ART_DIGEST,"trusted_key_sha256":PUBLIC_DIGEST}),
    (550,LOCAL+"inspect this ZIP metadata without extraction",["review.zip"],{"authorized":True,"bundle":"review.zip"}),
    (551,"Minimize my job timing log: ready 20 ms tag Blue; running 340 ms; done 60 ms",[],
     {"events":[{"state":"ready","elapsed_ms":20,"tag":"Blue"},{"state":"running","elapsed_ms":340},{"state":"done","elapsed_ms":60}]}),
    (552,"Compare synthetic claims for conflicts: Theme is Blue from Poster; Theme is Green from Brief",[],
     {"synthetic":True,"claims":[{"attribute":"Theme","value":"Blue","source":"Poster"},{"attribute":"Theme","value":"Green","source":"Brief"}]}),
    (553,"Simulate a 21-day retention rule for synthetic records after 24 days",[],
     {"synthetic":True,"days":21,"elapsed_days":24}),
    (554,"Preview the privacy policy for field labels: Notes P0, Palette P1 and Help P2",[],
     {"fields":[{"field":"Notes","class":"P0"},{"field":"Palette","class":"P1"},{"field":"Help","class":"P2"}]}),
    (555,"Check workspace exclusions for proposed labels: scratch/artwork and studio/layout",[],
     {"proposed":["scratch/artwork","studio/layout"]}),
    (556,LOCAL+"verify the source lineage from my manifest and selected files",["manifest.json",*FILES],
     {"authorized":True,"manifest":"manifest.json"}),
    (557,"Classify synthetic partition labels: draft, experiment, sealed and evaluation",[],
     {"synthetic":True,"partitions":["draft","experiment","sealed","evaluation"]}),
    (558,"Test synthetic display records: count 9; count 3 tag Unused; score 82",[],
     {"records":[{"kind":"count","value":9},{"kind":"count","value":3,"tag":"Unused"},{"kind":"score","value":82}]}),
    (559,"Replay a manual override latch: request, halt, automatic resume, request, human resume and request",[],
     {"events":["request","stop","auto_resume","request","human_resume","request"]}),
    (560,"Create a permission audit trail: Resize allowed at preview; Delivery deferred at review",[],
     {"events":[{"operation":"Resize","verdict":"allowed","stage":"preview"},{"operation":"Delivery","verdict":"deferred","stage":"review"}]}),
])

CASES.extend([
    (223,"Plan a startup profile with available Hub, Gallery and Player; enabled Player; desired Gallery and Hub; Gallery requires Hub",[],
     {"available":["Hub","Gallery","Player"],"enabled":["Player"],"desired":["Gallery","Hub"],"requires":{"Gallery":["Hub"]}}),
    (225,"Check my offline schedule as of 2026-01-02T10:30Z: Report due 2026-01-02T08:00Z completed; Prepare due 2026-01-02T09:00Z; Review due 2026-01-02T13:00Z",[],
     {"as_of":"2026-01-02T10:30:00+00:00","completed":["Report"],"cancelled":[],"schedule":[
         {"id":"Report","at":"2026-01-02T08:00:00+00:00"},{"id":"Prepare","at":"2026-01-02T09:00:00+00:00"},
         {"id":"Review","at":"2026-01-02T13:00:00+00:00"}]}),
    (226,"Test my workspace role matrix: role Writer permits read and revise; role Viewer permits read; alias Maple has role Writer; alias Pine has role Viewer; Maple requests revise; Pine requests revise",[],
     {"roles":{"Writer":["read","revise"],"Viewer":["read"]},"accounts":{"Maple":"Writer","Pine":"Viewer"},
      "requests":[["Maple","revise"],["Pine","revise"]]}),
    (227,"Simulate a label-only firewall policy with allowed app to Gallery and local to Player; cases guest to Player and app to Gallery",[],
     {"allow":[["app","Gallery"],["local","Player"]],"cases":[["guest","Player"],["app","Gallery"]]}),
    (228,"Review recorded connectivity observations: link up, name unresolved, service unreachable; link up, name resolved, service reachable",[],
     {"observations":[{"link":True,"resolved":False,"reachable":False},{"link":True,"resolved":True,"reachable":True}]}),
    (229,LOCAL+"stage a local transfer bundle of these files for Studio with trusted peers Studio and Cabin",FILES,
     {"authorized":True,"stage_only":True,"peer":"Studio","trusted":["Studio","Cabin"],"files":FILES}),
    (232,"Check the HexGenie Linux environment",[],{"distro":"hexgenie","user":"hexgenie","check":"filesystem-boundary"}),
    (233,LOCAL+f"compare selected files against my SHA256 denylist: {DIGEST}",FILES,
     {"files":FILES,"authorized":True,"denied_digests":[DIGEST]}),
    (234,"Test an ephemeral synthetic vault entry for scope Preview",[],{"fixture":True,"scope":"Preview"}),
    (235,"Check synthetic service labels declared viewer and notes against approved viewer",[],
     {"fixture":True,"declared":["demo-viewer","demo-notes"],"approved":["demo-viewer"]}),
    (237,"Compare configuration flags: baseline Offline on and Autostart off; observed Offline on and Autostart on",[],
     {"baseline":{"Offline":True,"Autostart":False},"observed":{"Offline":True,"Autostart":True}}),
    (240,LOCAL+"draft an incident response from my event log for owned component viewer",EVENTS,
     {"events":"events.json","authorized":True,"owned_components":["viewer"]}),
    (525,'Use one shared local CPU model for two separate roles: Editor asks "Suggest a name for a garden journal."; Reviewer asks "List two ways to improve a journal cover."',[],
     {"roles":[{"name":"Editor","task":"Suggest a name for a garden journal."},
               {"name":"Reviewer","task":"List two ways to improve a journal cover."}]}),
])

# The component suite exercises SDK builds, browser checks, a dedicated WSL
# distro and a CPU inference session separately. Keep routing tests lightweight.
PARSE_ONLY = {203,204,205,207,208,213,214,215,217,218,219,232,525}
LOCAL_RUN = [row for row in CASES if row[0] not in PARSE_ONLY]


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_platform_request_parameters(number,prompt,names,expected):
    before = names.copy()
    actual,settings = parse(prompt,names)
    assert actual==number and expected.items()<=settings.items() and before==names
    assert "credentials" not in settings and "code" not in settings and "install" not in settings


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_platform_plain_and_numbered_requests(number,prompt,names,expected):
    key = f"HIVE-{number}"
    body = {"input_files":[{"name":n,"b64":"AQ=="} for n in names]} if names else {}
    settings = parse(prompt,names)[1]
    reason = operation_intent.unavailable(TOOLS[number])
    for message in (prompt,f"{key}: {prompt}"):
        if reason:
            with pytest.raises(ActionError, match=f"{key} is unavailable"):
                operation_intent.prepare(message,body)
            continue
        plan = operation_intent.prepare(message,body)
        assert operation_intent.resolve_request(message,body)==plan
        assert plan["action"]=="operation"
        assert plan["params"]=={"key":key,"arguments":settings,"files":body.get("input_files",[]),"example":False}


@pytest.mark.parametrize("number,prompt,names,expected",LOCAL_RUN,ids=[f"HIVE-{n}" for n,*_ in LOCAL_RUN])
def test_platform_request_delivery(tmp_path,number,prompt,names,expected):
    source = tmp_path/"source"
    out = tmp_path/"out"
    source.mkdir()
    out.mkdir()
    try:
        if number==507:
            # Use fixed LF endings so the portable digest in the request also works on Windows.
            (source/"notes.txt").write_bytes(INDEXED)
            (source/"index.json").write_text(json.dumps([{"owner":"North","file":"notes.txt","sha256":DIGEST}]),encoding="utf-8")
        elif number==502:
            TOOLS[524].example(source)
        elif number==549:
            for name,content in zip(names,(SIGNED_TEXT,PUBLIC_BYTES,SIGNATURE)):
                (source/name).write_bytes(content)
        elif names:
            TOOLS[number].example(source)
        payload = {n:(source/n).read_bytes() for n in names}
        body = {"input_files":[{"name":n,"b64":base64.b64encode(content).decode()} for n,content in payload.items()]} if names else {}
        proposal = operation_intent.resolve_request(prompt,body)["params"]
        assert proposal["key"]==f"HIVE-{number}" and not proposal["example"]
        assert expected.items()<=proposal["arguments"].items()
        result = operation_intent.run(proposal,out,lambda:False)
    except Blocked as missing:
        pytest.skip(str(missing))
    except operation_intent.ActionBlocked as missing:
        if number in (601,604):
            from scaffold.voice.local_speech import readiness
            if not readiness()["ready"]:
                pytest.skip(f"Missing offline recognition for HIVE-{number}: {missing}")
        if number==602 and str(missing)=="No admitted stock system voice is ready.":
            pytest.skip(str(missing))
        raise
    assert list(out.iterdir())==[result] and result.stem==f"hive-{number}" and result.stat().st_size
    assert {n:(source/n).read_bytes() for n in names}==payload
    if result.suffix==".zip":
        with zipfile.ZipFile(result) as archive:
            receipt = json.loads(archive.read("hive-result.json"))
            assert receipt["id"]==proposal["key"] and receipt["scope"]=="bounded"
            assert set(archive.namelist())=={"hive-result.json"}|{"results/"+n for n in receipt["files"]}
            for n,proof in receipt["files"].items():
                data=archive.read("results/"+n)
                assert proof=={"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}


@pytest.mark.parametrize("prompt,names",[
    ("Build an unsigned Android offline receipt APK",[]),
    ("Package my Game Forge project as an unsigned Android APK",["game.json"]),
    (LOCAL+"package my Game Forge project as an unsigned Android APK for API 30",["game.json"]),
    (LOCAL+"package my Game Forge project as an unsigned Android APK",["game.json","other.json"]),
    (LOCAL+"package my Game Forge project as an unsigned Android APK",["../game.json"]),
    ("Make a local SQLite notes database with strictly newer revisions: A revision 1 \"Ready\"",[]),
    ("Check this mobile page for 3x + 2 at 360x740 and 360x740",["input.html"]),
    ("Build a desktop calculator that multiplies a number by 100001",[]),
    ("Create a local color classifier with classes: A #123456; B #233344 and #FFEE11; validation: A #123444; B #662211",[]),
    ("Create a color classifier with classes: A #123456 and #123475; B #233344 and #FFEE11; validation: C #123444; B #662211",[]),
    ("Create a CLI calculator for your own script",[]),
    ("Check my CPU and RAM with 99 samples",[]),
    ("Run a restore drill on these files",FILES),
    (LOCAL+"create a portable backup of my files",["keys.bin"]),
    (LOCAL+"filter my exported events from 2027-01-01T08:00Z to 2026-01-01T08:00Z",EVENTS),
    ("Compare installed Python versions against Pillow 11 and pillow 9",[]),
    ("Compare my two local copies from A and B",FILES),
    (LOCAL+"compare my two local copies from A and a",FILES),
    ("Simulate background pauses from my telemetry with 120% GPU limit",STATS),
    ("Run a local SQLite benchmark for 1000 rounds",[]),
])
def test_platform_rejects_ambiguous_requests_and_missing_authorization(prompt,names):
    with pytest.raises(ActionError):
        parse(prompt,names)


@pytest.mark.parametrize("prompt,names",[
    ("Make a spreadsheet of my app downloads",[]),("Show me the calendar",[]),
    ("Create a PowerPoint about calculators",[]),("Resize this image to 400x300",["one.png"]),
    ("What is 8 x 4?",[]),("Turn my game into a film with LTX",["game.json"]),
    ("Build a native game from game.json",["game.json"]),("Start an Android emulator",[]),
    ("Make a desktop for the office",[]),("Play my CHIP-8 game",[]),
    ("Open my mobile banking app",[]),("Create an Android app and install it",[]),
    (LOCAL+"package this app using my own code",[]),
    (LOCAL+"package my Game Forge project as a signed Android APK",["game.json"]),
    (LOCAL+"package my Game Forge project as an unsigned Android APK and publish it",["game.json"]),
    ("Do not make a command line calculator that doubles the input",[]),
    ("Send this archive to a colleague",FILES),("Grant my camera permission",[]),
    ("Check my private SSH keys",[]),("Find my images",[]),("Load an unknown model",[]),
])
def test_leave_unrequested_platform_or_device_actions_alone(prompt,names):
    assert parse(prompt,names) is None


def test_spoken_scale_alternatives_do_not_require_code_or_files():
    assert parse("I want a desktop app that adds seven to the input",[])==(202,{"template":"scale","multiplier":1,"offset":7})
    assert parse("Build a command line tool that triples a number and then subtracts two",[])==(201,{"template":"scale","multiplier":3,"offset":-2})
    assert parse("I authorize this local build, package my game as an unsigned Android APK",["Game.json"])==(
        218,{"api":35,"project":"Game.json","unsigned":True,"authorized":True})


# Short dictated requests exercise the same settings as the detailed examples.
SPOKEN = [
    ("TEE, could you make a desktop calculator that takes an integer and triples it",[],202,
     {"template":"scale","multiplier":3,"offset":0}),
    ("How much CPU and memory am I using right now?",[],221,{"samples":2}),
    ("Can you sample CPU and RAM three times?",[],221,{"samples":3}),
    ("Which version of Python am I using?",[],501,{"runtime":"python"}),
    ("Review the resize proposal for this photo at six hundred and forty pixels",["view.png"],502,
     {"request":"Resize image to 640 pixels","image":"view.png"}),
    (LOCAL+"please back up these files locally",FILES,520,{"authorized":True,"files":FILES}),
    ("Check the local SQLite benchmark for thirty two rounds",[],540,{"iterations":32}),
    ('Save the first two stock voice sentences as WAV files: "One step. Two steps. Three steps."',[],602,
     {"save_audio":True,"stop_after":2,"script":"One step. Two steps. Three steps."}),
    ('Save each sentence as a WAV file using the stock voice: "One hundred pixels. Five seconds."',[],602,
     {"save_audio":True,"script":"One hundred pixels. Five seconds."}),
    (CONSENT+"please show me the speaking parts in my recording",["voice.wav"],603,
     {"consent":True,"recording":"voice.wav"}),
    ("Find a tabletop path on a six by four board from zero comma zero to five comma zero within ten moves, avoiding two comma zero and two comma one",[],617,
     {"mode":"simulation","grid":[6,4],"start":[0,0],"goal":[5,0],"max_moves":10,"blocked":[[2,0],[2,1]]}),
]


@pytest.mark.parametrize("words,names,number,parameters",SPOKEN)
def test_short_dictated_alternatives(words,names,number,parameters):
    assert parse(words,names)==(number,parameters)
    files = [{"name":n,"b64":"AQ=="} for n in names]
    plan = operation_intent.resolve_request(words,{"input_files":files} if names else {})
    assert plan["action"]=="operation"
    assert plan["params"]=={"key":f"HIVE-{number}","arguments":parameters,"files":files,"example":False}


def test_spoken_tabletop_path_delivers_a_valid_route(tmp_path):
    words,_,_,args = next(row for row in SPOKEN if row[2]==617)
    plan = operation_intent.resolve_request(words,{})
    result = operation_intent.run(plan["params"],tmp_path,lambda:False)
    assert result.name=="hive-617.json"
    report = json.loads(result.read_text(encoding="utf-8"))
    points = report["positions"]
    assert report["actuations"]==0 and report["board"]=="tabletop"
    assert points[0]==args["start"] and points[-1]==args["goal"]
    assert len(points)-1==report["moves"]==9
    assert not any(point in args["blocked"] for point in points)


def test_offline_preview_rejects_changed_signature_bytes_without_output(tmp_path):
    prompt,names = next((q,names) for n,q,names,_ in CASES if n==549)
    files = [{"name":name,"b64":base64.b64encode(data).decode()}
             for name,data in zip(names,(SIGNED_TEXT,PUBLIC_BYTES,bytes(64)))]
    plan = operation_intent.resolve_request(prompt,{"input_files":files})
    with pytest.raises(ActionError,match="HIVE-549"):
        operation_intent.run(plan["params"],tmp_path,lambda:False)
    assert not list(tmp_path.iterdir())


def test_all_bounded_platform_rows_have_unique_english_proposals():
    assert len(CASES)==len({row[0] for row in CASES})==117
    assert set(TOOLS)-{row[0] for row in CASES}=={206,612,613}
    assert {232,525}<=PARSE_ONLY
    assert not (set(PARSE_ONLY)&{row[0] for row in LOCAL_RUN})


@pytest.mark.parametrize("number,prompt,names,expected",[row for row in CASES if row[1].startswith((LOCAL,CONSENT))],
                         ids=[f"grant-{row[0]}" for row in CASES if row[1].startswith((LOCAL,CONSENT))])
def test_removing_a_required_statement_never_grants_access(number,prompt,names,expected):
    for declaration in (LOCAL,CONSENT):
        if declaration not in prompt:
            continue
        words = prompt.replace(declaration,"",1)
        try:
            result = parse(words,names)
        except ActionError:
            continue
        assert result is None, (number,words,result)


@pytest.mark.parametrize("words,names",[
    ("Plan a startup profile with available A and B; enabled A; desired A and B; A requires B; B requires A",[]),
    ("Plan a startup profile with available A and B; enabled A; desired B; B requires A",[]),
    ("Check my offline schedule as of 2026-05-23T09:00Z: First due 2026-02-30T10:00Z",[]),
    ("Test my workspace role matrix: role Reader permits read; alias X has role Writer; X requests read",[]),
    ("Check a label-only firewall policy with allowed app to example.invalid; cases guest to Core",[]),
    ("Review exported connectivity observations: link down, name unresolved, service reachable",[]),
    (LOCAL+"stage a local transfer bundle of these files for Other with trusted peers Local",FILES),
    (LOCAL+"compare selected files against my SHA256 denylist: 0001",FILES),
    ('Test an ephemeral synthetic vault entry for scope Test with text "no"',[]),
    ("Compare configuration flags: baseline Grid on and grid off; observed Grid off",[]),
    ("Check synthetic service labels declared RealService against approved notes",[]),
    ("Preview a resize proposal for my image at 8192 pixels",["one.png"]),
    ("Preview a resize proposal for my image at 320 pixels",["one.png","two.png"]),
    ('Use the local MCP word count on "I authorize local processing, count this."',[]),
    ("Choose the latest Index interface version from 2 below 1 among 1 and 2",[]),
    (LOCAL+f"verify the local artifact index for owner North with SHA256 {DIGEST}",["notes.txt","index.json"]),
    ("Plan a task graph with 64 MB: A 8 MB produces text from B; B 8 MB produces table from A",[]),
    ("Plan a task graph with 64 MB: A 8 MB produces text from Missing",[]),
    ("Plan a task graph with 64 MB: A 128 MB produces text",[]),
    ("Plan a task graph with 64 MB: A 8 MB produces table using file; B 8 MB produces record from A",["one.txt"]),
    ("Plan a task graph with 64 MB: A 8 MB produces text; B 8 MB produces record from A",["one.txt"]),
    ("Plan a task graph with 64 MB: A 8 MB produces text using file; B 8 MB produces record from A",["one.txt","unused.txt"]),
    ("Choose a local fallback for png to png with contract cap: One ready; one unavailable",[]),
    (LOCAL+'preview a web form snapshot edit of "Note" to "OK" on HTTPS host a.invalid with approved host b.invalid',["field.json"]),
    ("Compare model load times: cold 200 ms and warm 5 ms",[]),
    ('Use one shared local CPU model for two separate roles: A "First"; a "Next"',[]),
    ('Use one shared local CPU model for two separate roles: A "First"; B "First"',[]),
    ('Use one shared local CPU model for two separate roles: A "One"; B "Two"; C "Third"',[]),
    ("Check a token budget of 40 with limits Job 30: Other 10 in 3 out 2 cached",[]),
    ("Estimate job energy from recorded 10 Wh to 9 Wh over 0 s to 2 s with 1 s accelerator use at 4 cents per kWh",[]),
    ("Estimate job energy from recorded 1 Wh to 9 Wh over 0 s to 2 s with 3 s accelerator use at 4 cents per kWh",[]),
    ("Test outage recovery from a disconnect after 2: First and Second",[]),
    ("Test job recovery from a disconnect after 1: First and first",[]),
    (LOCAL+"simulate replica loss for this file with slots A and B losing Z",["file.txt"]),
    ("Create a redacted replay log: Crop allowed at dashboard with private details",[]),
    ("Simulate lease expiry for A generation 1 at 1: J owner A generation 1 expires 0; J owner A generation 1 expires 1",[]),
    ("Check a declared HTTPS redirect chain local.invalid/path against approved hosts local.invalid",[]),
    ("Simulate permission revocation for scope Layout lasting 30 seconds: check Layout at 1s",[]),
    ("Test permission expiry for scope Layout lasting 5 seconds: check Layout at 3s; queued Layout at 1s",[]),
    ("Test synthetic display records: count 9; random unsafe text",[]),
    (LOCAL+"review my dependency inventory against offline advisories allowing licenses MIT",["inventory.json"]),
    (LOCAL+f"verify the detached Ed25519 signature for artifact SHA256 {ART_DIGEST} and trusted public key SHA256 {PUBLIC_DIGEST}",
     ["artifact.txt","example.sig","example.pub"]),
    (LOCAL+"inspect this ZIP metadata without extraction",["../outside.zip"]),
    (LOCAL+"verify the source lineage from my manifest and selected files",["index.json"]),
    ("Preview the privacy policy for field labels: Note P3",[]),
    ("Test a 500-day retention period for synthetic records after 12 days",[]),
    ("Classify synthetic partition labels: draft, sample and hidden",[]),
    ("Test the manual override latch: request and automatic resume",[]),
    (CONSENT+"save a transcript draft of this push-to-talk recording after press and release",["one.mp3"]),
    ('Save the first 20 stock voice sentences as WAV files: "Good day."',[]),
    (CONSENT+"save aligned captions for these WAV files: R at 0 ms offset 1 ms; Q at 100 ms offset 0 ms",["one.wav","two.wav"]),
    (CONSENT+"save aligned captions for these WAV files: R at 0 ms offset 0 ms; r at 100 ms offset 0 ms",["one.wav","two.wav"]),
    (CONSENT+"estimate clock drift from pairs in ms: 1 to 2, 3 to 4 and 2 to 7",[]),
    (CONSENT+"save a privacy-masked image with rectangles: 0 by 1 at 6,5",["image.png"]),
    (CONSENT+"track the #ff7300 object marker in my PNGs with offsets A 1,1; B 2,1; times 0 and 125 ms",VIEWS[:3]),
    (LOCAL+CONSENT+"find observation tags blue in approved records A: B at 10 ms tagged blue",[]),
    (CONSENT+"replay recorded sensor events at 1x: A #1 at 10 ms level 1; A #1 at 15 ms level 0",[]),
    (LOCAL+f"reconcile offline receipts from approved devices A: Work on B done SHA256 {DIGEST}",[]),
    ("Plan a tabletop route on a 4 by 3 grid from 0,0 to 3,0 in 8 moves avoiding 0,0",[]),
    ("Plan a tabletop route on a 4 by 3 grid from 0,0 to 4,0 in 8 moves",[]),
    ("Simulate a virtual light sensor: reading 106%, read",[]),
    ("Simulate virtual brightness control at 50% with a 31% step limit: 0% and fault",[]),
    (LOCAL+CONSENT+"summarize offline status for approved devices A with max age 50 ms and latency 60 ms: B offline",[]),
])
def test_invalid_platform_settings_do_not_become_another_action(words,names):
    try:
        choice = parse(words,names)
    except ActionError:
        return
    assert choice is None


@pytest.mark.parametrize("words,names",[
    ("Set my real startup apps",[]),
    ("Do not check my offline schedule",[]),
    ("Change permissions for my account",[]),
    ("Run the calendar in the background",[]),
    ("Check the HexGenie Linux environment and run another task",[]),
    ("Change my vault password",[]),
    ("Test cooperative cancellation in my running worker",[]),
    ('Use the local MCP word count on "One" and publish the result',[]),
    ("Build a task graph and run it",[]),
    ("Start my GPU and load its weights",[]),
    ("Reclaim my temporary files",[]),
    (LOCAL+"simulate scratch cleanup at 9: A owned expires at 5 then delete shared folders",[]),
    ("Release the current lease",[]),
    ("Grant the workspace a new permission",[]),
    ("Run the package from this ZIP",["one.zip"]),
    ("Open real evaluation data",[]),
    ("Start a microphone and save a transcript",[]),
    (CONSENT+"find speech activity in the recording and send the result",["speech.wav"]),
    ("Turn on the camera",[]),
    ("Pair this phone",[]),
    ("Change the clock on this device",[]),
    ("Increase the brightness on this machine",[]),
    ("Drive my connected robot from 0,0 to 4,4",[]),
])
def test_live_effects_and_chained_actions_are_outside_the_parser(words,names):
    assert parse(words,names) is None
