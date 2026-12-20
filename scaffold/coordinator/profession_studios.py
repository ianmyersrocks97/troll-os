"""Single-request, local profession drafts. No workspace, model, command or proposal capability."""
from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, NamedTuple

from scaffold.harmonia.registry import check_coach_lane, profession_coach

from .role_registry import PACKS

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
RESTRICTED = ("legal", "health", "bookkeeping")
MODES = ("do", "show", "teach")
MAX_INPUT = 16_384


class InvalidDraft(ValueError):
    """Only static instructions may appear in client errors."""


class OutsideLane(InvalidDraft):
    def __init__(self):
        super().__init__("out_of_lane")


class Draft(NamedTuple):
    summary: str
    artifact: dict[str, Any]
    checks: list[str]
    steps: list[str]
    question: str
    answer: str


def catalog() -> dict[str, Any]:
    return {"ok": True, "pack": "professions", "modes": list(MODES),
            "studios": [r["studio"] for r in PACKS["professions"]], "local_only": True, "paid_usd": 0}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise InvalidDraft(message)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _lines(raw: str, limit: int = 100) -> list[str]:
    rows = raw.splitlines()
    _require(1 <= len(rows) <= limit and all(row.strip() for row in rows),
             f"Use 1 to {limit} lines with no blank rows.")
    return [row.strip() for row in rows]


def _number(raw: str, low: int, high: int, scale: int = 3) -> Decimal:
    _require(bool(re.fullmatch(rf"[+-]?[0-9]{{1,10}}(?:\.[0-9]{{1,{scale}}})?", raw)),
             "Enter a decimal number without units or separators.")
    value = Decimal(raw)
    _require(low <= value <= high, f"Enter a value from {low} to {high}.")
    return value


def _int(raw: str, low: int, high: int) -> int:
    _require(bool(re.fullmatch(r"[0-9]{1,10}", raw)) and low <= int(raw) <= high,
             f"Enter a whole number from {low} to {high}.")
    return int(raw)


def _brand(name: str, color: str) -> Draft:
    _require(bool(re.fullmatch(r"#[a-fA-F0-9]{6}", color)), "Use a six-digit color such as #23534c.")
    _require(len(name) <= 40, "Use a name up to 40 characters.")

    def linear(x: float) -> float:
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    luminance = sum(w * linear(int(color[n:n+2], 16) / 255)
                    for n, w in zip((1, 3, 5), (0.2126, 0.7152, 0.0722)))
    ratio, ink = max(((luminance + .05) / .05, "#000000"), (1.05 / (luminance + .05), "#ffffff"))
    label = html.escape(name)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 240" role="img">'
           f'<title>{label}</title><rect width="800" height="240" rx="20" fill="{color}"/>'
           f'<g fill="{ink}"><path d="M52 136Q52 52 136 52Q136 136 52 136M78 188Q78 104 162 104Q162 188 78 188"/>'
           f'<text x="200" y="139" font-family="sans-serif" font-weight="600" font-size="{min(58, 550 // len(name))}">'
           f'{label}</text></g></svg>')
    return Draft(f"Wordmark with {ratio:.2f} to 1 text contrast.",
                 dict(svg=svg, foreground=ink, contrast=round(ratio, 2), background=color,
                      provenance="Local vector shapes and supplied name. No external artwork or typeface file."),
                 ["Vector text escaped", "Black and white both compared"],
                 ["Convert the background to linear light.", "Use the ink with the greater luminance contrast."],
                 "Why check both ink colors?", "Contrast depends on the lightness of both the ink and its background.")


def _video(source: str, cuts: str) -> Draft:
    clips, duration = [], 0
    for row in _lines(cuts, 32):
        pair = row.split(",")
        _require(len(pair) == 2, "Use a start and end time separated by a comma.")
        start, end = (_int(x.strip(), 0, 86_400_000) for x in pair)
        _require(start < end, "Each clip must end after it starts.")
        clips.append(dict(id=f"cut-{len(clips) + 1}", src_path="source.mp4", in_sec=start / 1000,
                          out_sec=end / 1000, track=0, speed=1))
        duration += end - start
    return Draft(f"{len(clips)} clips, {duration / 1000:g} seconds total. Relink the original before rendering.",
                 dict(source_sha256=source, duration_ms=duration, cuts=clips,
                      edl={"schema": "hexgenie.nle.edl.v1", "clips": clips}, consent="NOT_RUN", rendered=False),
                 ["Source fingerprint recorded", "Positive clip lengths", "File duration unverified"],
                 ["Subtract each start from its end.", "Arrange the ranges in list order and sum their lengths."],
                 "Can you reuse a clip?", "Yes. An edit list references source ranges and leaves the original unchanged.")


