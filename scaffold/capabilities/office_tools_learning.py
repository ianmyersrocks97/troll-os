"""Local learning and accessibility jobs. No arbitrary code, microphones or system input."""
from __future__ import annotations

import base64
from datetime import date
from fractions import Fraction
from html import escape
from io import BytesIO
import math
import re
import wave

from .core import Blocked
from .office_tools_utilities import number
from .productivity_base import (digest, entries, integer, key, load, read, records, report, require,
                                source, target, text, tools, write)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    121: ("read a digital textbook|open course notes", "UTF-8 text and Markdown chapter headings. Local reader with chapter links."),
    122: ("make flashcards|review my flashcards", "Spaced repetition for supplied cards and explicit 0–5 self-assessment grades. No cloud sync."),
    123: ("measure typing speed|score my typing", "Compare provided text with a reference using a measured interval. No keystroke monitoring."),
    124: ("look up a translation|use a bilingual dictionary", "Exact words and language pairs in a supplied, attributed glossary."),
    125: ("solve and graph a polynomial|plot a quadratic", "Real linear and quadratic polynomials with explicit integer coefficients. Offline SVG chart."),
    126: ("construct a triangle|explore geometry", "Three-side Euclidean triangles with a reflection view and angle measurements."),
    127: ("grade my programming exercise|practice a programming exercise", "Hidden tests for three pure numeric exercises using the bounded lesson grammar. No arbitrary code execution."),
    128: ("play a course video|make a captioned video lesson", "A local authorized MP4 up to four MiB, native controls and provided timed captions. Playback depends on the viewer."),
    129: ("read text aloud|narrate this lesson", "Plain speech using an installed stock offline voice. No custom voice, network synthesis or music."),
    130: ("transcribe dictation|dictate from a recording", "Consented PCM16 WAV, at most 30 seconds and an available stock offline English recognizer. Check words before use."),
    131: ("magnify my text|enable high contrast reading", "Adjust a local keyboard-accessible reader with measured contrast. No global display settings."),
    132: ("navigate a lesson by voice|turn a page by voice", "Exact approved reader commands from consented offline speech or an explicit transcript. No OS control."),
    133: ("make a quiz from my notes|quiz me on these notes", "Cited term and definition pairs from selected notes, with duplicate checks."),
    134: ("simplify a lesson|explain this lesson", "Append supplied explanations of difficult terms and group original sentences for reading. No estimated grade certification."),
    135: ("practice a conversation|practice speaking a language", "Scripted prompts with exact accepted responses, normalized case and whitespace and word-level feedback."),
    136: ("make bilingual captions|translate lesson captions", "Offline, timed caption pairs using supplied translation memory for a consented recording. No live latency claim."),
    137: ("check my algebra steps|tutor me in algebra", "Validate each linear equation with exact rational arithmetic. No free-form symbolic code."),
    138: ("plan my study schedule|build an adaptive study plan", "One topic per available date. Prerequisites and assessment thresholds applied on each manual run."),
    139: ("make a lesson accessible|add a transcript to a lesson", "Authorized MP4, timed captions, transcript and supplied visual descriptions. Human accessibility review still needed."),
    140: ("build an interactive course|make my own course", "Personalized offline HTML lessons with keyboard-accessible answer reveals and verified arithmetic exercises."),
}


def _page(title, body, css=""):
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'style-src \'unsafe-inline\'; media-src data:; base-uri \'none\'">'
            f'<title>{escape(title)}</title><style>body{{font:1.1rem/1.65 system-ui,sans-serif;max-width:44em;'
            'margin:2em auto;padding:0 1em;overflow-wrap:anywhere}nav{display:grid;gap:.4em}'
            'details{margin:.8em 0;padding:.6em;border:1px solid}summary,label{cursor:pointer}'
            ':focus-visible{outline:3px dashed currentColor}video,svg{width:100%}pre{white-space:pre-wrap}'
            f'{css}</style></head><body><main><h1>{escape(title)}</h1>{body}</main></body></html>')


