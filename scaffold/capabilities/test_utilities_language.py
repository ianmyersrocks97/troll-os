"""Plain-English utility jobs using neutral, synthetic attachments only."""
from __future__ import annotations

import base64
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile, ZipInfo

import pytest

from scaffold.capabilities.utilities_language import parse
from scaffold.creative.design import ActionError

LOCAL = "I authorize local processing, "
CONSENT = "I consent to local processing, "
OWN = "I own this file, "
CSV = b"year,total\n2024,8\n2025,11\n"
PLAN = b'{"alpha":0.05,"tests":[{"id":"A","sample":"blue","expected_mean":2},{"id":"B","sample":"green","expected_mean":5}]}'
MAIL = 'A from team@example.invalid subject "Art brief" body "The sketch is ready."'
CUES = '0 to 600 ms "Watch."; 750 to 1600 ms "Look again."'
COLUMNS = 'id integer and units integer: 1, 4; 2, 8'


def _snapshot():
    archive = BytesIO()
    raw = b"Spring notes"
    manifest = {"version":2,"keep_last":2,"entries":{"notes.txt":{
        "bytes":len(raw),"mtime":1700000000,"sha256":sha256(raw).hexdigest()}}}
    with ZipFile(archive,"w") as bundle:
        for name,data in (("files/notes.txt",raw),("manifest.json",json.dumps(manifest).encode())):
            bundle.writestr(ZipInfo(name,(2026,1,1,0,0,0)),data)
    return archive.getvalue()