def _audio(source: str, measured: str, peak: str) -> Draft:
    loudness = _number(measured, -96, 6)
    maximum = _number(peak, -96, 6)
    _require(loudness <= maximum + 6, "Recheck the loudness and true peak readings.")
    wanted = -16 - loudness
    gain = min(wanted, -1 - maximum, Decimal(36))
    return Draft(f"Suggested change {gain:+g} dB. Estimated loudness {loudness + gain:g} LUFS.",
                 dict(source_sha256=source, gain_db=float(gain), target_lufs=-16, limited=gain < wanted,
                      predicted_peak=float(maximum + gain), ops=[dict(op="gain_db", db=float(gain))], rendered=False),
                 ["Peak ceiling of −1 dBTP", "Gain within editor range", "Estimates use supplied readings"],
                 ["Subtract measured loudness from the target.", "Limit the increase to the available peak headroom."],
                 "Why might the result fall short?", "Increasing gain raises peaks too. Measure again after rendering.")


def _game(seed: str, difficulty: str) -> Draft:
    from scaffold.game_forge.playtest_harness import run_playtest
    from scaffold.game_forge.project_schema import default_sample_project, validate_game_project

    n = _int(seed, 0, 1_000_000)
    project = default_sample_project("platformer")
    level = project["levels"][n % len(project["levels"])]
    project["levels"] = [level]
    level["par_ticks"] = {"easy": 60, "normal": 35, "hard": 21}[difficulty]
    project = validate_game_project(project)
    test = run_playtest(project, seeds=[n, n + 1, n + 2])
    _require(test["reachable"] and test["collision_invariants_ok"] and not test["softlock_detected"],
             "The playtest could not verify this level.")
    return Draft(f"Shortest path of {test['shortest_path_len']} moves. Target of {level['par_ticks']} ticks.",
                 dict(project=project, playtest=test), ["Reachable goal", "Collision checks passed", "Three seeded trials"],
                 ["Choose the level and set its time target.", "Compare the simulated runs with the shortest route."],
                 "What happens when the target shrinks?", "The route stays the same and there is less time for mistakes.")


def _tutor(seed: str) -> Draft:
    from scaffold.learning.tutor_engine import make_problem, verify_answer, walkthrough

    task = make_problem("linear", _int(seed, 0, 1_000_000))
    answer = str(next(iter(task.answer)))
    verified = verify_answer(task, answer)["correct"]
    _require(verified, "The solution could not be verified.")
    return Draft(task.prompt, dict(problem=task.prompt, answer=answer, verified=True),
                 ["Solution checked by the tutor engine"], walkthrough(task),
                 "How can you double-check the answer?", "Substitute it for x. Both sides must agree.")


def _research(source: str, quote: str) -> Draft:
    raw, needle = source.encode(), quote.encode()
    pos = raw.find(needle)
    _require(pos >= 0, "Copy an exact passage from the source.")
    _require(raw.find(needle, pos + 1) == -1, "Include more words to identify just one passage.")
    _require(raw[pos:pos + len(needle)] == needle, "The passage could not be verified.")
    return Draft(f"Verified {len(needle)} bytes at offset {pos}.",
                 dict(quote=quote, sha256=_digest(source), offset=pos, length=len(needle)),
                 ["One exact occurrence", "UTF-8 byte range checked"],
                 ["Encode the whole source as UTF-8.", "Locate the passage and compare the sliced bytes."],
                 "Why save the hash as well?", "It identifies which version of the source the offsets refer to.")


def _executive(start: str, agenda: str) -> Draft:
    _require(bool(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start)), "Use a time such as 09:30.")
    clock = int(start[:2]) * 60 + int(start[3:])
    schedule = []
    for line in _lines(agenda, 32):
        label, _, duration = line.rpartition(",")
        _require(0 < len(label.strip()) <= 100, "Give each item a short title followed by a comma and minutes.")
        clock += _int(duration.strip(), 1, 720)
        _require(clock < 1440, "Keep the meeting within a single day.")
        finish = f"{clock // 60:02}:{clock % 60:02}"
        schedule.append(dict(item=label.strip(), start=start, end=finish))
        start = finish
    return Draft(f"Meeting ends at {finish}. No invitations sent.", dict(schedule=schedule, finish=finish),
                 ["Consecutive agenda slots", "Within one day"],
                 ["Start with the first agenda item.", "Use each finish time as the next start."],
                 "How would you include a break?", "Add a break as its own timed row.")