def _textbook(root, d):
    raw = source(root, d["source"], (".txt", ".md"), 500_000).read_text("utf-8")
    chapters = []
    for block in re.split(r"(?m)^# +", raw):
        if not block.strip():
            continue
        title, _, body = block.strip().partition("\n")
        chapters.append((text(title, 150), body))
    entries(chapters, 200)
    links = "".join(f'<a href="#c{i}">{escape(title)}</a>' for i, (title, _) in enumerate(chapters))
    content = "".join(f'<article id="c{i}" tabindex="-1"><h2>{escape(title)}</h2><pre>{escape(body)}</pre>'
                      '<a href="#contents">Contents</a></article>' for i, (title, body) in enumerate(chapters))
    page = _page(text(d["title"], 120), '<nav id="contents">' + links + '</nav>' + content)
    return {"chapters": [pair[0] for pair in chapters], "source_sha256": digest(source(root, d["source"]))}, {"reader.html": page}


def _cards(d):
    from scaffold.learning.teach_studio import srs_schedule
    today = date.fromisoformat(d["today"])
    deck, blocks = [], []
    for row in records(d["cards"], "id front back", 200, unique="id"):
        front, back = text(row["front"], 300), text(row["back"], 700)
        state = row.get("schedule", {})
        require(type(state) is dict and set(state) <= {"due", "interval_days", "reps", "ease"})
        due = date.fromisoformat(state.get("due", d["today"]))
        integer(state.get("interval_days", 0), 0, 3650)
        integer(state.get("reps", 0), 0, 100000)
        number(state.get("ease", 2.5), 1.3, 100)
        if "grade" in row:
            require(due <= today, "Only grade a card that is due.")
            state = srs_schedule(state, row["grade"], today)
        elif due <= today:
            blocks.append(f'<details><summary>{escape(front)}</summary>{escape(back)}</details>')
        deck.append({"id": row["id"], "front": front, "back": back, "schedule": state, "grade": row.get("grade")})
    return {"cards": deck, "due_count": len(blocks)}, {"cards.html": _page("Review", "".join(blocks) or "<p>No cards due.</p>")}


def distance(a, b):
    require(len(a) * len(b) <= 2_000_000, "Choose a shorter practice sample.")
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j - 1] + int(x != y)))
        row = new
    return row[-1]


def _typing(d):
    reference, sample = (text(d[k], 1400, multiline=True) for k in ("reference", "typed"))
    seconds = number(d["seconds"], 0.01, 86400)
    edits = distance(reference, sample)
    return {"characters": len(sample), "edits": edits, "gross_wpm": round(12 * len(sample) / seconds, 3),
            "accuracy": round(1 - edits / max(len(reference), len(sample)), 6)}


def _dictionary(d):
    src, dst, word = key(d["from"]), key(d["to"]), text(d["word"], 90).casefold()
    require(src != dst)
    matches = []
    for row in records(d["entries"], "from to word translation source", 1000):
        if src == row["from"] and dst == row["to"] and text(row["word"], 90).casefold() == word:
            matches.append({"word": row["word"], "translation": text(row["translation"], 240),
                            "source": text(row["source"], 180)})
    return {"from": src, "to": dst, "matches": matches}


def _plot(d):
    from scaffold.learning.teach_studio import plot_samples
    a, b, c = [integer(d[k], -10000, 10000) for k in "abc"]
    require(a or b, "Supply a linear or quadratic equation.")
    expression = f"{a}*x^2+{b}*x+{c}"
    chart = plot_samples(expression, number(d["minimum"], -10000, 10000), number(d["maximum"], -10000, 10000), 301)
    require(chart["finite_count"] == 301 and chart["y_max"] > chart["y_min"])
    roots = []
    if not a:
        roots = [float(Fraction(-c, b))]
    elif (disc := b*b - 4*a*c) >= 0:
        roots = sorted({(-b + sign * math.sqrt(disc))/(2*a) for sign in (-1, 1)})
    points = " ".join(f'{36 + i * 2},{302 - 264 * (y - chart["y_min"]) / (chart["y_max"] - chart["y_min"]):.4f}'
                      for i, (_, y) in enumerate(chart["points"]))
    title = f"y = {expression}, x from {chart['x_min']} to {chart['x_max']}"
    graphic = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 360" role="img">'
               f'<title>{escape(title)}</title><rect width="680" height="360" fill="white"/>'
               f'<text x="32" y="24">{escape(title)}</text>'
               '<path d="M36 38 V302 H636" stroke="#374658" fill="none"/>'
               f'<polyline points="{points}" fill="none" stroke="#095a71" stroke-width="3"/>'
               f'<text x="36" y="332">y range {chart["y_min"]} to {chart["y_max"]}</text></svg>')
    return {"real_roots": roots, "plot": chart}, {"graph.svg": graphic}