SNAPSHOT = _snapshot()
BASIC = {
    3: ('Convert 80 USD to EUR using my rate 1 USD equals 0.92 EUR from "Studio sheet" at 2026-08-10T09:00Z', [],
        {"amount":80,"rates":{"USD":1,"EUR":0.92}}),
    8: (CONSENT+'Annotate my screenshot with "Menu" from 20,40 to 130,110', ["screen.png"],
        {"box":[20,40,130,110],"capture_consent":True}),
    9: (CONSENT+'Turn these screenshots into a silent GIF at 250 ms per frame', ["screen.png","last.png"],
        {"frames":["screen.png","last.png"],"frame_ms":250}),
    13: (LOCAL+'Recall the 2nd newest local snippet from these non-sensitive snippets oldest first: "Pond"; "Tree"',
         [], {"recall":1}),
    16: ('Count recorded reconnects for Pad model N1 with supported models N1 and N2: connected at 2026-01-01T00:00Z; '
         'disconnected at 2026-01-01T00:01Z; connected at 2026-01-01T00:02Z', [], {"model":"N1","device":"Pad"}),
    19: ('Locate "Palette" in this interface tree: A menu "Tools" at root enabled; B button "Palette" under A enabled',
         [], {"question":"Palette"}),
    20: (LOCAL+'Package this text file as a DOCX and a PDF in a ZIP titled "Project notes"', ["input.txt"],
         {"title":"Project notes","dry_run":False}),
    31: ('Restore this HIVE snapshot with original SHA256 '+sha256(SNAPSHOT).hexdigest(), ["snapshot.zip"],
         {"sha256":sha256(SNAPSHOT).hexdigest()}),
    32: (OWN+'Copy this unmounted virtual disk image file', ["disk.raw"], {"source":"disk.raw","unmounted":True}),
    33: (OWN+'Recover PNGs from this unmounted raw disk image file', ["disk.img"], {"source":"disk.img","owned":True}),
    39: ('Check storage savings among these files protecting the first 1 file', ["report.txt","care.md","copy.txt"],
         {"dependencies":["report.txt"]}),
    50: ('Typeset a math paper titled "Ratios": section "Share" with equation "r = 4/5"', [],
         {"tex":"\\section{Share}\n$r = \\frac{4}{5}$"}),
    57: ('Create a five-slide cited deck titled "Garden": A "Spring" quotes "Plant seeds."; B "Water" quotes "Keep damp."; '
         'C "Care" quotes "Thin out."; D "Summer" quotes "Watch for buds."; E "Flowers" quotes "Save seeds."', [],
         {"title":"Garden"}),
    59: ('Assemble a manuscript version 2 with facts lead is "Kai" and place is "Mesa"; chapters: '
         '"Morning" "{{lead}} visited {{place}}."; "Evening" "{{lead}} returned."', [],
         {"version":2,"canon":{"lead":"Kai","place":"Mesa"}}),
    73: ('Check subscription renewals as of 2027-02-10: Ink monthly from 2027-01-31 at 10.99 active; '
         'Film yearly since 2026-06-03 at 44.50 cancelled', [], {"as_of":"2027-02-10"}),
    74: ('Apply my progressive tax schedule Demo1 to 900.00: 5% through 500; 9% on the rest', [], {"base_cents":90000}),
    75: ('Make a margin scenario workbook: Small 4 units at 12.50 costing 4.25 each with 20 fixed; '
         'Large 12 units at 12.50 costing 4.25 each with 20 fixed', [], {}),
    76: ('Check this scanned invoice against number 4372 and total 130', ["scan.png"],
         {"expected_invoice":"4372","expected_cents":13000}),
    78: ('Build a cash flow workbook opening at 510 and a 15% revenue reduction: 2026-10 200 in and 80 out; '
         '2026-11 240 in and 140 out', [], {"opening_cents":51000,"stress_reduction_bps":1500}),
    79: ('Group my spending by merchant with rules "Bus" as "Travel": A 2026-01-05 "Bus" 2.50; '
         'B 2026-01-05 "Shop" 4.10', [], {"merchant_rules":{"Bus":"Travel"}}),
    80: ('Forecast monthly sales for 3 months from 500, 530 and 550 with growth Low -4% and High 6%', [],
         {"months":3,"history_cents":[50000,53000,55000]}),
    90: (LOCAL+'Find a 25-minute meeting from authorized availability windows: A UTC 2027-02-01T08:00Z to 2027-02-01T09:00Z; '
         'B Europe/London 2027-02-01T08:20Z to 2027-02-01T10:00Z', [], {"minutes":25}),
    91: ('Label supplied messages when subject contains "Art" as "Review": '+MAIL, [],
         {"rules":[{"field":"subject","contains":"Art","label":"Review"}]}),
    92: ('Extract excerpts from this supplied correspondence: '+MAIL, [], {"selected_ids":["A"]}),
    93: ('Draft a local reply "I can meet at ten." to team@example.invalid from supplied correspondence: '+MAIL,
         [], {"reply":"I can meet at ten.","recipient":"team@example.invalid"}),
    96: ('Rank these supplied notes for "garden" with a limit of 2 and aliases roses as garden: '
         'A "Prune the roses."; B "Clean the desk."', [], {"aliases":{"roses":"garden"},"limit":2}),
    100: (LOCAL+'Prepare a local workflow permitting notes and checklists: A note "Clean up."; '
          'B checklist ToDo open "Brushes" and Done done "Canvas"', [], {"grants":["save_note","save_checklist"]}),
}

SAVED = {
    101: 'Read this saved article captured at 2026-01-03T12:00Z',
    102: 'Find "garden map" in saved pages dated 2026-01-01 to 2026-01-31',
    103: 'Verify this saved CSV file',
    104: 'List the saved RSS feed from 2026-01-08T00:00Z to 2026-01-10T00:00Z',
    105: 'Bookmark this saved page captured at 2026-01-03T12:00Z with tags Garden and Map',
    106: 'Compare saved product fields Color and Material',
    107: 'Archive this saved page captured at 2026-01-03T12:00Z',
    108: 'Extract table 1 with columns Map and Zone from this saved page',
    109: 'Filter my saved RSS feed for "garden" from 2026-01-08T00:00Z to 2026-01-10T00:00Z',
    110: 'Check saved page links with recorded statuses /map 200 and /old 404',
    111: 'Import the saved public dataset Year version v2 by "Sample Agency" dated 2026-01-09 with columns year and total',
    112: 'Search for "garden" in saved papers dated 2026-01-01 to 2026-01-31',
    113: 'Compare saved reports about "Show" on 2026-01-01 for Color and Material',
    114: 'Extract excerpts from this saved article',
    115: 'Extract saved page fields Color and Material',
    116: 'Compare saved prices for SKU plant-01 in USD',
    117: 'Compare saved provider terms Color and Material',
    118: 'Review saved literature for "Which color?" using fields Color and Material',
    119: 'Compare saved claims for "Which color?" using fields Color and Material',
    120: 'Build a saved evidence ledger retracting A',
}


