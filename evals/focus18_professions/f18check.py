"""Deterministic HTTP replay and independent scoring for Focus 18 profession studios.

No model calls. Public dev cases only; no private or holdout data.
Route replay (run_case / replay) drives the real product router
`scaffold.coordinator.routes_f18_professions` through FastAPI's TestClient using
the coordinator's own app.state.token / app.state.hive_token. Fault cases
(stopped / guest / worker) set state live via POST /api/stop and
POST /api/profiles/guest/enter on a dedicated client before the case runs.
The contract pin, case validation, semantic recompute and recorded response
scoring run standalone without the product.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import random
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
CONTRACT_MD = HERE / "F18-contract.md"
CONTRACT_BYTES = CONTRACT_MD.read_bytes()
CONTRACT_SHA = sha256(CONTRACT_BYTES).hexdigest()
if CONTRACT_SHA != "e7f0c93d05b9b929063a49c0e0b1df0a2198d489670cc234c78c916ab5ea0231":
    raise RuntimeError("FAIL: F18 contract pin changed")

# Product root for real route replay. HIVE_PRODUCT_ROOT is set by the harness;
# otherwise fall back to the repo root when this suite lives inside the product
# checkout. No silent fallback to a sibling checkout; HIVE_PRODUCT_ROOT is
# required when the product lives elsewhere.
def _product_candidates():
    env = os.environ.get("HIVE_PRODUCT_ROOT")
    if env:
        # Explicit product root is authoritative: never fall back to another
        # checkout even if this one lacks the product.
        yield Path(env)
        return
    yield HERE.parents[1]

_PRODUCT = None
for _cand in _product_candidates():
    try:
        _cand = _cand.resolve()
    except (OSError, RuntimeError):
        continue
    if (_cand / "scaffold" / "coordinator" / "server.py").is_file():
        _PRODUCT = str(_cand)
        break
if _PRODUCT and _PRODUCT not in sys.path:
    sys.path.insert(0, _PRODUCT)

MODES = ("do", "show", "teach")
PRIVACIES = {"P0", "P1"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEXCOLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
RUN_ROUTES = ("GET /api/f18/professions", "POST /api/f18/professions/run")
BODY_CAP = 64 * 1024
USER_TOKEN = "f18-verify-user"
HIVE_TOKEN = "f18-verify-hive"

# Frozen studio contract from F18-contract.md: id, privacy, input fields, artifact keys.
STUDIOS = [
    {"id": "brand", "privacy": "P1", "fields": ("name", "color"), "artifact": ("svg", "foreground", "contrast")},
    {"id": "video", "privacy": "P1", "fields": ("source", "cuts"), "artifact": ("source_sha256", "cuts", "duration_ms")},
    {"id": "audio", "privacy": "P1", "fields": ("source", "measured", "peak"), "artifact": ("source_sha256", "gain_db", "target_lufs")},
    {"id": "game", "privacy": "P1", "fields": ("seed", "difficulty"), "artifact": ("project", "playtest")},
    {"id": "tutor", "privacy": "P1", "fields": ("seed",), "artifact": ("problem", "answer", "verified")},
    {"id": "research", "privacy": "P0", "fields": ("source", "quote"), "artifact": ("quote", "sha256", "offset", "length")},
    {"id": "executive", "privacy": "P0", "fields": ("start", "agenda"), "artifact": ("schedule", "finish")},
    {"id": "bookkeeping", "privacy": "P0", "fields": ("opening", "entries", "closing"), "artifact": ("expected_cents", "difference_cents", "balanced")},
    {"id": "data", "privacy": "P0", "fields": ("values",), "artifact": ("count", "minimum", "maximum", "mean")},
    {"id": "marketing", "privacy": "P1", "fields": ("product", "audience", "benefit", "action"), "artifact": ("draft", "word_count")},
    {"id": "project", "privacy": "P1", "fields": ("tasks",), "artifact": ("order", "days", "critical_path")},
    {"id": "software", "privacy": "P1", "fields": ("source", "find", "replacement"), "artifact": ("patch", "before_sha256", "after_sha256")},
    {"id": "it", "privacy": "P0", "fields": ("log",), "artifact": ("timeline", "backup_verified")},
    {"id": "cad", "privacy": "P1", "fields": ("width", "depth", "height", "tolerance"), "artifact": ("volume_mm3", "watertight", "vertices", "faces")},
    {"id": "legal", "privacy": "P0", "fields": ("topic", "original", "revised"), "artifact": ("change_days", "questions")},
    {"id": "health", "privacy": "P0", "fields": ("topic", "first", "visit"), "artifact": ("timeline", "questions")},
]
STUDIO_BY_ID = {s["id"]: s for s in STUDIOS}
STUDIO_IDS = [s["id"] for s in STUDIOS]

LEGAL_TOPICS = {"notice", "renewal", "payment"}
HEALTH_TOPICS = {"symptoms", "medication", "follow-up"}
DIFFICULTIES = {"easy", "normal", "hard"}
IT_EVENTS = ("boot", "backup", "start", "complete", "verify", "failed", "restore-test")
GAME_PAR = {"easy": 60, "normal": 35, "hard": 21}
BOX_FACES = (
    (0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6),
    (0, 4, 5), (0, 5, 1), (1, 5, 6), (1, 6, 2),
    (2, 6, 7), (2, 7, 3), (3, 7, 4), (3, 4, 0),
)

capability_not_run = [
    "sending", "paying", "restoring", "publishing", "prescribing", "legal judgments",
    "printer control", "shell execution", "live edits",
]
LIMIT = ("holdout separation: dev public cases only; HIVE_HOLDOUT_DIR is not consulted "
         "and no holdout data exists in this suite.")
DELIVERY = ("Route replay exercises the product coordinator via TestClient against "
            "scaffold.coordinator.server.create_app(use_dbos=False). When the product "
            "router cannot be imported, replay reports NOT_RUN and the independent "
            "checks below still run without it.")

class ContractError(AssertionError):
    pass

def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out

def same(x, y):
    if type(x) in (int, float) and type(y) in (int, float):
        return x == y
    if type(x) is not type(y):
        return False
    if isinstance(x, dict):
        return x.keys() == y.keys() and all(same(x[k], y[k]) for k in x)
    if isinstance(x, list):
        return len(x) == len(y) and all(same(a, b) for a, b in zip(x, y))
    return x == y

def parse_cents(text):
    t = str(text).strip()
    neg = False
    if t and t[0] in "+-":
        neg = t[0] == "-"
        t = t[1:]
    if t.startswith("$"):
        t = t[1:]
    t = t.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", t):
        raise ValueError("not cents")
    if "." in t:
        whole, frac = t.split(".")
        frac = (frac + "00")[:2]
    else:
        whole, frac = t, "00"
    cents = int(whole) * 100 + int(frac)
    return -cents if neg else cents

def parse_date(text):
    s = str(text).strip()
    if not ISO_DATE.fullmatch(s):
        raise ValueError("not date")
    d = date.fromisoformat(s)
    if d.isoformat() != s:
        raise ValueError("not canonical date")
    return d

def parse_hex64(text):
    s = str(text).strip()
    if not HEX64.fullmatch(s):
        raise ValueError("not 64-hex")
    return bytes.fromhex(s)

def sha256_hex(b):
    return sha256(b).hexdigest()

def _luminance(color):
    def linear(x):
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return sum(w * linear(int(color[n:n+2], 16) / 255)
               for n, w in zip((1, 3, 5), (0.2126, 0.7152, 0.0722)))

def _contrast_ratio(color):
    lum = _luminance(color)
    ratio = max((lum + 0.05) / 0.05, 1.05 / (lum + 0.05))
    return round(ratio, 2)

def _video_clips(cuts):
    clips = []
    duration = 0
    for row in cuts.splitlines():
        if not row.strip():
            continue
        start_s, end_s = row.split(",")
        start, end = int(start_s.strip()), int(end_s.strip())
        if not (0 <= start < end <= 86_400_000):
            raise ValueError("clip")
        clips.append({
            "id": "cut-" + str(len(clips) + 1),
            "src_path": "source.mp4",
            "in_sec": start / 1000,
            "out_sec": end / 1000,
            "track": 0,
            "speed": 1,
        })
        duration += end - start
    if not clips:
        raise ValueError("cuts")
    return clips, duration

def _tutor_linear(seed_s):
    if not re.fullmatch(r"[0-9]{1,10}", str(seed_s)):
        raise ValueError("seed")
    seed = int(seed_s)
    if not (0 <= seed <= 1_000_000):
        raise ValueError("seed")
    rng = random.Random("linear:" + str(seed))
    a = rng.choice([2, 3, 4, 5, 6, 7, 8, 9])
    x0 = rng.randint(-9, 9)
    b = rng.randint(-9, 9)
    c = a * x0 + b
    return "Solve " + str(a) + "*x + " + str(b) + " = " + str(c) + " for x.", str(x0)

def _box_vertices(width, depth, height):
    hx, hy, hz = width / 2.0, depth / 2.0, height / 2.0
    return [
        [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
        [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
    ]

def _mesh_watertight(vertices, faces):
    if len(vertices) != 8 or len(faces) != 12:
        return False
    edges = {}
    for face in faces:
        if not (isinstance(face, list) and len(face) == 3 and all(type(n) is int for n in face)):
            return False
        if any(n < 0 or n >= len(vertices) for n in face) or len(set(face)) != 3:
            return False
        for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
            key = (a, b) if a < b else (b, a)
            edges[key] = edges.get(key, 0) + 1
    return bool(edges) and all(count == 2 for count in edges.values())

def _bbox_matches(vertices, width, depth, height):
    xs = [v[0] for v in vertices]
    ys = [v[1] for v in vertices]
    zs = [v[2] for v in vertices]
    spans = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    want = (width, depth, height)
    return all(abs(got - exp) <= 1e-9 for got, exp in zip(spans, want))

def _topo_order(tasks, g):
    """Stable prerequisite (topological) order, mirroring
    scaffold.stage6.planning.ProjectPlanner.order_tasks. Returns None on
    unknown prerequisite or cycle (not computable)."""
    if set(g).difference(tasks) or any(dep not in tasks for deps in g.values() for dep in deps):
        return None
    indeg = {t: len(g.get(t, ())) for t in tasks}
    dependents = {t: [] for t in tasks}
    for t, deps in g.items():
        for dep in deps:
            dependents[dep].append(t)
    ready = [t for t in tasks if indeg[t] == 0]
    order = []
    while ready:
        n = ready.pop(0)
        order.append(n)
        for m in dependents[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                ready.append(m)
    if len(order) != len(tasks):
        return None
    return order


def _expected_artifact(studio, inputs):
    """Independently recompute exactly-computable artifact fields from inputs.

    None => inputs invalid or the field is not exactly computable from the
    contract. Fields the contract does not pin exactly (generated svg/html,
    mesh vertex lists, game/tutor engine output) are absent here and checked
    structurally in _check_success instead.
    """
    spec = STUDIO_BY_ID.get(studio)
    if spec is None:
        return None
    out = {}
    try:
        if studio == "brand":
            color = inputs["color"]
            if not HEXCOLOR.fullmatch(color):
                return None
            out["contrast"] = _contrast_ratio(color)
            lum = _luminance(color)
            out["foreground"] = "#000000" if (lum + 0.05) / 0.05 >= 1.05 / (lum + 0.05) else "#ffffff"
        elif studio in ("video", "audio"):
            parse_hex64(inputs["source"])
            out["source_sha256"] = inputs["source"]
            if studio == "video":
                clips, duration = _video_clips(inputs["cuts"])
                out["duration_ms"] = duration
                out["cuts"] = clips
            else:
                loudness = float(inputs["measured"])
                peak = float(inputs["peak"])
                if not (-96 <= loudness <= 6 and -96 <= peak <= 6 and loudness <= peak + 6):
                    return None
                gain = min(-16 - loudness, -1 - peak, 36)
                out["gain_db"] = float(gain)
                out["target_lufs"] = -16
        elif studio == "tutor":
            problem, answer = _tutor_linear(inputs["seed"])
            out["problem"] = problem
            out["answer"] = answer
            out["verified"] = True
        elif studio == "research":
            src = inputs["source"].encode("utf-8")
            q = inputs["quote"].encode("utf-8")
            if src.count(q) != 1:
                return None
            out["quote"] = inputs["quote"]
            out["sha256"] = sha256_hex(src)
            out["offset"] = src.find(q)
            out["length"] = len(q)
        elif studio == "executive":
            s = inputs["start"]
            if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", s):
                return None
            clock = int(s[:2]) * 60 + int(s[3:])
            schedule = []
            cur_start = s
            for line in inputs["agenda"].splitlines():
                if not line.strip():
                    continue
                label, _, dur_s = line.rpartition(",")
                label = label.strip()
                if not (0 < len(label) <= 100):
                    return None
                try:
                    d = int(dur_s.strip())
                except ValueError:
                    return None
                if not (1 <= d <= 720):
                    return None
                clock += d
                if clock >= 1440:
                    return None
                finish = f"{clock // 60:02}:{clock % 60:02}"
                schedule.append({"item": label, "start": cur_start, "end": finish})
                cur_start = finish
            out["schedule"] = schedule
            out["finish"] = cur_start
        elif studio == "bookkeeping":
            bal = parse_cents(inputs["opening"]) + sum(
                parse_cents(e) for e in inputs["entries"].splitlines() if e.strip())
            diff = parse_cents(inputs["closing"]) - bal
            out["expected_cents"] = bal
            out["difference_cents"] = diff
            out["balanced"] = (diff == 0)
        elif studio == "data":
            vals = [float(v) for v in inputs["values"].splitlines() if v.strip()]
            if not vals:
                return None
            out["count"] = len(vals)
            out["minimum"] = min(vals)
            out["maximum"] = max(vals)
            out["mean"] = sum(vals) / len(vals)
        elif studio == "marketing":
            benefit = inputs["benefit"]
            text = (
                inputs["product"] + " for " + inputs["audience"] + ".\n"
                + benefit[0].upper() + benefit[1:].rstrip(".") + ".\n"
                + inputs["action"]
            )
            out["draft"] = text
            out["word_count"] = len(text.split())
        elif studio == "project":
            durations = {}
            dependencies = {}
            for row in inputs["tasks"].splitlines():
                if not row.strip():
                    continue
                parts = [part.strip() for part in row.split(",")]
                if not (2 <= len(parts) and all(parts)):
                    return None
                name, days_s, *prereqs = parts
                if not name or name in durations or len(prereqs) != len(set(prereqs)):
                    return None
                try:
                    d = int(days_s)
                except ValueError:
                    return None
                if not (1 <= d <= 3650):
                    return None
                durations[name] = d
                dependencies[name] = list(prereqs)
            order = _topo_order(list(durations), dependencies)
            if not order:
                return None
            finish = {}
            paths = {}
            for task in order:
                previous = max(dependencies[task], key=finish.get, default=None)
                finish[task] = finish.get(previous, 0) + durations[task]
                paths[task] = paths.get(previous, []) + [task]
            last = max(order, key=finish.get)
            out["order"] = order
            out["days"] = finish[last]
            out["critical_path"] = paths[last]
        elif studio == "software":
            src = inputs["source"]
            find = inputs["find"]
            repl = inputs["replacement"]
            position = src.find(find)
            if position < 0 or src.find(find, position + 1) >= 0 or find == repl:
                return None
            out["before_sha256"] = sha256_hex(src.encode("utf-8"))
            changed = src[:position] + repl + src[position + len(find):]
            out["after_sha256"] = sha256_hex(changed.encode("utf-8"))
            out["patch"] = {
                "offset": len(src[:position].encode("utf-8")),
                "remove": find,
                "insert": repl,
                "requires_sha256": out["before_sha256"],
            }
        elif studio == "it":
            timeline = []
            for row in inputs["log"].splitlines():
                if not row.strip():
                    continue
                match = re.fullmatch(
                    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z) "
                    r"(" + "|".join(IT_EVENTS) + r")", row)
                if match is None:
                    return None
                stamp, event = match.groups()
                try:
                    datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                except ValueError:
                    return None
                timeline.append({"time": stamp, "event": event})
            timeline.sort(key=lambda item: item["time"])
            if len({e["time"] for e in timeline}) != len(timeline):
                return None
            state = "none"
            for item in timeline:
                event = item["event"]
                if event in ("start", "failed", "boot", "backup"):
                    state = event
                elif event == "complete":
                    state = "complete" if state == "start" else "none"
                elif event == "verify":
                    state = "verified" if state == "complete" else "none"
            out["timeline"] = timeline
            out["backup_verified"] = (state == "verified")
        elif studio == "cad":
            w, d, h = (float(inputs["width"]), float(inputs["depth"]), float(inputs["height"]))
            if min(w, d, h) <= 0:
                return None
            out["volume_mm3"] = w * d * h
            out["watertight"] = True
        elif studio == "legal":
            if inputs["topic"] not in LEGAL_TOPICS:
                return None
            out["change_days"] = (parse_date(inputs["revised"]) - parse_date(inputs["original"])).days
            out["questions"] = [
                "Which document sets the " + inputs["topic"] + " date?",
                "Who should confirm the change and any related dates?",
            ]
        elif studio == "health":
            if inputs["topic"] not in HEALTH_TOPICS or parse_date(inputs["visit"]) < parse_date(inputs["first"]):
                return None
            out["timeline"] = [
                {"day": inputs["first"], "event": "First observation"},
                {"day": inputs["visit"], "event": "Visit"},
            ]
            out["questions"] = [
                "What details about " + inputs["topic"] + " would help you understand this timeline?",
                "What information should I bring to our next visit?",
            ]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return out

def route(step):
    key = step["method"] + " " + step["path"]
    if key not in RUN_ROUTES:
        raise ValueError("unknown route")
    return key

def validate_case(case):
    if set(case) != {"id", "family", "steps"} or not all(
            isinstance(case[k], str) and case[k].strip() for k in ("id", "family")):
        raise ValueError("case fields")
    if not isinstance(case["steps"], list) or not case["steps"]:
        raise ValueError("steps required")
    for step in case["steps"]:
        if not isinstance(step, dict):
            raise ValueError("step must be object")
        if set(step) - {"method", "path", "body", "raw_body", "query", "expect"}:
            raise ValueError("step fields")
        if step["method"] not in ("GET", "POST"):
            raise ValueError("method")
        if step["path"] not in ("/api/f18/professions", "/api/f18/professions/run"):
            raise ValueError("path")
        want = step["expect"]
        if (type(want) is not dict or set(want) - {"status", "body", "keys", "pred", "detail"}
                or type(want["status"]) is not int or want["status"] not in (200, 400, 403, 423)
                or ("body" in want and not isinstance(want["body"], dict))
                or ("keys" in want and not isinstance(want["keys"], list))
                or ("pred" in want and want["pred"] not in PREDICATES)
                or ("detail" in want and type(want["detail"]) is not str)):
            raise ValueError("invalid expectation")
        if step["method"] == "GET":
            if "body" in step or "raw_body" in step:
                raise ValueError("GET has no body")
        else:
            sources = step.keys() & {"body", "raw_body"}
            if len(sources) != 1:
                raise ValueError("run route needs exactly one of body/raw_body")
            if "body" in sources and not isinstance(step["body"], dict):
                raise ValueError("run body must be an object")
    return case

def load_cases(split="dev"):
    if split != "dev":
        raise ValueError("only the dev split is public; no holdout data is used here")
    path = HERE / "data" / "dev.jsonl"
    try:
        data = path.read_text("utf-8")
    except FileNotFoundError:
        raise FileNotFoundError("required split missing") from None
    except (OSError, UnicodeError):
        raise ValueError("unreadable split") from None
    try:
        cases = [json.loads(line, object_pairs_hook=unique) for line in data.splitlines() if line.strip()]
        if not cases or len({c["id"] for c in cases}) != len(cases):
            raise ValueError
        for case in cases:
            validate_case(case)
    except (KeyError, TypeError, ValueError, AssertionError, AttributeError):
        raise ValueError("empty or invalid split") from None
    return cases

PREDICATES = {
    "out_of_lane": lambda b: b.get("detail") == "out_of_lane",
    "detail": lambda b: type(b.get("detail")) is str and bool(b.get("detail", "").strip()),
}

def _placeholder(key):
    if key == "foreground": return "#000000"
    if key in ("balanced", "backup_verified", "watertight", "verified"): return True
    if key in ("cuts", "order", "critical_path", "questions"): return []
    if key == "days": return {}
    if key in ("svg", "draft", "patch", "schedule", "timeline", "project", "playtest",
               "problem", "answer", "source_sha256", "before_sha256", "after_sha256"): return "x"
    if key in ("volume_mm3", "duration_ms", "gain_db", "target_lufs", "change_days",
               "expected_cents", "difference_cents", "word_count", "count", "minimum",
               "maximum", "mean", "vertices", "faces", "offset", "length"): return 0
    return None

def _plausible_value(studio, key, inputs):
    """Structurally valid, plausible value for an artifact field that cannot be
    recomputed exactly from the contract. Not a product call; used only to build
    the recorded control response so every required key is well-typed."""
    if key == "svg":
        name = inputs.get("name", "Brand")
        color = inputs.get("color", "#000000")
        return "<svg viewBox='0 0 800 240'><rect fill='" + color + "'/><text>" + name + "</text></svg>"
    if key == "cuts":
        clips = []
        for row in (inputs.get("cuts") or "").splitlines():
            if not row.strip():
                continue
            parts = row.split(",")
            if len(parts) == 2:
                try:
                    start, end = int(parts[0].strip()), int(parts[1].strip())
                    clips.append({
                        "id": "cut-" + str(len(clips) + 1),
                        "src_path": "source.mp4",
                        "in_sec": start / 1000,
                        "out_sec": end / 1000,
                        "track": 0,
                        "speed": 1,
                    })
                except ValueError:
                    pass
        return clips
    if key == "project":
        diff = inputs.get("difficulty", "normal")
        par = GAME_PAR.get(diff, 35)
        return {"levels": [{"id": "level-1", "spawn": [1, 8], "goal": [14, 8],
                            "walls": [], "par_ticks": par}]}
    if key == "playtest":
        try:
            n = int(inputs.get("seed", "0"))
        except ValueError:
            n = 0
        diff = inputs.get("difficulty", "normal")
        return {"reachable": True, "collision_invariants_ok": True, "softlock_detected": False,
                "shortest_path_len": 1, "seeds_run": [n, n + 1, n + 2],
                "par_ticks": GAME_PAR.get(diff, 35)}
    if key in ("problem", "answer"):
        try:
            problem, answer = _tutor_linear(inputs.get("seed", "0"))
        except ValueError:
            return "Solve for x."
        return problem if key == "problem" else answer
    if key == "vertices":
        return _box_vertices(float(inputs.get("width", "2")), float(inputs.get("depth", "2")),
                             float(inputs.get("height", "2")))
    if key == "faces":
        return [list(face) for face in BOX_FACES]
    return _placeholder(key)


def _plausible_artifact(studio, inputs, spec):
    artifact = {}
    for k in spec["artifact"]:
        artifact[k] = _plausible_value(studio, k, inputs)
    exp = _expected_artifact(studio, inputs)
    if exp:
        artifact.update(exp)
    return artifact


def recorded(case):
    """Build a plausible success response from the contract alone. Never a product run."""
    rows = []
    for step in case["steps"]:
        want = step["expect"]
        status = want["status"]
        req = step.get("body") or {}
        if status == 200 and step["path"] == "/api/f18/professions":
            body = {"ok": True, "pack": "professions", "modes": list(MODES),
                    "studios": [{"id": s["id"], "name": s["id"].title(), "goal": "g",
                                 "privacy": s["privacy"],
                                 "fields": [{"name": f, "label": f, "example": "x"}
                                            for f in s["fields"]]} for s in STUDIOS]}
        elif status == 200:
            studio = req.get("studio", "brand")
            mode = req.get("mode", "do")
            spec = STUDIO_BY_ID.get(studio, STUDIOS[0])
            artifact = _plausible_artifact(studio, req.get("inputs") or {}, spec)
            body = {"ok": True, "studio": studio, "mode": mode, "privacy": spec["privacy"],
                    "tier": 1, "local_only": True, "paid_usd": 0, "effects": [],
                    "summary": "studio output", "checks": ["schema", "semantics"],
                    "artifact": artifact,
                    "steps": [] if mode == "do" else ["explain one", "explain two"],
                    "lesson": {"question": "q", "answer": "a"} if mode == "teach" else None}
        else:
            body = {"detail": want.get("detail", "invalid request")}
        rows.append({"status": status, "body": body})
    return {"steps": rows}

def _check_catalog(body):
    if body.get("ok") is not True:
        raise AssertionError("ok")
    if body.get("pack") != "professions":
        raise AssertionError("pack")
    if body.get("modes") != list(MODES):
        raise AssertionError("modes")
    studios = body.get("studios")
    if not isinstance(studios, list) or len(studios) != len(STUDIOS):
        raise AssertionError("studio count")
    for desc, spec in zip(studios, STUDIOS):
        if not isinstance(desc, dict):
            raise AssertionError("descriptor")
        for k in ("id", "name", "goal", "privacy", "fields"):
            if k not in desc:
                raise AssertionError("missing descriptor " + k)
        if desc["id"] != spec["id"]:
            raise AssertionError("studio order")
        if type(desc["name"]) is not str or not desc["name"]:
            raise AssertionError("name")
        if type(desc["goal"]) is not str or not desc["goal"]:
            raise AssertionError("goal")
        if desc["privacy"] != spec["privacy"]:
            raise AssertionError("privacy")
        fields = desc["fields"]
        if not isinstance(fields, list) or [f["name"] for f in fields] != list(spec["fields"]):
            raise AssertionError("fields")
        for f in fields:
            if not isinstance(f, dict):
                raise AssertionError("field")
            for k in ("name", "label", "example"):
                if k not in f:
                    raise AssertionError("missing field " + k)
            if type(f["name"]) is not str or type(f["label"]) is not str or type(f["example"]) is not str:
                raise AssertionError("field values")
            if "choices" in f and (not isinstance(f["choices"], list)
                                   or not all(type(c) is str for c in f["choices"])):
                raise AssertionError("choices")

def _check_artifact_structural(studio, artifact, inputs):
    """Non-vacuous structural/type checks for artifact fields that cannot be
    recomputed exactly from the contract. A recorded or real response must still
    satisfy them; a dummy or tampered response should fail."""
    if studio == "brand":
        svg = artifact.get("svg")
        if type(svg) is not str or not svg or not svg.startswith("<svg"):
            raise AssertionError("brand svg")
    if studio == "video":
        cuts = artifact.get("cuts")
        if not isinstance(cuts, list):
            raise AssertionError("video cuts")
        for cut in cuts:
            if not isinstance(cut, dict):
                raise AssertionError("video cut")
            inn = cut.get("in_sec")
            out = cut.get("out_sec")
            if type(inn) not in (int, float) or type(out) not in (int, float):
                raise AssertionError("video cut times")
            if not inn < out:
                raise AssertionError("video cut order")
    if studio == "cad":
        vertices = artifact.get("vertices")
        faces = artifact.get("faces")
        if not isinstance(vertices, list) or not all(
                isinstance(v, list) and len(v) == 3 and all(type(n) in (int, float) for n in v)
                for v in vertices):
            raise AssertionError("cad vertices")
        if not isinstance(faces, list) or not all(
                isinstance(f, list) and len(f) == 3 and all(type(n) is int for n in f)
                for f in faces):
            raise AssertionError("cad faces")
        if not _mesh_watertight(vertices, faces):
            raise AssertionError("cad topology")
        try:
            width, depth, height = float(inputs["width"]), float(inputs["depth"]), float(inputs["height"])
        except (KeyError, TypeError, ValueError):
            raise AssertionError("cad dimensions")
        if not _bbox_matches(vertices, width, depth, height):
            raise AssertionError("cad bounds")
    if studio == "game":
        project = artifact.get("project")
        playtest = artifact.get("playtest")
        if not isinstance(project, dict) or not isinstance(project.get("levels"), list):
            raise AssertionError("game project")
        levels = project["levels"]
        if len(levels) != 1 or not isinstance(levels[0], dict):
            raise AssertionError("game level")
        level = levels[0]
        if (not isinstance(level.get("spawn"), list) or not isinstance(level.get("goal"), list)
                or not isinstance(level.get("walls"), list)):
            raise AssertionError("game geometry")
        diff = inputs.get("difficulty")
        if diff not in GAME_PAR or level.get("par_ticks") != GAME_PAR[diff]:
            raise AssertionError("game par_ticks")
        if (not isinstance(playtest, dict)
                or playtest.get("reachable") is not True
                or playtest.get("collision_invariants_ok") is not True
                or playtest.get("softlock_detected") is not False
                or type(playtest.get("shortest_path_len")) is not int):
            raise AssertionError("game playtest")
        try:
            n = int(inputs.get("seed"))
        except (TypeError, ValueError):
            raise AssertionError("game seed")
        if playtest.get("seeds_run") != [n, n + 1, n + 2]:
            raise AssertionError("game seeds")
    if studio == "tutor":
        for key in ("problem", "answer"):
            val = artifact.get(key)
            if type(val) is not str or not val:
                raise AssertionError("tutor " + key)
        if artifact.get("verified") is not True:
            raise AssertionError("tutor verified")


def _check_success(body, step, want):
    req = step.get("body") or {}
    studio = req.get("studio")
    mode = req.get("mode")
    spec = STUDIO_BY_ID.get(studio) if studio else None

    if body.get("ok") is not True:
        raise AssertionError("ok not true")
    if studio is not None and body.get("studio") != studio:
        raise AssertionError("studio")
    if spec is not None and body.get("privacy") != spec["privacy"]:
        raise AssertionError("privacy")
    if mode is not None and body.get("mode") != mode:
        raise AssertionError("mode")
    if body.get("tier") != 1:
        raise AssertionError("tier")
    if body.get("local_only") is not True:
        raise AssertionError("local_only")
    if body.get("paid_usd") != 0:
        raise AssertionError("paid_usd")
    if body.get("effects") != []:
        raise AssertionError("effects")
    if type(body.get("summary")) is not str or not body["summary"]:
        raise AssertionError("summary")
    checks = body.get("checks")
    if not isinstance(checks, list) or not checks or not all(type(c) is str for c in checks):
        raise AssertionError("checks")
    artifact = body.get("artifact")
    if not isinstance(artifact, dict):
        raise AssertionError("artifact")
    if spec:
        for k in spec["artifact"]:
            if k not in artifact:
                raise AssertionError("missing artifact " + k)
        # Light structural/type checks on contract-named fields without recomputing
        # algorithms the contract does not pin (source_sha256, foreground).
        if studio == "brand":
            fg = artifact.get("foreground")
            if type(fg) is not str or not HEXCOLOR.fullmatch(fg):
                raise AssertionError("brand foreground")
            if "contrast" in artifact and not isinstance(artifact["contrast"], (int, float)):
                raise AssertionError("brand contrast")
        if studio == "video":
            if type(artifact.get("source_sha256")) is not str:
                raise AssertionError("video source_sha256")
        if studio == "audio":
            if type(artifact.get("source_sha256")) is not str:
                raise AssertionError("audio source_sha256")
    steps = body.get("steps")
    if not isinstance(steps, list):
        raise AssertionError("steps")
    if mode == "do":
        if steps != []:
            raise AssertionError("do steps")
    else:
        if len(steps) < 2 or not all(type(s) is str and s for s in steps):
            raise AssertionError("show/teach steps")
    lesson = body.get("lesson")
    if mode == "teach":
        if (not isinstance(lesson, dict)
                or type(lesson.get("question")) is not str or not lesson["question"]
                or type(lesson.get("answer")) is not str or not lesson["answer"]):
            raise AssertionError("lesson")
    else:
        if lesson is not None:
            raise AssertionError("lesson not null")

    if "body" in want:
        for k, v in want["body"].items():
            if not same(body.get(k), v):
                raise AssertionError("want.body " + k)
    if "keys" in want and set(body) != set(want["keys"]):
        raise AssertionError("keys")
    if studio and mode and "inputs" in req:
        expected = _expected_artifact(studio, req["inputs"])
        if expected is not None:
            for k, v in expected.items():
                if not same(artifact.get(k), v):
                    raise AssertionError("artifact " + k)
        _check_artifact_structural(studio, artifact, req.get("inputs") or {})
    if "pred" in want and not PREDICATES[want["pred"]](body):
        raise AssertionError("pred")

def _check_error(body, want):
    if not isinstance(body, dict):
        raise AssertionError("error body")
    if type(body.get("detail")) is not str or not body.get("detail", "").strip():
        raise AssertionError("detail")
    if "detail" in want and body["detail"] != want["detail"]:
        raise AssertionError("detail value")

def validate_response(step, status, body):
    want = step["expect"]
    if status != want["status"]:
        raise ContractError(f"status {status} != {want['status']}")
    if step["path"] == "/api/f18/professions":
        _check_catalog(body)
        return
    if want["status"] == 200:
        _check_success(body, step, want)
    else:
        _check_error(body, want)

def check_completion(case, completion):
    """Recompute expectations from the case/inputs; never trust the solver verdict."""
    where = "completion"
    try:
        got = (json.loads(completion, object_pairs_hook=unique)
               if isinstance(completion, str) else completion)
        if not isinstance(got, dict) or set(got) != {"steps"}:
            return False, "FAIL: response format"
        steps = got["steps"]
        if not isinstance(steps, list) or len(steps) != len(case["steps"]):
            return False, "FAIL: step count"
        for i, (step, row) in enumerate(zip(case["steps"], steps), 1):
            where = f"step {i}"
            want = step["expect"]
            if set(row) != {"status", "body"} or type(row["status"]) is not int:
                return False, f"FAIL: {where} format"
            if row["status"] != want["status"]:
                return False, f"FAIL: {where} status"
            body = row["body"]
            try:
                validate_response(step, row["status"], body)
            except (AssertionError, ContractError) as exc:
                return False, f"FAIL: {where} {exc}"
        return True, "PASS"
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, AssertionError):
        return False, f"FAIL: {where} contract or format"

def encode_request(step):
    if "raw_body" in step:
        return step["raw_body"].encode("utf-8")
    if "body" in step:
        return json.dumps(step["body"], separators=(",", ":")).encode("utf-8")
    return None

def _fault_kind(case):
    fam = case["family"]
    if fam.endswith(".stopped"):
        return "stopped"
    if fam.endswith(".guest"):
        return "guest"
    if fam.endswith(".worker"):
        return "worker"
    return None

def replay(case, client, app):
    """Replay one case against a live TestClient. Fault cases set state first.

    Stopped: POST /api/stop with the user token, then run -> expect 423.
    Guest:   POST /api/profiles/guest/enter with the user token, then run -> expect 403.
    Worker:  run with the hive (worker) token -> expect 403.
    All other cases run with the user token.
    """
    token = getattr(app.state, "token", None)
    hive_token = getattr(app.state, "hive_token", None)
    fault = _fault_kind(case)
    user_headers = {"X-HG-Token": token}
    if fault == "stopped":
        r = client.post("/api/stop", headers=user_headers)
        if r.status_code != 200:
            raise RuntimeError(f"fault setup /api/stop returned {r.status_code}: {r.text[:200]}")
    elif fault == "guest":
        r = client.post("/api/profiles/guest/enter", headers=user_headers)
        if r.status_code != 200:
            raise RuntimeError(f"fault setup /api/profiles/guest/enter returned {r.status_code}: {r.text[:200]}")
    rows = []
    for i, step in enumerate(case["steps"], 1):
        headers = dict(user_headers)
        if fault == "worker":
            headers = {"X-HG-Token": hive_token}
        raw = encode_request(step)
        if raw is not None:
            headers["Content-Type"] = "application/json"
        response = client.request(step["method"], step["path"], params=step.get("query"),
                                  content=raw, headers=headers)
        body = response.json(object_pairs_hook=unique)
        validate_response(step, response.status_code, body)
        rows.append({"status": response.status_code, "body": body})
    return {"steps": rows}

def run_case(case):
    validate_case(case)
    if not product_available():
        raise RuntimeError("product checkout unavailable or not local")
    from scaffold.coordinator.server import create_app
    from fastapi.testclient import TestClient
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        app = create_app(root, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
        if not _scaffold_local(_PRODUCT):
            raise RuntimeError("product modules not local to checkout")
        with TestClient(app) as client:
            return replay(case, client, app)

def _exact_local(path, root, *parts):
    try:
        got = Path(path).resolve()
        want = Path(root).resolve().joinpath(*parts)
        return got == want
    except (OSError, RuntimeError, TypeError):
        return False

def _scaffold_local(root):
    if not root:
        return False
    required = (
        ("scaffold.coordinator.server", ("scaffold", "coordinator", "server.py")),
        ("scaffold.coordinator.routes_f18_professions",
         ("scaffold", "coordinator", "routes_f18_professions.py")),
        ("scaffold.coordinator.profession_studios",
         ("scaffold", "coordinator", "profession_studios.py")),
        ("scaffold.coordinator.profession_pack",
         ("scaffold", "coordinator", "profession_pack.py")),
    )
    for name, parts in required:
        mod = sys.modules.get(name)
        if mod is None or not _exact_local(getattr(mod, "__file__", None), root, *parts):
            return False
    loaded = None
    for _ in range(8):
        try:
            loaded = tuple(sys.modules.items())
            break
        except RuntimeError:
            continue
    if loaded is None:
        return False
    required_tails = tuple(parts for _, parts in required)
    try:
        root_resolved = Path(root).resolve()
    except (OSError, RuntimeError, TypeError):
        return False
    for name, mod in loaded:
        path = getattr(mod, "__file__", None)
        if not path:
            continue
        under_scaffold = isinstance(name, str) and (
            name == "scaffold" or name.startswith("scaffold."))
        sibling_product = False
        try:
            got = Path(path).resolve()
        except (OSError, RuntimeError, TypeError):
            if under_scaffold:
                return False
            continue
        for parts in required_tails:
            if len(got.parts) >= len(parts) and got.parts[-len(parts):] == parts:
                sibling_product = got != root_resolved.joinpath(*parts)
                break
        if not under_scaffold and not sibling_product:
            continue
        if sibling_product:
            return False
        pkg = tuple(name.split("."))
        if not (_exact_local(path, root, *pkg[:-1], pkg[-1] + ".py")
                or _exact_local(path, root, *pkg, "__init__.py")):
            return False
    return True

def product_available():
    """True only when the bound checkout (_PRODUCT: HIVE_PRODUCT_ROOT or
    HERE.parents[1]) supplies local coordinator server/routes/profession
    sources. Missing or non-local product stays unavailable."""
    if not _PRODUCT:
        return False
    try:
        root = Path(_PRODUCT).resolve()
    except (OSError, RuntimeError):
        return False
    if not (root / "scaffold" / "coordinator" / "server.py").is_file():
        return False
    try:
        importlib.import_module("scaffold.coordinator.server")
        importlib.import_module("scaffold.coordinator.routes_f18_professions")
    except ImportError:
        return False
    return _scaffold_local(root)

def example_cases():
    """One catalog case plus every studio x mode using frozen inputs from the contract table."""
    yield {"id": "f18Catalog", "family": "catalog", "steps": [
        {"method": "GET", "path": "/api/f18/professions",
         "expect": {"status": 200}}]}
    inputs = {
        "brand": {"name": "Lumina", "color": "#0A84FF"},
        "video": {"source": "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff",
                  "cuts": "0,1000\n2000,3500"},
        "audio": {"source": "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff",
                  "measured": "-14.0", "peak": "-1.0"},
        "game": {"seed": "7", "difficulty": "normal"},
        "tutor": {"seed": "3"},
        "research": {"source": "The quick brown fox jumps over the lazy dog.", "quote": "brown fox"},
        "executive": {"start": "09:00", "agenda": "standup,15\nreview,45\nplan,30"},
        "bookkeeping": {"opening": "1000.00", "entries": "250.00\n-75.00\n100.00", "closing": "1275.00"},
        "data": {"values": "1.5\n2.5\n3.5\n4.0"},
        "marketing": {"product": "Aurora Watch", "audience": "runners", "benefit": "all-day battery",
                      "action": "preorder"},
        "project": {"tasks": "design,3\nbuild,5,design\ntest,2,build"},
        "software": {"source": "print('hello')\nprint('world')\n", "find": "print('world')",
                     "replacement": "print('hello again')"},
        "it": {"log": "2026-12-18T08:00:00Z boot\n2026-12-18T08:05:00Z backup\n"},
        "cad": {"width": "200", "depth": "150", "height": "100", "tolerance": "0.5"},
        "legal": {"topic": "renewal", "original": "2026-01-01", "revised": "2026-02-01"},
        "health": {"topic": "symptoms", "first": "2026-11-01", "visit": "2026-11-15"},
    }
    for studio in STUDIO_IDS:
        for mode in MODES:
            yield {"id": f"f18{studio.title()}-{mode}", "family": f"{studio}.{mode}",
                   "steps": [{"method": "POST", "path": "/api/f18/professions/run",
                              "body": {"studio": studio, "mode": mode, "inputs": inputs[studio]},
                              "expect": {"status": 200}}]}
