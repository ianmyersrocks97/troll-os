"""The local Genie action boundary. Only typed settings cross into saved tools.

A plan never contains a filesystem path, a renderer-provided command, or a
serialized Python callable. Only the desk's three text operations are available
to the model. A studio action must originate in a locally parsed request or an
explicitly selected, validated recipe.
"""
from __future__ import annotations

import copy
import difflib
import re
import textwrap
import uuid
from pathlib import Path
from typing import Any

from scaffold.creative.design import ActionError, COLORS
from scaffold.exec_graph import graph as eg

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


LABELS = {
    "summarize_note": "Summarize the supplied note with source sentence numbers",
    "compare_docs": "Compare the two supplied texts and save the changes",
    "prepare_brief": "Prepare a brief from the supplied notes",
    "pdf": "Create a PDF document",
    "docx": "Create a Word document",
    "rose": "Create a 3D rose on this device and export a GLB",
    "sculta": "Model a part with Sculta",
    "illustration": "Draw a 2D rose and save a PNG",
    "film": "Render a short animated rose film with FFmpeg",
    "game": "Build a playable rose collecting game for the browser",
    "music": "Compose an original instrumental loop and export a WAV",
}
TEXT_ACTIONS = ("summarize_note", "compare_docs", "prepare_brief")
ROSE_ACTIONS = ("rose", "illustration", "film", "game")
_MOODS = ("gentle", "dark", "upbeat", "dreamy")
_COLOR_WORD = re.compile(r"#[a-f0-9]{6}\b|\b(?:" + "|".join(COLORS) + r")\b")
_PETALS = re.compile(r"\b(\d{1,6})[\s-]*petal(?:s|led|ed)?\b|\bpetal(?:s| count)?\s*(?:to|=|of|:)?\s*(\d+)\b")


# A word boundary also occurs within ".5", "-5" and "1/5". Never
# reinterpret the trailing digits of such a quantity as a whole setting.
_PARTIAL_SETTING = re.compile(
    r"(?:[.,]|[−+/\-]\s*)\d+[\s-]*(?:bpm|beats per minute|sec(?:ond)?s?|s|petal(?:s|led|ed)?)\b"
)