def _saved(number):
    a = 'A "Garden one" from archive.invalid/show dated 2026-01-01'
    b = 'B "Garden two" from source.invalid/show dated 2026-01-02'
    prompt = LOCAL+SAVED[number]
    single = prompt+' from approved HTTPS host archive.invalid: '
    two = prompt+' from approved HTTPS hosts archive.invalid and source.invalid: '
    expected = {"authorized":True,"origins":["https://archive.invalid"]}
    if number in (103,111):
        return (single+f'archive.invalid/data.csv directly {len(CSV)} bytes SHA256 {sha256(CSV).hexdigest()}',
                ["saved.csv"],expected)
    if number in (104,109):
        return single+'archive.invalid/rss', ["saved.rss"], expected
    if number in (101,105,107,108,110,114):
        return single+a, ["capture1.html"], expected
    if number==106:
        a += ' model "cart1"'
        b += ' model "cart2"'
    if number==112:
        a += ' by "Taylor" in "Garden Review"'
        b += ' by "Zara" in "Plants"'
    if number in (118,119):
        a += ' primary group North'
        b += ' secondary group West'
    if number==120:
        b += ' after A'
    expected["origins"].append("https://source.invalid")
    return two+a+'; '+b, ["capture1.html","capture2.html"], expected


LESSONS_DATA = {
    127: ('Grade my square exercise using answer "x*x"', [], {"exercise":"square","submission":"x*x"}),
    128: (LOCAL+'Make a captioned video lesson "Patterns" from this MP4 and captions: '+CUES,
          ["lesson.mp4"], {"title":"Patterns","authorized":True}),
    129: ('Save an offline spoken lesson in English at 145 wpm: "Look at the field."', [],
          {"wpm":145,"text":"Look at the field."}),
    130: (CONSENT+'Transcribe my recorded lesson dictation with reference "Open the photo editor."', ["utterance.wav"],
          {"consent":True,"reference":"Open the photo editor."}),
    132: ('Preview the lesson reader command "next page" from page 1 allowing next page on pages: "Page one"; "Page two"',
          [], {"transcript":"next page","pages":["Page one","Page two"]}),
    135: ('Grade my Spanish conversation "Greetings": A prompt "Buenos días" accepts "Hola" and "Buenos días" my answer "Hola!"',
          [], {"scenario":"Greetings","language":"es"}),
    136: (CONSENT+'Make bilingual lesson captions for this WAV from English to Spanish using my translations: '
          '0 to 250 ms "Open the door." means "Abre la puerta."', ["dictation.wav"],
          {"from":"en","to":"es","translations":{"Open the door.":"Abre la puerta."}}),
    139: (LOCAL+'Build an accessible video lesson "Patterns" from my MP4 with visual description "Colored shapes move." '
          'and captions: '+CUES, ["lesson.mp4"], {"descriptions":"Colored shapes move."}),
    140: ('Build an interactive arithmetic course "Small sums" for "Kai": '
          'A objective "Sum" lesson "Count two sides." exercise "2+2" answer 4', [], {"learner":"Kai"}),
    141: ('Filter supplied rows where units above 5 sorted by units descending with columns '+COLUMNS, [],
          {"predicate":"gt","field":"units","value":5,"descending":True}),
    142: ('Create a local SQLite table Items with primary key id and columns '+COLUMNS, [], {}),
    143: ('Select columns id and units from supplied table Items with primary key id and columns '+COLUMNS, [],
          {"sql":'SELECT "id", "units" FROM "Items" ORDER BY "id"'}),
    145: ('Validate supplied rows against columns id integer and units integer: 1, 4; 2, "wrong"', [],
          {"schema":{"id":"int","units":"int"}}),
    146: ('Left join supplied tables on sku with left columns sku text and qty int and right columns sku text and region text: '
          'left "A", 4; "B", 2; right "A", "North"', [], {"on":"sku"}),
    153: ('Test a local centroid classifier with test IDs E and F on supplied samples: A class Low value 1; B class Low value 2; '
          'C class High value 8; D class High value 9; E class Low value 3; F class High value 7', [], {"test_ids":["E","F"]}),
    154: ('Match longitude and latitude points to EPSG:4326 rectangles: Area -3, 0, 6, 4; points: Inside 1,2; Outside 9,2',
          [], {"points_crs":"EPSG:4326"}),
    155: ('Crop this EPSG:4326 map with bounds 0, 0, 10, 10 from pixel 3,2 to 7,6', ["map.png"], {"pixel_box":[3,2,7,6]}),
    159: ('Combine supplied records into warehouse columns product text and units int: East maps sku and qty to "A",3; '
          'West maps item and count to "B",8', [], {"schema":{"product":"text","units":"int"}}),
    160: (f'Test supplied samples against my fixed analysis plan SHA256 {sha256(PLAN).hexdigest()}: '
          'blue 1, 2, 3, 1, 3 and 2; green 10, 11, 13, 9, 12 and 10', ["plan.json"], {"plan_sha256":sha256(PLAN).hexdigest()}),
}