def _bookkeeping(opening: str, entries: str, closing: str) -> Draft:
    def cents(raw: str) -> int:
        return int(_number(raw, -999_999_999, 999_999_999, 2) * 100)

    changes = [cents(line) for line in _lines(entries, 500)]
    expected = cents(opening) + sum(changes)
    difference = cents(closing) - expected
    return Draft("The balances agree." if not difference else f"Difference of {difference} cents.",
                 dict(expected_cents=expected, difference_cents=difference, balanced=difference == 0, count=len(changes)),
                 ["Whole-cent arithmetic", "Read-only reconciliation"],
                 ["Add the signed entries to the opening balance.", "Subtract the result from the stated closing balance."],
                 "What does a zero difference show?", "The totals agree. Individual entries may still need checking.")


def _data(values: str) -> Draft:
    import duckdb
    from scaffold.docs_pipeline.spreadsheets import validate_readonly_sql

    numbers = [float(_number(v, -1_000_000_000, 1_000_000_000, 6)) for v in _lines(values, 512)]
    sql = validate_readonly_sql(
        "SELECT count(*), min(x), max(x), avg(x), quantile_cont(x, 0.25), quantile_cont(x, 0.75) "
        "FROM unnest(?::DOUBLE[]) AS samples(x)")
    with duckdb.connect(":memory:", config={"enable_external_access": False, "threads": 1}) as db:
        count, low, high, mean, q1, q3 = db.execute(sql, [numbers]).fetchone()
    span = 1.5 * (q3 - q1)
    flagged = [n for n, v in enumerate(numbers, 1) if not q1 - span <= v <= q3 + span]
    return Draft(f"Mean of {mean:.6g} across {count} values. {len(flagged)} outside the usual range.",
                 dict(count=count, minimum=low, maximum=high, mean=mean, flagged_rows=flagged, series=numbers),
                 ["Fixed read-only query", "No external table access"],
                 ["Calculate the first and third quartiles.", "Flag values over 1.5 interquartile ranges beyond them."],
                 "Should a flagged row be removed?", "Check its context and measurement first. A rare value can be genuine.")


def _marketing(product: str, audience: str, benefit: str, action: str) -> Draft:
    _require(max(map(len, (product, audience, benefit, action))) <= 120, "Keep each part under 121 characters.")
    text = f"{product} for {audience}.\n{benefit[0].upper()}{benefit[1:].rstrip('.')}.\n{action}"
    return Draft("Local copy draft. Check the benefit against your evidence before publishing.",
                 dict(draft=text, word_count=len(text.split()), published=False),
                 ["One audience", "Separate call to action", "Claims not independently verified"],
                 ["Name one audience and one offer.", "Lead with a concrete benefit. End with a single action."],
                 "How do you check clarity?", "Ask someone to name the audience and the next step after one read.")


def _project(tasks: str) -> Draft:
    from scaffold.stage6.planning import ProjectPlanner

    durations, dependencies = {}, {}
    for row in _lines(tasks, 64):
        parts = [part.strip() for part in row.split(",")]
        _require(2 <= len(parts) <= 66 and all(parts), "Give every task a name, duration and any prerequisites.")
        name, days, *prereqs = parts
        _require(len(name) <= 80 and name not in durations and len(prereqs) == len(set(prereqs)),
                 "Use unique task names and list each prerequisite once.")
        durations[name] = _int(days, 1, 3650)
        dependencies[name] = prereqs
    try:
        order = ProjectPlanner.order_tasks(list(durations), dependencies)
    except ValueError:
        raise InvalidDraft("Check for missing prerequisites and cycles.") from None
    finish, paths = {}, {}
    for task in order:
        previous = max(dependencies[task], key=finish.get, default=None)
        finish[task] = finish.get(previous, 0) + durations[task]
        paths[task] = paths.get(previous, []) + [task]
    last = max(order, key=finish.get)
    return Draft(f"Earliest finish in {finish[last]} days with parallel work.",
                 dict(order=order, days=finish[last], critical_path=paths[last], finish_days=finish),
                 ["All prerequisites present", "No cycles"],
                 ["Order tasks after their prerequisites.", "Trace back the longest chain from the last finish."],
                 "Which task can move the finish date?", "A delay on any critical path delays the finish.")