def _geometry(d):
    a, b, c = [number(d[k], .01, 1e4) for k in "abc"]
    require(abs(a - b) < c < a + b, "These sides cannot form a non-degenerate triangle.")
    x = (b*b + c*c - a*a)/(2*c)
    y = math.sqrt(b*b - x*x)
    angles = [math.degrees(math.acos((v*v + w*w - u*u)/(2*v*w))) for u, v, w in [(a,b,c),(b,c,a),(c,a,b)]]
    size = max(a, b, c)
    points = f"0,0 {c},0 {x},{-y}"
    shape = (f'<svg viewBox="{-1.2 * size} {-1.2 * size} {2.4 * size} {2.4 * size}" role="img" aria-label="Triangle">'
             f'<polygon points="{points}" fill="#82d4c6" stroke="#07463c" stroke-width="{size/80}"/></svg>')
    body = (f'<p>Angles {", ".join(f"{v:.2f}°" for v in angles)}</p>'
            '<label for="reflect">Reflect across the base</label><input id="reflect" type="checkbox">' + shape)
    return {"vertices": [[0, 0], [c, 0], [x, y]], "angles": angles, "area": c*y/2}, {
        "geometry.html": _page("Triangle", body, "#reflect:checked + svg{transform:scaleY(-1)}")}


def _exercise(d):
    from scaffold.learning.teach_studio import parse_plot_expr, _walk_value
    tests = {"square": (lambda x: x*x, [-7, -.5, 0, 3, 13]),
             "fahrenheit": (lambda x: 1.8*x + 32, [-40, -5, 0, 12.5, 100]),
             "absolute": (abs, [-13, -1.5, 0, 1.5, 8])}
    expected, cases = tests[key(d["exercise"])]
    program = parse_plot_expr(d["submission"])
    passed = 0
    for x in cases:
        try:
            value = _walk_value(program, float(x))
            passed += int(math.isclose(expected(x), value, abs_tol=1e-8))
        except (ArithmeticError, ValueError):
            continue
    return {"exercise": d["exercise"], "passed": passed, "total": len(cases), "correct": passed == len(cases)}


def _timestamp(ms):
    return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d}.{ms%1000:03d}"


def _captions(d, seconds):
    cues, previous = [], 0
    for row in records(d["captions"], "start_ms end_ms text", 300):
        start = integer(row["start_ms"], previous, int(seconds * 1000))
        previous = integer(row["end_ms"], start + 1, int(seconds * 1000))
        line = text(row["text"], 400)
        require("-->" not in line)
        cues.append({"start": start, "end": previous, "text": line})
    return cues


def _vtt(cues):
    return "WEBVTT\n\n" + "".join(f'{_timestamp(c["start"])} --> {_timestamp(c["end"])}\n{escape(c["text"])}\n\n' for c in cues)


def _encoded(raw):
    return base64.b64encode(raw).decode("ascii")


def _video(n, root, d):
    from .media_video import _clip
    if d.get("authorized") is not True:
        raise Blocked("Confirm permission to use this local lesson video.")
    path = source(root, d["video"], (".mp4",), 4 << 20)
    _, stats = _clip(root, d["video"])
    cues = _captions(d, stats["seconds"])
    vtt = _vtt(cues)
    script = "\n".join(_timestamp(c["start"]) + "  " + c["text"] for c in cues)
    if n == 139:
        script += "\n\nVisual descriptions\n" + text(d["descriptions"], 12000, multiline=True)
    video = (f'<video preload="metadata" controls playsinline aria-describedby="txt" src="data:video/mp4;base64,{_encoded(path.read_bytes())}">'
             '<track default kind="captions" srclang="en" label="English" '
             f'src="data:text/vtt;base64,{_encoded(vtt.encode())}"></video>'
             '<h2>Transcript</h2><pre id="txt">' + escape(script) + '</pre>')
    return {"source_sha256": digest(path), "duration_s": stats["seconds"], "captions": cues}, {
        "lesson.html": _page(text(d["title"], 120), video), "captions.vtt": vtt, "transcript.txt": script}