CASES = {**BASIC, **{n:_saved(n) for n in SAVED}, **LESSONS_DATA}


@pytest.mark.parametrize("number",CASES)
def test_utility_parameters(number):
    phrase,names,expected = CASES[number]
    before = list(names)
    actual,settings = parse(phrase,names)
    assert actual==number and names==before
    assert settings and expected.items()<=settings.items()
    assert parse("Tee, "+phrase+"!",names)==(number,settings)


COMMON = {
    1: ("Calculate 6 * (4 + 2)", [], {"expression":"6 * (4 + 2)"}),
    2: ("Convert 32 Fahrenheit to Celsius", [], {"value":32.0}),
    4: ("Set a timer for 1 second", [], {"duration_ms":1000}),
    11: ("Days between 2026-02-01 and 2026-03-01", [], {"zone":"UTC"}),
}
ALL = dict(sorted({**CASES,**COMMON}.items()))


def _parse(number,phrase,names):
    from scaffold.coordinator import operation_intent
    return operation_intent._common(phrase,names) if number in COMMON else parse(phrase,names)


def _files(number,names,root):
    if not names:
        return []
    from scaffold.coordinator.operation_intent import get_tool
    if number in (31,103,111,160):
        (root/names[0]).write_bytes({31:SNAPSHOT,103:CSV,111:CSV,160:PLAN}[number])
    elif number==130:
        # Neutral stock speech. The transcript describes a command but cannot execute it.
        sample = get_tool("HIVE-601").example(root)
        audio = (root/sample["recording"]).read_bytes()
        (root/names[0]).write_bytes(audio)
    else:
        # Only use the generated input files. Never use example settings or results.
        get_tool(f"HIVE-{number:03d}").example(root)
    return [{"name":n,"b64":base64.b64encode((root/n).read_bytes()).decode("ascii")} for n in names]


@pytest.mark.parametrize("number",ALL)
def test_utility_delivery(tmp_path,number):
    from scaffold.capabilities.core import Blocked
    from scaffold.coordinator import operation_intent

    phrase,names,expected = ALL[number]
    source,out = tmp_path/"selected",tmp_path/"out"
    source.mkdir()
    out.mkdir()
    actual,args = _parse(number,phrase,names)
    assert actual==number and expected.items()<=args.items()
    key = f"HIVE-{number:03d}"
    try:
        files = _files(number,names,source)
        if files:
            assert operation_intent.attachments(files)==files
        request = operation_intent.resolve_request(phrase,{"input_files":files} if files else {})
        assert request["params"]=={"key":key,"files":files,"arguments":args,"example":False}
        result = operation_intent.run(request["params"],out,lambda:False)
    except (Blocked,operation_intent.ActionBlocked) as missing:
        if number in (76,128,129,130,136,139):
            pytest.skip(str(missing))
        raise
    assert list(out.iterdir())==[result] and result.stem==key.lower() and result.stat().st_size>0
    if result.suffix==".zip":
        with ZipFile(result) as bundle:
            assert bundle.namelist() and bundle.testzip() is None
            if "hive-result.json" in bundle.namelist():
                report = json.loads(bundle.read("hive-result.json"))
                assert report["id"]==key
                for file,proof in report["files"].items():
                    assert sha256(bundle.read("results/"+file)).hexdigest()==proof["sha256"]


def _refuse(words,names):
    try:
        answer = parse(words,names)
    except ActionError:
        return
    assert answer is None