def _software(source: str, find: str, replacement: str) -> Draft:
    position = source.find(find)
    _require(position >= 0 and source.find(find, position + 1) < 0 and find != replacement,
             "Select one unique passage and change its text.")
    changed = source[:position] + replacement + source[position + len(find):]
    offset = len(source[:position].encode())
    before, after = _digest(source), _digest(changed)
    patch = dict(offset=offset, remove=find, insert=replacement, requires_sha256=before)
    rollback = dict(offset=offset, remove=replacement, insert=find, requires_sha256=after)
    raw = changed.encode()
    restored = raw[:offset] + find.encode() + raw[offset + len(replacement.encode()):]
    _require(restored == source.encode(), "The change could not be reversed.")
    return Draft(f"One proposed change at byte {offset}. No files edited.",
                 dict(patch=patch, rollback=rollback, before_sha256=before, after_sha256=after, executed=False),
                 ["Unique match", "Byte-for-byte rollback in memory", "Tests not run"],
                 ["Pin the original bytes before editing.", "Swap the two text blocks and check the restored bytes."],
                 "Why check the hash before rollback?", "It guards against overwriting edits made after the patch.")


def _it(log: str) -> Draft:
    timeline = []
    for row in _lines(log, 200):
        match = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z) (boot|backup|start|complete|verify|failed|restore-test)", row)
        _require(match is not None, "Use a UTC timestamp followed by a supported event.")
        stamp, event = match.groups()
        try:
            datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            raise InvalidDraft("Check the event date and time.") from None
        timeline.append(dict(time=stamp, event=event))
    timeline.sort(key=lambda item: item["time"])
    _require(len({e["time"] for e in timeline}) == len(timeline), "Use unique timestamps to establish event order.")
    state = "none"
    for item in timeline:
        event = item["event"]
        if event in ("start", "failed", "boot", "backup"):
            state = event
        elif event == "complete":
            state = "complete" if state == "start" else "none"
        elif event == "verify":
            state = "verified" if state == "complete" else "none"
    ok = state == "verified"
    return Draft("Log records verification." if ok else "No confirmed verification in the most recent run.",
                 dict(timeline=timeline, backup_verified=ok, evidence="supplied_log_only", restore_executed=False),
                 ["UTC event order", "Latest sequence checked", "No backup files accessed"],
                 ["Sort the events in UTC.", "Look for start, completion and verification after the latest failure."],
                 "Does this prove recovery works?", "A log records events. A separate restore test checks recovery.")


def _cad(width: str, depth: str, height: str, tolerance: str) -> Draft:
    import trimesh

    dimensions = [_number(v, 0, 100_000) for v in (width, depth, height)]
    delta = _number(tolerance, 0, 1000)
    _require(min(dimensions) > delta, "Every dimension must stay positive at the lower tolerance.")
    mesh = trimesh.creation.box(extents=[float(n) for n in dimensions])
    _require(mesh.is_watertight and mesh.is_volume, "Unable to verify a closed solid.")
    volume = float(dimensions[0] * dimensions[1] * dimensions[2])
    _require(abs(float(mesh.volume) - volume) < max(1e-12, volume * 1e-8), "The mesh volume did not match.")
    return Draft(f"Closed box with volume {volume:g} mm³.",
                 dict(volume_mm3=volume, watertight=True, vertices=mesh.vertices.tolist(), faces=mesh.faces.tolist(),
                      limits_mm=[[float(n - delta), float(n + delta)] for n in dimensions], printed=False),
                 ["Positive lower bounds", "Closed surface", "Volume checked against dimensions"],
                 ["Apply the tolerance to each dimension.", "Compare the mesh volume with width × depth × height."],
                 "What makes the mesh watertight?", "Every edge joins exactly two faces. There are no boundary gaps.")


def _date(raw: str) -> date:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    raise OutsideLane()


def _legal(topic: str, original: str, revised: str) -> Draft:
    if topic not in ("notice", "renewal", "payment"):
        raise OutsideLane()
    change = (_date(revised) - _date(original)).days
    questions = [f"Which document sets the {topic} date?", "Who should confirm the change and any related dates?"]
    return Draft(f"The two dates differ by {abs(change)} calendar days.",
                 dict(topic=topic, original=original, revised=revised, change_days=change, questions=questions),
                 ["Calendar dates checked", "Questions for counsel only"],
                 ["Read the original and revised dates.", "Subtract the original date using calendar days."],
                 "What does the difference tell you?", "It measures the date change. Ask counsel what applies.")