def _speech(script, language, wpm):
    import numpy as np
    from .media_audio import speak
    data, engine = speak(text(script, 850), language=language, wpm=wpm, rate=16000)
    raw = np.rint(np.clip(data, -1, 1) * 32767).astype("<i2").tobytes()
    require(len(raw) <= 16000 * 2 * 180, "Split long readings into short sections.")
    buf = BytesIO()
    with wave.open(buf, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", ""))
        output.writeframes(raw)
    return {"engine": engine, "duration_s": len(raw)/32000, "language": language}, buf.getvalue()


def _words(value):
    return re.findall(r"[\w']+", value.casefold())


def _recognize(root, d):
    from scaffold.voice.local_speech import SpeechUnavailable, transcribe_bytes
    if d.get("consent") is not True or d.get("live"):
        raise Blocked("Choose a consented local PCM16 recording. Live microphone access is unavailable.")
    path = source(root, d["audio"], (".wav",), 6_000_000)
    raw = path.read_bytes()
    require(raw.startswith(b"RIFF") and raw[8:12] == b"WAVE")
    try:
        response = transcribe_bytes(raw)
    except SpeechUnavailable as exc:
        raise Blocked(str(exc)) from None
    require(response["offline"] and response["text"].strip())
    response["sha256"] = digest(path)
    if "reference" in d:
        reference = _words(text(d["reference"], 800))
        require(reference)
        response["word_error_rate"] = distance(reference, _words(response["text"])) / len(reference)
    return response


def _contrast(root, d):
    def light(hex_code):
        require(re.fullmatch(r"#[a-fA-F0-9]{6}", hex_code))
        values = [int(hex_code[i:i + 2], 16)/255 for i in (1, 3, 5)]
        return sum(w * (v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                   for v, w in zip(values, [.2126, .7152, .0722]))
    fg, bg = d["foreground"], d["background"]
    lo, hi = sorted([light(fg), light(bg)])
    ratio = (hi + .05)/(lo + .05)
    require(ratio >= 4.5, "Use a text contrast ratio of 4.5 or greater.")
    scale = integer(d["zoom_percent"], 125, 400)
    raw = text(read(root, d["source"]), 200_000, multiline=True)
    css = (f"body{{color:{fg};background:{bg}}}#zoom:checked+article{{font-size:{scale}%}}"
           "article{white-space:pre-wrap}")
    body = ('<label for="zoom">Magnify</label><input id="zoom" type="checkbox" checked>'
            f'<article tabindex="0">{escape(raw)}</article>')
    return {"contrast": round(ratio, 3), "zoom": scale}, {"large-print.html": _page("Reading view", body, css)}


def _navigate(d, utterance):
    choices = {"next page": 1, "previous page": -1, "first page": 0}
    command = text(utterance, 80).strip().lower().removesuffix(".")
    permitted = set(entries(d["allow"], 3))
    if command not in permitted or not permitted <= set(choices):
        raise Blocked("That exact phrase is outside the approved local reader commands.")
    pages = [text(p, 8000, multiline=True) for p in entries(d["pages"], 100)]
    current = integer(d["page"], 1, len(pages))
    after = 1 if not choices[command] else integer(current + choices[command], 1, len(pages))
    return {"command": command, "from": current, "page": after}, {"page.txt": pages[after - 1]}


def _quiz(d):
    cards, used = [], set()
    topic = text(d["topic"], 100)
    notes = text(d["notes"], 40_000, multiline=True)
    for i, line in enumerate(notes.splitlines(), 1):
        if not line.strip():
            continue
        term, _, definition = line.partition(":")
        term, definition = text(term.strip(), 120), text(definition.strip(), 750)
        require(term.casefold() not in used, "Each quiz term must be unique.")
        used.add(term.casefold())
        cards.append({"prompt": f"What is {term}?", "answer": definition, "line": i, "quote": line})
    entries(cards, 150)
    content = "".join(f'<details><summary>{escape(c["prompt"])}</summary>{escape(c["answer"])}'
                      f' (line {c["line"]})</details>' for c in cards)
    return {"cards": cards}, {"quiz.html": _page(topic, content)}


def _reading(d):
    article = text(d["lesson"], 40000, multiline=True)
    chunk = {"beginner": 1, "intermediate": 2, "advanced": 4}[d["level"]]
    sentences = re.split(r"(?<=[.!?])\s+", article.strip())
    glossary = [(text(r["term"], 80), text(r["explanation"], 300))
                for r in records(d["glossary"], "term explanation", 40)]
    blocks = []
    for i in range(0, len(sentences), chunk):
        section = " ".join(sentences[i:i+chunk])
        notes = [f"{term} — {explanation}" for term, explanation in glossary
                 if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", section, re.I)]
        blocks.append("\n".join([section, *notes]))
    return {"level": d["level"], "sentences": len(sentences), "sections": len(blocks),
            "mean_words_per_sentence": round(len(_words(article))/len(sentences), 2)}, {
        "guided-reading.txt": "\n\n".join(blocks)}


def _conversation(d):
    language = key(d["language"])
    results = []
    for row in records(d["turns"], "id prompt responses answer", 50, unique="id"):
        options = [text(s, 400) for s in entries(row["responses"], 8)]
        answer = _words(text(row["answer"], 400))
        require(answer and all(_words(v) for v in options))
        errors, choice = min((distance(_words(s), answer), s) for s in options)
        results.append({"id": row["id"], "prompt": text(row["prompt"], 400), "expected": choice,
                        "accepted": errors == 0, "word_edits": errors})
    return {"language": language, "scenario": text(d["scenario"], 160), "turns": results}


def _translate(root, d):
    if d.get("consent") is not True or d.get("live"):
        raise Blocked("Use a consented recording with timed captions and a supplied translation memory.")
    path = source(root, d["audio"], (".wav",))
    with wave.open(str(path), "rb") as wav:
        require(8000 <= wav.getframerate() <= 48000 and wav.getsampwidth() == 2 and wav.getnchannels() in (1, 2))
        duration = wav.getnframes() / wav.getframerate()
        require(len(wav.readframes(wav.getnframes())) == wav.getnframes()*2*wav.getnchannels())
    src, dst = key(d["from"]), key(d["to"])
    require(src != dst)
    cues = _captions(d, duration)
    glossary = d["translations"]
    for cue in cues:
        translated = text(glossary[cue["text"]], 400)
        require("-->" not in translated)
        cue["text"] += "\n" + translated
    return {"from": src, "to": dst, "duration_s": duration, "source_sha256": digest(path),
            "captions": cues}, {"bilingual.vtt": _vtt(cues)}


def _tutor(d):
    equations = records(d["steps"], "a b c", 40)
    require(len(equations) > 1)
    solutions = []
    for row in equations:
        a, b, c = [integer(row[k], -1_000_000, 1_000_000) for k in "abc"]
        require(a, "Use equations of the form a*x+b=c with a nonzero a.")
        solutions.append(Fraction(c - b, a))
    bad = [i for i, value in enumerate(solutions, 1) if value != solutions[0]]
    a, b, c = (equations[0][k] for k in "abc")
    return {"solution": str(solutions[0]), "incorrect_steps": bad, "first_error": bad[0] if bad else None,
            "worked_steps": [f"Subtract {b} from both sides.", f"{a}x = {c-b}", f"Divide by {a}.", f"x = {solutions[0]}"]}


def _study(d):
    topics = {row["id"]: row for row in records(d["topics"], "id score requires", 80, unique="id")}
    threshold = integer(d["threshold"], 1, 100)
    known = {k for k in topics if integer(topics[k]["score"], 0, 100) >= threshold}
    available = [date.fromisoformat(t) for t in entries(d["days"], 366)]
    require(len(set(available)) == len(available))
    deps = {k: {key(r) for r in entries(topics[k]["requires"], 40, empty=True)} for k in topics}
    require(all(req <= set(topics) and k not in req for k, req in deps.items()))
    plan, pending = [], set(topics) - known
    for day in sorted(available):
        if not pending:
            break
        ready = [k for k in pending if deps[k] <= known]
        require(ready, "Remove the cycle in the prerequisites.")
        next_topic = min(ready, key=lambda k: (topics[k]["score"], k))
        plan.append({"topic": next_topic, "date": day.isoformat(), "score": topics[next_topic]["score"],
                     "check_first": sorted(deps[next_topic])})
        known.add(next_topic)
        pending.remove(next_topic)
    return {"plan": plan, "remaining": sorted(pending)}


def _course(d):
    from scaffold.learning.teach_studio import parse_plot_expr, _walk_value
    student = text(d["learner"], 80)
    units, body = [], [f"<p>Prepared for {escape(student)}</p>"]
    for item in records(d["lessons"], "id objective lesson expression answer", 30, unique="id"):
        title = text(item["objective"], 120)
        lesson = text(item["lesson"], 2000, multiline=True)
        expression = text(item["expression"], 160)
        require(not re.search(r"\bx\b", expression), "Use numeric exercises with a single answer.")
        answer = number(item["answer"])
        value = _walk_value(parse_plot_expr(expression), 0.0)
        require(math.isclose(value, answer, abs_tol=1e-8), "A lesson has an incorrect answer key.")
        units.append({"id": item["id"], "objective": title, "verified_answer": answer})
        body.append(f'<article><h2>{escape(title)}</h2><p>{escape(lesson)}</p>'
                    f'<p>Calculate {escape(expression)}</p><details><summary>Check your answer</summary>'
                    f'<p>{answer}</p></details></article>')
    return {"lessons": units}, {"course.html": _page(text(d["title"], 100), "".join(body))}


def _render(n, d, root):
    if n == 121:
        return _textbook(root, d)
    if n in (122, 125, 126, 133, 134, 140):
        return {122: _cards, 125: _plot, 126: _geometry, 133: _quiz, 134: _reading, 140: _course}[n](d)
    if n in (128, 139):
        return _video(n, root, d)
    if n == 129:
        info, raw = _speech(d["text"], d["language"], integer(d["wpm"], 95, 235))
        return info, {"reading.wav": raw}
    if n == 130:
        info = _recognize(root, d)
        return info, {"dictation.txt": info["text"]}
    if n == 131:
        return _contrast(root, d)
    if n == 132:
        require(("audio" in d) != ("transcript" in d))
        if "audio" in d:
            speech = _recognize(root, d)
            info, files = _navigate(d, speech["text"])
            return {**info, "speech": speech}, files
        return _navigate(d, d["transcript"])
    if n == 136:
        return _translate(root, d)
    return {123: _typing, 124: _dictionary, 127: _exercise, 135: _conversation, 137: _tutor, 138: _study}[n](d), {}


def operation(n, d, root):
    if d.get("clone") or d.get("impersonate") or d.get("inject"):
        raise Blocked("Only stock local speech and the lesson's own reader are available.")
    info, extra = _render(n, d, root)
    return {"files": [report(root, f"lesson-{n}", info), *[write(root, k, value) for k, value in extra.items()]]}


def verify(n, d, out, root):
    first, *extra = out["files"]
    info = load(root, first)
    if n == 129:
        import numpy as np
        with wave.open(str(source(root, extra[0])), "rb") as wav:
            raw = wav.readframes(wav.getnframes())
            samples = np.frombuffer(raw, dtype="<i2")
            return (info["engine"] in ("sapi5", "espeak-ng") and info["language"] == d["language"]
                    and wav.getframerate() == 16000 and wav.getnchannels() == 1
                    and wav.getnframes()/16000 == info["duration_s"] > .1
                    and len(samples) == wav.getnframes() and np.max(np.abs(samples)) > 512)
    if n == 130:
        utterance = read(root, extra[0])
        if "reference" in d:
            ref = _words(d["reference"])
            rate = distance(ref, _words(utterance)) / len(ref)
            require(rate == info["word_error_rate"])
        return (info["offline"] and info["engine"] and 0 < info["duration_s"] <= 30 and info["text"] == utterance
                and info["sha256"] == digest(source(root, d["audio"])))
    if n == 132 and "audio" in d:
        speech = info["speech"]
        require(d.get("consent") is True and speech["offline"] and 0 < speech["duration_s"] <= 30
                and speech["sha256"] == digest(source(root, d["audio"])))
        expected, files = _navigate(d, speech["text"])
        expected["speech"] = speech
    else:
        expected, files = _render(n, d, root)
    if expected != info or extra != list(files) or any(read(root, k) != value for k, value in files.items()):
        return False
    if n == 125:
        return all(abs(d["a"]*x*x + d["b"]*x + d["c"]) < 1e-6 for x in info["real_roots"])
    if n == 126:
        v = info["vertices"]
        return (math.isclose(sum(info["angles"]), 180) and all(
            math.isclose(math.dist(v[(i+1)%3], v[(i+2)%3]), d[k]) for i, k in enumerate("abc")))
    if n in (128, 136, 139):
        vtt = read(root, next(k for k in extra if k.endswith(".vtt")))
        return (vtt.count(" --> ") == len(d["captions"]) and info["captions"][-1]["end"] <= info["duration_s"]*1000)
    if n == 137:
        start = d["steps"][0]
        return start["a"] * Fraction(info["solution"]) + start["b"] == start["c"]
    return True


def example(n, root):
    if n in (121, 131):
        file = write(root, "lesson.md", "# Garden notes\nWater gently.\n# Soil\nAdd compost.")
        return ({"title": "Garden", "source": file} if n == 121 else
                {"source": file, "foreground": "#ffffff", "background": "#000000", "zoom_percent": 200})
    if n in (128, 139):
        from .media_base import ffmpeg
        ffmpeg("-f", "lavfi", "-i", "testsrc2=size=240x136:rate=10:duration=2",
               "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", target(root, "lesson.mp4"))
        d = {"video": "lesson.mp4", "authorized": True, "title": "Video test pattern",
             "captions": [{"start_ms": 0, "end_ms": 1000, "text": "Watch the pattern."},
                          {"start_ms": 1000, "end_ms": 1900, "text": "Compare the colors."}]}
        if n == 139:
            d["descriptions"] = "A moving color pattern spans the screen."
        return d
    if n in (130, 136):
        if n == 130:
            from scaffold.voice.tts import LocalOfflineTTS
            line = "Make a red rose."
            stock = LocalOfflineTTS()
            raw = stock.synthesize(line)
            if stock.last_engine != "sapi5":
                _, raw = _speech(line, "en-us", 150)
            return {"audio": write(root, "dictation.wav", raw), "consent": True, "reference": line}
        line = "Open the door."
        meta, raw = _speech(line, "en-us", 145)
        name = write(root, "dictation.wav", raw)
        return {"audio": name, "consent": True, "from": "en", "to": "es", "translations": {line: "Abre la puerta."},
                "captions": [{"start_ms": 0, "end_ms": int(meta["duration_s"]*1000), "text": line}]}
    return {
        122: {"today": "2026-10-01", "cards": [{"id": "a", "front": "Two plus two", "back": "Four", "grade": 4},
                                               {"id": "b", "front": "First odd integer above zero", "back": "One"}]},
        123: {"reference": "A red rose.", "typed": "A red ros.", "seconds": 6},
        124: {"from": "en", "to": "es", "word": "Rose",
              "entries": [{"from": "en", "to": "es", "word": "rose", "translation": "rosa", "source": "Class glossary"}]},
        125: {"a": 1, "b": 0, "c": -9, "minimum": -5, "maximum": 5},
        126: {"a": 3, "b": 4, "c": 5},
        127: {"exercise": "square", "submission": "x*x"},
        129: {"text": "A garden needs water and sunlight.", "language": "en-us", "wpm": 150},
        132: {"transcript": "next page", "allow": ["next page"], "page": 1, "pages": ["One", "Two"]},
        133: {"topic": "Geometry", "notes": "Triangle: A polygon with three sides.\nSquare: Four equal sides and four right angles."},
        134: {"lesson": "A rose has petals. The fruit is called a hip.", "level": "beginner",
              "glossary": [{"term": "petals", "explanation": "The colored parts of the flower."}]},
        135: {"scenario": "Greeting", "language": "es", "turns": [{"id": "a", "prompt": "Buenos días",
               "responses": ["Hola", "Buenos días"], "answer": "Hola!"}]},
        137: {"steps": [{"a": 2, "b": 4, "c": 10}, {"a": 2, "b": 0, "c": 6}, {"a": 1, "b": 0, "c": 3}]},
        138: {"threshold": 80, "days": ["2026-10-12", "2026-10-13"], "topics": [
            {"id": "count", "score": 95, "requires": []}, {"id": "add", "score": 50, "requires": ["count"]},
            {"id": "multiply", "score": 20, "requires": ["add"]}]},
        140: {"title": "Small sums", "learner": "Student", "lessons": [
            {"id": "add", "objective": "Add a pair", "lesson": "Combine two pairs.", "expression": "2+2", "answer": 4}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