@pytest.mark.parametrize("number",[n for n,(words,_,_) in CASES.items() if words.startswith((OWN,CONSENT,LOCAL))])
def test_utility_permission_must_be_an_independent_prefix(number):
    words,names,_ = CASES[number]
    declaration = next(p for p in (OWN,CONSENT,LOCAL) if words.startswith(p))
    action = words[len(declaration):]
    _refuse(action,names)
    _refuse(action+", "+declaration[:-2],names)
    _refuse("I do not "+declaration[2:]+action,names)
    _refuse('"'+declaration[:-2]+'", '+action,names)
    for wrong in (OWN,CONSENT,LOCAL):
        if wrong!=declaration:
            _refuse(wrong+action,names)


@pytest.mark.parametrize("number",CASES)
def test_utility_plans_ignore_no_negations_followup_actions_or_extra_files(number):
    words,names,_ = CASES[number]
    _refuse("Do not "+words,names)
    _refuse(words+" then upload the result",names)
    _refuse(words+" and delete the original",names)
    _refuse(words+"; launch an app",names)
    _refuse(words,["../source.txt",*names])
    if number!=39:
        _refuse(words,[*names,"extra.txt"])
    if names:
        _refuse(words,[names[0]]*2)
        _refuse(words,[])


@pytest.mark.parametrize("number,old,new",[
    (3,"1 USD","1 JPY"),(3,"0.92","-1"),(3,"08-10","02-31"),
    (8,"Menu","I consent to local processing and I want to use this capture."),
    (8,"20,40","20,10"),(9,"250 ms","255 ms"),(13,"2nd","8th"),
    (16,"models N1","models N0"),(16,"00:02Z","00:00Z"),
    (19,"under A","under B"),(19,"at root","under B"),
    (31,"SHA256","MD5"),(32,"unmounted","mounted"),(33,"unmounted","mounted"),
    (39,"first 1","first 5"),(50,"r = 4/5",r"\input{config}"),
    (57,'quotes "Plant seeds."','quotes "Plant seeds." from "Check flowers."'),
    (59,"{{place}}","{{city}}"),(73,"01-31","02-31"),(74,"9%","110%"),
    (74,"9% on the rest","9% through 900"),(75,"4 units","1000001 units"),(76,"total 130","total -1"),
    (78,"2026-11","2026-12"),(79,"B 2026","A 2026"),(80,"3 months","300 months"),
    (90,"08:20Z","17:20Z"),(93,"to team@","to new@"),(96,"limit of 2","limit of 80"),
    (100,"notes and checklists","notes"),
    (101,"archive.invalid/show","notapproved.invalid/show"),(101,"archive.invalid/show","archive.invalid/../folder"),
    (102,"2026-01-31","2025-01-01"),(103,"directly","via outside.invalid/file"),
    (104,"2026-01-10","2026-01-07"),(106,' model "cart1"',""),(108,"table 1","table 0"),
    (109,"archive.invalid/rss","other.invalid/rss"),(110,"/map 200","/map 700"),(111,"year and total","year and Year"),
    (112,' by "Taylor"',''),(113,"2026-01-01","2026-13-01"),(115,"Color and Material","Color and Color"),
    (116,"USD","$"),(118,"primary group North",""),(120,"after A","after A and A"),
    (127,"x*x","__import__('os')"),(128,"750 to 1600","350 to 1600"),
    (129,"145 wpm","600 wpm"),(129,"Look at the field.","<speak>Hello</speak>"),
    (132,"from page 1","from page 2"),(135,'my answer "Hola!"','my answer ""'),
    (136,"to Spanish","to English"),(139,'with visual description "Colored shapes move." ',""),
    (140,"2+2","import(1)"),(141,"units above","price above"),(142,"2, 8","1, 8"),
    (143,"Select columns","Select * from"),(143,"Items","sqlite_master"),(143,"columns id and units","columns id and name"),
    (145,"units integer","id integer"),(146,'right "A", "North"','right "A", "North"; "A", "West"'),
    (153,"E and F","E and K"),(153,"value 3","value 1"),(154,"Inside 1,2","Inside 181,2"),
    (155,"3,2 to 7,6","7,6 to 3,2"),(155,"0, 0, 10, 10","170, 0, -170, 10"),
    (159,"item and count","item and item"),(160,"SHA256","MD5"),
])
def test_utility_invalid_settings_fail_closed(number,old,new):
    phrase,names,_ = CASES[number]
    assert old in phrase
    _refuse(phrase.replace(old,new),names)