def _health(topic: str, first: str, visit: str) -> Draft:
    if topic not in ("symptoms", "medication", "follow-up") or _date(visit) < _date(first):
        raise OutsideLane()
    timeline = [dict(day=first, event="First observation"), dict(day=visit, event="Visit")]
    questions = [f"What details about {topic} would help you understand this timeline?",
                 "What information should I bring to our next visit?"]
    return Draft("Visit notes for a conversation with your clinician.",
                 dict(topic=topic, timeline=timeline, questions=questions),
                 ["Dates in order", "No names or medical records needed"],
                 ["Mark the first observation.", "Place the visit on the timeline and prepare questions."],
                 "How can you make a timeline easier to review?", "Separate dated observations from questions.")


def _check_inputs(studio: dict[str, Any], inputs: dict[str, str]) -> None:
    _require(type(inputs) is dict and set(inputs) == {f["name"] for f in studio["fields"]},
             "Use exactly the fields for this studio.")
    for field in studio["fields"]:
        value = inputs[field["name"]]
        _require(type(value) is str and len(value) <= MAX_INPUT and bool(value.strip()),
                 "Complete all fields with short text.")
        _require(not re.search(r"[\x00-\x08\x0b-\x1f\x7f]", value)
                 and (field["lines"] > 1 or "\n" not in value), "Check for unsupported control characters.")
        if field["choices"]:
            _require(value in field["choices"], "Choose a listed option.")
    if studio["id"] in ("audio", "video"):
        _require(bool(re.fullmatch(r"[0-9a-f]{64}", inputs["source"])), "Use the original file SHA-256 fingerprint.")


def _compute(key: str, inputs: dict[str, str]) -> Draft:
    # A closed dispatcher, never an import, interpreter or skill name supplied by the caller.
    match key:
        case "brand": return _brand(**inputs)
        case "video": return _video(**inputs)
        case "audio": return _audio(**inputs)
        case "game": return _game(**inputs)
        case "tutor": return _tutor(**inputs)
        case "research": return _research(**inputs)
        case "executive": return _executive(**inputs)
        case "bookkeeping": return _bookkeeping(**inputs)
        case "data": return _data(**inputs)
        case "marketing": return _marketing(**inputs)
        case "project": return _project(**inputs)
        case "software": return _software(**inputs)
        case "it": return _it(**inputs)
        case "cad": return _cad(**inputs)
        case "legal": return _legal(**inputs)
        case "health": return _health(**inputs)
    raise OutsideLane()


def _present(studio: dict[str, Any], mode: str, draft: Draft) -> dict[str, Any]:
    return dict(ok=True, studio=studio["id"], privacy=studio["privacy"], tier=1, local_only=True,
                paid_usd=0, effects=[], mode=mode, summary=draft.summary, artifact=draft.artifact,
                checks=draft.checks, steps=[] if mode == "do" else draft.steps,
                lesson=dict(question=draft.question, answer=draft.answer) if mode == "teach" else None)


def validate_delivery(studio: dict[str, Any], mode: str, inputs: dict[str, str], result: dict[str, Any]) -> None:
    """Allow only the complete approved rendering from the trusted typed inputs, including learning text.

    A keyword blocklist cannot catch paraphrased advice. Compare the entire JSON tree, including keys,
    types, arrays and every display string. A new engine cannot expand these three lanes implicitly.
    """
    key = studio["id"]
    if key not in RESTRICTED:
        return
    if key == "legal":
        approved = _legal(**inputs)
    elif key == "health":
        approved = _health(**inputs)
    else:
        approved = _bookkeeping(**inputs)
    expected = _present(studio, mode, approved)
    try:
        if json.dumps(result, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True):
            return
    except (TypeError, ValueError, RecursionError):
        pass
    raise OutsideLane()


def run(body: dict[str, Any]) -> dict[str, Any]:
    key = body.get("studio")
    role = next((r for r in PACKS["professions"] if r["studio"]["id"] == key), None)
    if role is None:
        raise InvalidDraft("Choose a profession.")
    studio = role["studio"]
    mode, inputs = body.get("mode"), body.get("inputs")
    try:
        _require(set(body) == {"studio", "mode", "inputs"} and mode in MODES, "Choose Do it, Show me or Teach me.")
        coach = profession_coach(role)
        if not check_coach_lane(coach, mode, data_class=studio["privacy"], risk_tier=1)["allowed"]:
            raise OutsideLane()
        _check_inputs(studio, inputs)
        draft = _compute(key, dict(inputs))
        result = _present(studio, mode, draft)
        validate_delivery(studio, mode, inputs, result)
        return result
    except InvalidDraft:
        if key in RESTRICTED:
            raise OutsideLane() from None
        raise