def _number(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ActionError(f"Choose {label} between {low} and {high}.")
    return value


def portable_recipe(recipe: dict) -> dict:
    """Closed, versioned, data-only format, identical on desktop and in a Circle."""
    if (type(recipe) is not dict or set(recipe) != {"version", "action", "params"}
            or type(recipe["version"]) is not int or recipe["version"] != 1
            or type(recipe["action"]) is not str or type(recipe["params"]) is not dict):
        raise ActionError("Select a supported version 1 tool.")
    action, p = recipe["action"], recipe["params"]
    if action == "circle_slot":
        from .circle_slots import clean_slot
        return clean_slot(recipe)
    if action == "sculta":
        from scaffold.creative.sculta.model import clean
        args = clean(p)
    elif action in ROSE_ACTIONS:
        keys = {"petal_count", "petal_color"}
        if action == "film":
            keys.add("seconds")
        if set(p) != keys or not isinstance(p["petal_color"], str) or not re.fullmatch(
                r"#[a-fA-F0-9]{6}", p["petal_color"]):
            raise ActionError("Choose a petal count and a six-digit hex color.")
        args = {"petal_count": _number(p["petal_count"], 5, 36, "a petal count"),
                "petal_color": p["petal_color"].upper()}
        if action == "film":
            args["seconds"] = _number(p["seconds"], 1, 30, "a clip length in seconds")
    elif action == "music" and set(p) == {"bpm", "mood", "seconds"} and p["mood"] in _MOODS:
        args = {"bpm": _number(p["bpm"], 45, 200, "a tempo"),
                "mood": p["mood"], "seconds": _number(p["seconds"], 2, 90, "a duration in seconds")}
    else:
        raise ActionError("Only tools with public, typed controls can be shared.")
    return {"version": 1, "action": action, "params": args}


def _recipe(action, **params):
    return {"version": 1, "action": action, "params": params}


def describe(recipe):
    if recipe["action"] == "circle_slot":
        from .circle_slots import describe_slot
        return describe_slot(recipe)
    if recipe["action"] == "code_memory":
        from .code_memory import describe as code_label
        return code_label(recipe["params"])
    if recipe["action"] == "engine":
        from .engine_intent import describe as engine_label
        return engine_label(recipe["params"])
    if recipe["action"] == "operation":
        from .operation_intent import describe as operation_label
        return operation_label(recipe["params"])
    if recipe["action"] == "scout":
        return recipe["params"]["label"]
    if recipe["action"] == "f18_studio":
        from .sequential_planner import describe_f18
        return describe_f18(recipe["params"])
    if recipe["action"] == "sequential_plan":
        from .sequential_planner import describe_sequential
        return describe_sequential(recipe["params"])
    label = LABELS[recipe["action"]]
    p = recipe["params"]
    if recipe["action"] == "sculta":
        from scaffold.creative.sculta.model import describe as part_description
        return part_description(p)
    if recipe["action"] in ROSE_ACTIONS:
        label += f" · {p['petal_count']} petals · {p['petal_color']}"
    if recipe["action"] == "music":
        label += f" · {p['mood']} · {p['bpm']} BPM"
    if "seconds" in p:
        label += f" · {p['seconds']} s"
    return label


def recognize(text: str, previous: dict | None = None) -> dict | None:
    """Match narrow local operations, and leave other requests to the planner."""
    words = re.sub(r"^(?:hey\s+)?(?:trollie|troll os|tee|genie|hive|hexgenie)\b[\s,!.:-]*", "", text.strip(), flags=re.I)
    low = words.lower()
    if (re.search(r"\b(?:do not|don['’]t|never|cancel|stop|undo)\b", low.partition(":")[0])
            or re.match(r"^(?:what|why|when|which|where|how|is|are|does|who|tell me about|explain)\b", low)):
        return None
    head, _, content = words.partition(":")
    if content.strip():
        if re.search(r"\b(?:summari[sz]e|summar[yí]|tldr|condense)\b", head, re.I):
            return _recipe("summarize_note", text=content.strip())
        if re.search(r"\b(?:compare|diff)\b", head, re.I):
            pair = re.split(r"\s+(?:vs\.?|versus|\|\||---)\s+", content.strip(), 1, flags=re.I)
            if len(pair) != 2:
                raise ActionError("Separate the two texts with 'versus'.")
            return _recipe("compare_docs", left=pair[0], right=pair[1])
        if re.search(r"\b(?:brief|briefing|memo)\b", head, re.I) and not re.search(r"\b(?:docx|pdf)\b", head, re.I):
            return _recipe("prepare_brief", text=content.strip())
        doc = re.search(r"\b(pdf|docx|word document)\b", head, re.I)
        if doc:
            label = head[doc.end():].strip(" ,.-")
            label = re.sub(r"^(?:called|titled|named|of|for)\s+", "", label, flags=re.I)
            return _recipe("pdf" if doc[1].lower() == "pdf" else "docx", title=label or "Notes", text=content.strip())
    low = spoken_settings(low)
    if not re.search(r"\broses?\b", low) and (not previous or previous.get("action") == "sculta"):
        from scaffold.creative.sculta.model import interpret
        part = interpret(low, previous["params"] if previous else None)
        if part:
            return _recipe("sculta", **part)
    durations = list(re.finditer(r"\b(\d{1,6})[\s-]*(?:sec(?:ond)?s?|s)\b", low))
    seconds = durations[0] if durations else None
    base = portable_recipe(previous) if previous is not None else None
    editing_music = base and base["action"] == "music"
    if (editing_music or re.search(r"\b(music|instrumental|soundtrack|beat|loop|song)\b", low)) and not re.search(
            r"\b(video|game|movie|play|import|edit|transcribe|lyrics|sing|vocals|cover|by)\b", low):
        p = base["params"] if editing_music else {"bpm": 96, "mood": "gentle", "seconds": 12}
        if len(durations) > 1 or _PARTIAL_SETTING.search(low):
            raise ActionError("Use whole positive beats per minute and seconds.")
        tempos = list(re.finditer(r"\b(\d{1,6})[\s-]*(?:bpm|beats per minute)\b|"
                                  r"\btempo (?:to |of )?(\d{1,6})\b(?![.,/]\d)", low))
        tempo = tempos[0] if tempos else None
        if len(tempos) > 1 or (not tempo and re.search(r"\b(?:bpm|beats per minute|tempo)\b", low)):
            raise ActionError("Give a tempo from 45 to 200 beats per minute.")
        if not seconds and re.search(r"\bsec(?:ond)?s?\b|\d[\s-]*s\b", low):
            raise ActionError("Give a duration from 2 to 90 whole seconds.")
        mood = next((m for m in _MOODS if re.search(rf"\b{m}\b", low)), p["mood"])
        result = portable_recipe(_recipe("music", bpm=int(tempo[1] or tempo[2]) if tempo else p["bpm"],
                                         mood=mood, seconds=int(seconds[1]) if seconds else p["seconds"]))
        if editing_music and result == base and not re.search(r"\b(?:same|again|repeat)\b", low):
            raise ActionError("Tell me which tempo, mood or duration to change.")
        return result
    if not re.search(r"\broses?\b", low) and not (base and base["action"] in ROSE_ACTIONS):
        return None
    if re.search(r"\b(game|platformer|arcade)\b", low):
        action = "game"
    elif re.search(r"\b(video|movie|animation|clip|film|animate|mp4)\b", low):
        action = "film"
    elif re.search(r"\b3[ -]?d\b", low) and not re.search(r"\b2[ -]?d\b", low):
        action = "rose"
    elif re.search(r"\b(2[ -]?d|picture|image|art|png|illustration|draw|paint|sketch|poster)\b", low):
        action = "illustration"
    elif re.search(r"\b(3[ -]?d|model|glb|mesh|sculpt)\b", low):
        action = "rose"
    elif base and base["action"] in ROSE_ACTIONS:
        action = base["action"]
    elif re.search(r"\b(create|generate|make|build|design|want)\b", low):
        action = "rose"
    else:
        return None
    p = (base or {}).get("params", {})
    # Accept the common dictation homophone only for a counted flower
    # setting. Leave the transcript and all literal document copy untouched.
    if re.search(r"\b(?:with|having|has)\s+(?:[\w-]+\s+){1,2}pedals?\b", low):
        low = spoken_settings(re.sub(r"\bpedals?\b", "petals", low))
    counts = list(_PETALS.finditer(low))
    if action == "film" and (len(durations) > 1 or _PARTIAL_SETTING.search(low)
                             or (not seconds and re.search(r"\bsec(?:ond)?s?\b|\d[\s-]*s\b", low))):
        raise ActionError("Choose one whole clip length between 1 and 30 seconds.")
    if (len(counts) > 1 or _PARTIAL_SETTING.search(low)
            or re.search(r"\bpetal(?:s| count)?\s*(?:to|=|of|:)?\s*(?:[−+.,/-]\d|\d+[.,/]\d)", low)
            or re.search(r"\b(?:hundred|thousand|million)\b.{0,24}\bpetals?\b", low)):
        raise ActionError("Choose a single whole petal count between 5 and 36.")
    count = counts[0] if counts else None
    if not count and not seconds and re.search(
            r"\broses?\s+(?:with|having|has|was)\s+(?:\d+|[a-z]+(?:ty|teen))\b", low):
        raise ActionError("I heard a number. Give the petal count explicitly, such as 21 petals.")
    colors = list(_COLOR_WORD.finditer(low))
    color = colors[-1][0] if colors else p.get("petal_color", "red")
    args = {"petal_count": int(count[1] or count[2]) if count else p.get("petal_count", 14),
            "petal_color": COLORS.get(color, color)}
    if action == "film":
        args["seconds"] = int(seconds[1]) if seconds else p.get("seconds", 5)
    return portable_recipe(_recipe(action, **args))


def spoken_settings(low):
    from scaffold.capabilities.media_language import creator_settings
    return creator_settings(low)


def studio_plan(recipe, binding):
    """Bind the exact inputs to a stable public action, using only a digest in the graph."""
    name = recipe["action"]
    if name == "sculta":
        from scaffold.creative.sculta.model import available
        if not available():
            raise ActionError("This device needs the verified Sculta CLI to create this part.")
    label = describe(recipe)
    nodes = [{"node_id": "step_1", "depends_on": [], "layer1_plain_english": label,
              "layer2_param_refs": [], "layer3_execution": {"engine": "mcp_tool",
              "tool_name": name, "command_template": name + "()", "deterministic": False}}]
    model_calls = 0
    planner = "studio"
    if name == "sequential_plan":
        from .sequential_planner import step_labels
        labels = step_labels(recipe["params"])
        model_calls = int(recipe["params"].get("model_calls") or 0)
        planner = str(recipe["params"].get("planner_model") or "sequential")
        # Keep one verifiable execution node whose layer1 summary lists all sequential steps,
        # and expose per-step labels in the plan response for clear T2 Plan Review.
        nodes[0]["layer1_plain_english"] = " | ".join(labels)[:256]
    graph = {
        "graph_id": str(uuid.uuid4()), "schema_version": "1.0.0", "status": "draft",
        "agent": {"pantheon_id": "daedalus", "mcp_server": "studio"},
        "intent": {"raw_dialogue": "", "input_sha256": binding, "distilled_prompt": name,
                   "deliverable_summary": label[:512]},
        "parameters": {},
        "nodes": nodes,
    }
    eg.validate(graph, studio_drivers(recipe, lambda: False))
    planned = {"status": "planned", "stage": "local_sequential" if model_calls else "deterministic",
               "planner": planner, "data_class": "P0",
               "model_calls": model_calls, "requires_approval": True, "why_line": label, "graph": graph}
    if name == "sequential_plan":
        from .sequential_planner import step_labels
        planned["sequential_steps"] = step_labels(recipe["params"])
    return planned


def _source_text(args):
    return next((args[k].strip() for k in ("text", "body", "content", "note", "source_text", "notes")
                 if isinstance(args.get(k), str) and args[k].strip() and not args[k].strip().startswith("p0ref:")), "")


def desk_binding(graph, request_text):
    """Validate the real inputs before requesting approval. Models cannot invent missing notes."""
    g = checked_graph(graph, desk_drivers())
    for node in g["nodes"]:
        deps = node["depends_on"]
        name, args, _ = eg.parse_command(node["layer3_execution"]["command_template"], eg.values_of(g))
        if deps:
            if name == "compare_docs" and len(deps) != 2:
                raise ActionError("I need two source documents to compare.")
            continue
        sources = [args.get("left"), args.get("right")] if name == "compare_docs" else [_source_text(args)]
        for value in sources:
            if (not isinstance(value, str) or not value.strip() or value.strip().startswith("p0ref:")
                    or len(value) > 32768 or value.strip() not in request_text):
                raise ActionError("Include both texts to compare." if name == "compare_docs" else
                                  "Include the note itself so I can use your words. Try “Summarize this note: …”.")
    return g


def _desk(name, args, inputs, out):
    text = _source_text(args)
    if inputs:
        text = "\n".join(f.read_text(encoding="utf-8") for f in inputs)
    if name == "compare_docs":
        pair = [f.read_text(encoding="utf-8") for f in inputs] or [args.get("left"), args.get("right")]
        if len(pair) != 2 or not all(isinstance(v, str) and v.strip() and not v.startswith("p0ref:") for v in pair):
            raise ActionError("I need both texts. Try “Compare: first version versus second version”.")
        lines = list(difflib.unified_diff(pair[0].splitlines(), pair[1].splitlines(),
                                          fromfile="First", tofile="Second", lineterm=""))
        result = "\n".join(lines) or "The two texts have identical lines."
    else:
        if not text:
            raise ActionError("I need the note itself. Try “Summarize this note: …” and include its text.")
        if len(text) > 32768:
            raise ActionError("The note is too long for this action.")
        from scaffold.docs_pipeline.local_summary import extractive_summary_contract
        data = extractive_summary_contract(text, max_sentences=3, max_chars=1600)
        if not data.get("ok"):
            raise ActionError("Use shorter sentences so the summary fits.")
        result = data["summary"] + "\n\nSource sentences " + ", ".join(str(i + 1) for i in data["source_indices"])
        if name == "prepare_brief":
            items = [s.strip() for s in re.split(r"[\n]+|(?<=[.!?])\s+", text)
                     if re.search(r"\b(need|must|will|todo|due|next|by|should|action)\b", s, re.I)]
            result = "# Brief\n\n" + result + "\n\n## Commitments\n\n" + (
                "\n".join("- " + i for i in items) if items else "No commitments identified in the supplied text.")
    path = out / (name + ".txt")
    path.write_text(result + "\n", encoding="utf-8")
    return path


def desk_drivers() -> eg.Drivers:
    def driver(name):
        return eg.Action(lambda args, inputs, out: _desk(name, args, inputs, out), deterministic=True)
    return {"desk": {name: driver(name) for name in TEXT_ACTIONS}}


def studio_drivers(recipe, stop, code_state=None, live_ctx=None) -> eg.Drivers:
    name = recipe["action"]

    def invoke(args, inputs, out):
        if args or inputs or stop():
            raise ActionError("This run was interrupted.")
        params = recipe["params"]
        if name == "code_memory":
            from .code_memory import run as run_code
            if code_state is None:
                raise ActionError("Open this code map from the current profile.")
            return run_code(params, out, stop, code_state)
        if name == "engine":
            from .engine_intent import run as run_engine
            return run_engine(params, out, stop)
        if name == "operation":
            from .operation_intent import run as run_operation
            return run_operation(params, out, stop)
        if name == "scout":
            from scaffold.scout.scout import run as run_scout
            return run_scout(params, out, stop)
        if name == "f18_studio":
            from .sequential_planner import run_f18
            return run_f18(params, out, stop)
        if name == "sequential_plan":
            from .sequential_planner import run_sequential
            return run_sequential(
                params, out, stop,
                task_id=live_ctx.get("task_id") if isinstance(live_ctx, dict) else None,
                schedule=live_ctx.get("schedule") if isinstance(live_ctx, dict) else None,
            )
        if name in TEXT_ACTIONS:
            return _desk(name, params, [], out)
        if name == "sculta":
            from scaffold.creative.sculta.model import create as make_part
            return make_part(params, out, stop)
        if name in ("docx", "pdf"):
            from scaffold.docs_pipeline.office_studio import create_docx, create_simple_pdf
            dest = out / ("document." + name)
            lines = params["text"].splitlines()
            if name == "docx":
                create_docx(params["title"], lines, dest, out)
            else:
                create_simple_pdf(params["title"], [v for s in lines for v in textwrap.wrap(s, 82) or [""]], dest, out)
            return dest
        from scaffold.creative.rose_studio import create
        safe = portable_recipe(recipe)
        return create(name, safe["params"], out, stop)

    return {"studio": {name: eg.Action(invoke, deterministic=False)}}


def checked_graph(graph, drivers):
    """Never trust an asserted command label, cached step, or model-supplied sandbox."""
    g = copy.deepcopy(graph)
    eg.validate(g, drivers)
    if len(g["nodes"]) > 12:
        raise ActionError("Choose at most 12 steps per request.")
    for node in g["nodes"]:
        layer = node["layer3_execution"]
        name, _, _ = eg.parse_command(layer["command_template"], eg.values_of(g))
        if name != layer["tool_name"]:
            raise ActionError("The requested action and its label disagree.")
        node.pop("state", None)
        layer.pop("resolved_command", None)
    g["agent"].pop("sandbox_root", None)
    g.pop("crystallization", None)
    return g