@pytest.mark.parametrize("phrase,names",[
    ("Browse new financial data",[]),("Start my webcam",[]),("Read today's inbox",[]),
    ("Launch the calendar",[]),("Sync these folders",["folder.zip"]),
    ("Restore my project folder",["base.zip"]),("Encrypt these files",["notes.txt","key.bin"]),
    ("Open my password vault",["vault.json"]),("Classify this photo",["screen.png"]),
    ("Share my files with the group",["notes.pdf"]),("Calculate 6 * (4 + 2)",[]),
    ("Make a rose game",[]),("Generate music from this MIDI",["score.mid"]),
    ("Inspect a spreadsheet",["report.xlsx"]),("Get live exchange rates",[]),
    ("Execute SQL from this file",["query.sql"]),("Clone disk 0",[]),
])
def test_utility_parser_leaves_other_routes_and_live_effects_alone(phrase,names):
    assert parse(phrase,names) is None


def test_utility_values_preserve_quoted_free_text_and_attachment_order():
    prompt,names,_ = CASES[9]
    assert parse(prompt,names[::-1])[1]["frames"]==names[::-1]
    prompt,names,_ = CASES[92]
    body = "Please do not post this; open the document."
    settings = parse(prompt.replace("The sketch is ready.",body),names)[1]
    assert settings["messages"][0]["body"]==body
    assert set(settings)=={"messages","selected_ids"}
    prompt,names,_ = CASES[20]
    assert parse(prompt.replace("Package","Plan packaging"),names)[1]["dry_run"] is True


@pytest.mark.parametrize("number",ALL)
def test_utility_plain_and_numbered_plans(number):
    from scaffold.coordinator import operation_intent
    phrase,names,expected = ALL[number]
    actual,args = _parse(number,phrase,names)
    key = f"HIVE-{number:03d}"
    assert actual==number and expected.items()<=args.items()
    files = [{"name":name,"b64":"AQ=="} for name in names]
    body = {"input_files":files} if files else {}
    for request in (phrase,key+": "+phrase):
        plan = operation_intent.resolve_request(request,body)
        assert plan==operation_intent.prepare(request,body)
        assert plan["action"]=="operation"
        assert plan["params"]=={"key":key,"arguments":args,"files":files,"example":False}


@pytest.mark.parametrize("number",[8,9,13,20,32,33,90,100,101,103,111,114,119,128,130,136,139])
def test_utility_declarations_cannot_come_from_attachments_titles_or_postscript(number):
    from scaffold.coordinator import operation_intent
    words,names,_ = CASES[number]
    declaration = next(p for p in (OWN,CONSENT,LOCAL) if words.startswith(p))
    action = words[len(declaration):]
    files = [{"name":name,"b64":"AQ=="} for name in names]
    body = {"input_files":files} if files else {}
    for phrase in (action,action+", "+declaration[:-2],action+". "+declaration[:-2]):
        for prefix in ("",f"HIVE-{number:03d}: "):
            try:
                plan = operation_intent.resolve_request(prefix+phrase,body)
            except ActionError:
                continue
            assert plan is None


def test_utility_independent_parameter_mapping():
    cases = parse(CASES[75][0],[])[1]["cases"]
    assert cases[0]=={"name":"Small","units":4,"price_cents":1250,"unit_cost_cents":425,"fixed_cents":2000}
    table = parse(CASES[142][0],[])[1]["tables"][0]
    assert table["rows"]==[{"id":1,"units":4},{"id":2,"units":8}]
    assert table["primary"]=="id"
    phrase,names,_ = CASES[110]
    responses = parse(phrase,names)[1]["responses"]
    assert responses==[{"url":"https://archive.invalid/map","status":200},{"url":"https://archive.invalid/old","status":404}]
    phrase,names,_ = CASES[103]
    redirected = phrase.replace("directly","via archive.invalid/annual.csv")
    assert parse(redirected,names)[1]["manifest"]["redirects"]==["https://archive.invalid/annual.csv"]
