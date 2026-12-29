"""EXTEND Scout with a local, static comparison against the supplied historical map.

Input is the approved snapshot, never a filesystem root. Only fixed search expressions
are compiled. No project imports, execution, model loading or outbound requests.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import re
import time

from scaffold import code_scope

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_SECONDS = 15
# Ian's HIVE technology audit prompt, 501-600. Reference IDs only.
_PATTERNS = r"""
501 networkx|rustworkx|graphlib find_cycle|simple_cycles|cycle_detection;topological_generations|ready_batches|get_ready;dag_longest_path|critical_path;descendants|downstream_impact;transitive_reduction
506 sqlite3?|better-sqlite3|fts5|rusqlite trigram;snippet\(|highlight\(;sqlite3session_changeset|createSession;sqlite3changeset_apply|applyChangeset|onConflict;sqlite3changeset_invert|invertChangeset
511 ffmpeg|libavfilter|ffmpegkit freezedetect;blackdetect;silencedetect;cropdetect;\bidet\b
516 scipy[.]signal|scipy|signal_processing correlate\(|correlation_lags;clock_drift|drift_ppm|delay_slope;welch\(|power_spectral_density;coherence\(|magnitude_squared_coherence;find_peaks|peak_prominences|debounce
521 opencv|cv2|calib3d calibrateCamera|camera_intrinsics;undistort|initUndistortRectifyMap;solvePnP|estimatePose;stereoCalibrate|stereoRectify;projectPoints|reprojection_error
526 open3d|o3d[.]|pointcloud voxel_down_sample|VoxelGrid;segment_plane|plane_segmentation;cluster_dbscan|DBSCAN;oriented_bounding_box|OrientedBoundingBox;hidden_point_removal|visible_points
531 skimage|scikit-image|ndimage connectedComponents|measure[.]label|regionprops;euler_number|EulerCharacteristic;find_contours|findContours|hit_polygon;profile_line|intensity_profile;eccentricity|regionprops_table|centroid
536 playwright|puppeteer|browsercontext has_touch|hasTouch|touchscreen|isMobile;timezone_id|timezoneId|emulateTimezone;locale[ :=]|Intl[.]NumberFormat;set_geolocation|setGeolocation|geofence;color_scheme|colorScheme|prefers-color-scheme
541 sherpa[-_]onnx|sherpaonnx KeywordSpotter|keyword_spotter|wake[_-]?word;VoiceActivityDetector|silero_vad|barge[_-]?in;SpokenLanguageIdentification|language_id;OfflinePunctuation|OnlinePunctuation|add_punctuation;AudioTagging|audio_tagging|sound_event
546 transformers|huggingface|from_pretrained clip-vit-base-patch32|CLIPModel;depth-anything-v2-small|DepthAnything;bert-base-NER|TokenClassification;bart-large-mnli|zero-shot-classification;owlvit-base-patch32|OwlViT
551 gitpython|libgit2|simple-git|pygit2 git[[:space:]]+worktree|add_worktree;range-diff|range_diff;git[[:space:]]+bisect|bisect_run;git[[:space:]]+blame|blame_file;git[[:space:]]+bundle|create_bundle
556 ortools|or-tools|cp_model|pywraplp|pywrapcp knapsack|passage_selection;linear_sum_assignment|LinearSumAssignment|worker_assignment;job_shop|add_no_overlap|AddNoOverlap;bin_packing|binpacking;AddDisjunction|drop_penalty
561 pandas|polars|dataframe merge_asof|join_asof;rolling\(|rolling_quantile;[.]compare\(|config_drift;[.]explode\(|unnest\(;pd[.]cut|pandas[.]cut|utilization_bins
566 pypdf|pypdf2|pymupdf|pdfreader|fitz page_labels|get_page_labels;[.]outline|get_toc|get_destination_page_number;attachment_list|[.]attachments|embfile_names;get_fields|AcroForm;xmp_metadata|xmpMetadata|get_xml_metadata
571 fonttools|ttfont|freetype getBestCmap|cmap|glyph_coverage;hmtx|advanceWidth|get_advance;getDebugName|getName\(|nameID;instantiateVariableFont|varLib[.]instancer;pyftsubset|fontTools[.]subset|Subsetter
576 shapely|geos|jsts voronoi_polygons|voronoi_diagram;point_on_surface|representative_point;polygonize_full|polygonize;coverage_simplify|simplifyCoverage;make_valid|makeValid
581 trimesh|meshio|mesh_processing body_count|mesh[.]split|only_watertight;center_mass|center_of_mass;compute_stable_poses|stable_poses;moment_inertia|inertia_tensor;bounding_cylinder|bounding_sphere|collision_proxy
586 onnxruntime|onnxruntime-gpu|InferenceSession|Microsoft[.]ML[.]OnnxRuntime enable_profiling|end_profiling;io_binding|iobinding|bind_output;optimized_model_filepath|graph_optimization_level;intra_op_num_threads|inter_op_num_threads;qdq_loss_debug|create_activation_matching|collect_activations
591 sklearn|scikit-learn GroupKFold|StratifiedGroupKFold;TimeSeriesSplit|walk_forward;calibration_curve|CalibrationDisplay;TunedThresholdClassifierCV|decision_threshold;permutation_importance|permutation_feature
596 transformers|huggingface_hub|TableTransformer table-transformer-detection;table-transformer-structure-recognition;trocr-small-handwritten|TrOCR;google[/_-]+deplot|DePlot;roberta-base-squad2|squad_v2
"""

# Labels and optional native equivalents. A known function name is a lead, not
# proof that a different project implemented the same semantics.
_GROUPS = (
    ("Graph traversal", "Cycle detection;Ready batches;Critical path;Downstream impact;Transitive reduction",
     "work_graph", "_cycle_run _batches_run _path_run _impact_run _simplify_run"),
    ("SQLite", "Trigram search;Matched excerpts;Create changeset;Apply changeset with conflicts;Invert changeset",
     "record_recovery", "_lookup_run _excerpt_run _packet_run _review_run _undo_run"),
    ("FFmpeg", "Freeze detection;Black frames;Silence detection;Crop detection;Interlace detection",
     "recording_checks", "_freeze_run _black_run _dropout_run _border_run _interlace_run"),
    ("Signal processing", "Cross-correlation;Clock drift;Power spectrum;Spectral coherence;Peak detection",
     "signal_timing", "_delay_run _drift_run _interference_run _coherence_run _trigger_run"),
    ("Camera geometry", "Camera calibration;Lens correction;Camera pose;Stereo calibration;Reprojection error",
     "camera_calibration", "_lens_run _correct_run _pose_run _stereo_run _drift_run"),
    ("Point clouds", "Voxel downsampling;Plane segmentation;Density clustering;Oriented bounds;Hidden point removal",
     "room_scan", "_preview_run _plane_run _cluster_run _box_run _visible_run"),
    ("Image measurement", "Connected components;Euler number;Contours;Intensity profile;Region properties",
     "visual_measure", "_islands_run _cutout_run _hit_run _glow_run _orb_run"),
    ("Browser replay", "Touch emulation;Time zone;Locale;Geolocation;Color scheme",
     "web_replay", "_touch_run _zones_run _locales_run _path_run _theme_run"),
    ("Speech", "Wake word;Voice activity;Language detection;Punctuation;Sound tagging",
     "listening", "_wake_run _pause_run - - -"),
    ("Model inference", "Visual style;Depth estimation;Named entities;Inbox classification;Open vocabulary detection", "", ""),
    ("Git", "Worktrees;Range comparison;Bisection;Line attribution;Bundles",
     "code_history", "_checkout_run _patches_run _boundary_run _blame_run _handoff_run"),
    ("Optimization", "Knapsack;Assignment;Job scheduling;Bin packing;Optional stops",
     "planning", "select_passages assign_devices reserve_pipeline pack_drives choose_stops"),
    ("Data analysis", "As-of joins;Rolling statistics;Configuration drift;Explode rows;Utilization bins",
     "run_history", "snapshot_at_failure queue_waits config_drift call_accounting context_bands"),
    ("PDF", "Page labels;Outline;Attachments;Form fields;XMP metadata",
     "pdf_structure", "_labels_run _ranges_run _attachments_run _forms_run _metadata_run"),
    ("Fonts", "Glyph coverage;Advance widths;Font identity;Variable font instance;Font subset",
     "font_grid", "_missing_run _width_run _identity_run _static_run _pack_run"),
    ("Planar geometry", "Voronoi regions;Interior point;Polygonization;Coverage simplification;Geometry repair",
     "plane_geometry", "_territory_run _label_run _walls_run _simplify_run _repair_run"),
    ("Mesh geometry", "Connected bodies;Center of mass;Stable poses;Inertia tensor;Collision proxy",
     "mesh_props", "_bodies_run _balance_run _poses_run _inertia_run _proxy_run"),
    ("ONNX Runtime", "Profiling;I/O binding;Graph optimization;CPU threads;Quantization debugging",
     "onnx_tuning", "operator_timing buffer_reuse cache_model cpu_contention quantization_error"),
    ("Validation", "Grouped folds;Time series split;Calibration;Threshold tuning;Permutation importance",
     "router_checks", "split_by_project replay_forward confidence_report choose_cutoff audit_features"),
    ("Document models", "Table detection;Table structure;Handwriting;Chart values;Extractive question answering", "", ""),
)
_MODELS = {
    546: "openai/clip-vit-base-patch32", 547: "depth-anything/Depth-Anything-V2-Small-hf",
    548: "dslim/bert-base-NER", 549: "facebook/bart-large-mnli", 550: "google/owlvit-base-patch32",
    596: "microsoft/table-transformer-detection", 597: "microsoft/table-transformer-structure-recognition",
    598: "microsoft/trocr-small-handwritten", 599: "google/deplot", 600: "deepset/roberta-base-squad2",
}
_EXTRA = {
    501: "CycleError|is_directed_acyclic_graph", 502: "TopologicalSorter|topological_sort",
    503: "longest_path", 504: "downstream_nodes", 505: "reduce_transitive_edges",
    516: "cross_correlation|crosscorrelation", 518: "periodogram", 520: "peak_local_max",
    531: "connected_components", 536: "emulate_touch", 541: "hotword", 542: "voice_activity",
    543: "detect_language|spoken_language", 544: "restore_punctuation|punctuator",
    545: "audio_classifier", 546: "zero_shot_image_classification", 547: "depth_estimation",
    548: "named_entity_recognition", 549: "zero_shot_classification", 550: "open_vocabulary_detection",
    557: "hungarian_algorithm", 561: "asof_join", 562: "sliding_window_view",
    572: "get_advance_width", 576: "Voronoi", 580: "repair_geometry",
    586: "session_profiling", 596: "detect_tables", 597: "table_structure", 598: "handwriting",
    599: "chart_to_table", 600: "extractive_qa",
}


def _pattern(terms):
    """Only trusted map expressions. Test plain anchors first to avoid 120 full regex scans."""
    terms = terms.lower().replace("[[:space:]]", r"\s").replace("[.]", r"\.")
    anchors = tuple(re.search(r"[a-z0-9_]+", t.replace(r"\b", ""))[0] for t in terms.split("|"))
    return anchors, re.compile(terms)


def _rules():
    for line, (family, labels, module, functions) in zip(_PATTERNS.strip().splitlines(), _GROUPS, strict=True):
        start, shared, operations = line.split(" ", 2)
        group = _pattern(shared)
        for i, (label, op, symbol) in enumerate(zip(labels.split(";"), operations.split(";"),
                                                    functions.split() or ["-"] * 5, strict=True)):
            n = int(start) + i
            if n in _EXTRA:
                op += "|" + _EXTRA[n]
            if 551 <= n <= 555:
                # git(repo, "blame", ...), ["git", "blame"] and similar argv forms.
                op += r"""|\bgit["'\s,(]{1,10}(?:repo,\s*["'])?""" + ("worktree", "range-diff", "bisect", "blame", "bundle")[i]
            yield n, label, family, group, _pattern(op), module, symbol


_RULES = tuple(_rules())
_CHECKPOINTS = {n: re.compile(r"[/_.-]+".join(name.lower().replace("/", "-").split("-")))
                for n, name in _MODELS.items()}
_REFERENCE = re.compile(r"(?:^|[/_.-])(?:docs?|tests?|specs?|examples?|fixtures?|prompts?|reports?|catalogs?|recipes?|benchmarks?)(?:[/_.-]|$)")
_DECLARED = re.compile(r"(?:requirements[^/]*\.txt|package(?:-lock)?\.json|pyproject\.toml|cargo\.toml|go\.mod|.*\.lock|pom\.xml|.*\.csproj|setup\.py)$")
_DEFINITION = re.compile(r"^def ([a-z_]\w*)\(", re.M)
_TOOL = re.compile(r"^ {0,12}tool\( {0,8}(\d{1,4}), {0,8}(\w+),", re.M)
_ALIAS = re.compile(r"^from [\w.]+ import (\w+) as (\w+) *$", re.M)
_KEPT = dict(zip((*range(543, 551), *range(596, 601)), (*range(663, 671), *range(716, 721))))


@dataclass(frozen=True)
class _Hit:
    path: str
    line: int
    kind: str
    clue: str

    def cite(self):
        return f"{self.kind} \x60{self.path}:{self.line}\x60 ({self.clue})"


def _kind(path):
    """The normal picker passes source only. Recognize supplied metadata separately."""
    name = path.rsplit("/", 1)[-1]
    if name.endswith((".gguf", ".onnx", ".safetensors", ".bin", ".pem", ".key", ".pt", ".ckpt")):
        return None
    if re.search(r"(?:^|[/_.-])(?:tests?|fixtures?|specs?)(?:[/_.-]|$)", path):
        return "test"
    if _REFERENCE.search(path) or name == "technology.py":
        return "reference"
    if re.search(r"(?:^|/)(?:receipts?|evidence)/", path):
        return "receipt"
    if _DECLARED.fullmatch(name) or name in ("pnpm-lock.yaml", "pipfile", "go.sum", "build.gradle", "build.gradle.kts", "pubspec.yaml", "gemfile"):
        return "manifest"
    if name in ("metadata", "pkg-info") and path.endswith((".dist-info/metadata", ".egg-info/pkg-info")):
        return "package metadata"
    if name.endswith((".json", ".txt")) and re.search(r"(?:^|/)(?:models--[^/]+|snapshots|model-cache)/", path):
        return "cache metadata"
    if name.endswith((".md", ".rst", ".txt", ".json", ".toml", ".yaml", ".yml", ".csv", ".pyi")):
        return "reference"
    return "source" if code_scope.allowed_path(path) else None


def _match(pattern, text):
    anchors, regex = pattern
    if any(word in text for word in anchors):
        return regex.search(text)
    return None


def _number(text, offset):
    return text.count("\n", 0, offset) + 1


def _call(text, match, n):
    """An operation call, CLI argument or assignment is a lead. Imports alone aren't."""
    a, b = match.span()
    left = text[max(text.rfind("\n", 0, a) + 1, a - 200):a]
    right = text[b:b+80].split("\n", 1)[0].lstrip()
    if left.lstrip().startswith(("#", "//", "*", "--", "import ", "from ")) or "#" in left or "//" in left:
        return False
    if n in _MODELS:
        return any(x in left for x in ("from_pretrained(", "pipeline(", "load_model(", "inferencesession("))
    if 511 <= n <= 515:
        return any(x in left for x in ("ffmpeg", "_measure(", "filter", "-vf", "-af"))
    if 551 <= n <= 555 and match[0].startswith("git"):
        return True
    if 506 <= n <= 510 and "fts5" in left:
        return True
    if any(left.count(q) % 2 for q in ("'", '"', "`")):
        return False
    return (match[0].endswith("(") or right.startswith(("(", "="))
            or (left.endswith(".") and not right.startswith(("'", '"'))))


def _bindings(path, text, all_text):
    """Trace only a narrow, known HIVE layout in the same root, never a guessed numeric match."""
    prefix, slash, module = path.rpartition("capabilities/")
    if not slash or "/" in module or not module.endswith(".py"):
        return {}
    registry = all_text.get(prefix + "capabilities/operations.py", "")
    dispatch = all_text.get(prefix + "coordinator/operation_intent.py", "")
    packs = registry.partition("_packs = (")[2].partition(")")[0]
    if (f'"{module[:-3]}"' not in packs or "for name in _packs:" not in registry
            or "registered[tool.id] = tool" not in registry or "def get_tool(" not in registry
            or "tool = get_tool(" not in dispatch or "execute(tool," not in dispatch
            or "from .core import" not in text or "tools = " not in text):
        return {}
    return {m[2]: (m[1], m.start()) for m in _TOOL.finditer(text, text.index("tools = "))}


def _source(text):
    # Drop multiline docs and block comments before inferring calls or registrations.
    # Replace with the original newline count so a citation still lands on its line.
    return re.sub(r'''(?s)""".*?(?:"""|\Z)|'{3}.*?(?:'{3}|\Z)|/\*.*?(?:\*/|\Z)''',
                  lambda m: "\n" * m[0].count("\n"), text)


def audit(files: dict[str, bytes], stop, skipped: int = 0) -> str:
    """Summarize a single approved snapshot. Never echo a line, snippet or user expression."""
    if len(files) > code_scope.MAX_FILES or sum(map(len, files.values())) > code_scope.MAX_BYTES:
        raise ValueError("Choose up to 1,000 files totaling at most 8 MiB.")
    deadline = time.monotonic() + _SECONDS
    if stop():
        raise InterruptedError
    hits, available, adapters = defaultdict(dict), defaultdict(set), defaultdict(set)
    sources, items = {}, []
    incomplete = 0
    for index, (path, data) in enumerate(sorted(files.items())):
        if stop():
            raise InterruptedError
        if time.monotonic() > deadline:
            skipped += len(files) - index
            break
        name = path.lower()
        # Parent supplies the same private-content screening before approval.
        if (not code_scope.allowed_path(path, directory=True) or not (kind := _kind(name))
                or not code_scope.safe_source(data) or not re.fullmatch(r"[\w./@+,() \[\]-]+", path)):
            skipped += 1
            continue
        text = data.decode("utf-8-sig").lower()
        if kind == "source":
            sources[name] = _source(text)
        items.append((path, kind, text))
    counts = Counter(kind for _, kind, _ in items)

    def add(n, hit, rank):
        # Keep only the strongest lead, plus one supporting dependency or reference.
        hits[n].setdefault(rank, hit)
        if rank >= 3:
            adapters[hit.path].add(n)

    for index, (path, kind, text) in enumerate(items):
        if stop():
            raise InterruptedError
        if time.monotonic() > deadline:
            incomplete = len(items) - index
            break
        name = path.lower()
        code = sources.get(name, "")
        bindings = _bindings(name, code, sources) if code else {}
        definitions = {m[1]: m for m in _DEFINITION.finditer(code)} if code else {}
        aliases = {m[1]: m[2] for i, m in enumerate(_ALIAS.finditer(code)) if i < 64} if code else {}
        for n, label, family, shared, op, module, symbol in _RULES:
            if n % 10 == 1 and stop():
                raise InterruptedError
            checkpoint = None
            if n in _MODELS:
                checkpoint = _CHECKPOINTS[n].search(text) or _CHECKPOINTS[n].search(name)
            direct = _match(op, text)
            dependency = _match(shared, text)
            if direct or dependency or checkpoint:
                match = checkpoint or direct or dependency
                line = _number(text, match.start()) if match.string is text else 1
                clue = ("checkpoint name" if checkpoint else "operation term" if direct else "family only")
                add(n, _Hit(path, line, kind, clue), 2 if checkpoint or direct else 1)
                if kind == "manifest":
                    available[n].add("Declared")
                if kind == "package metadata" and dependency and re.search(r"(?m)^version: \S+", text):
                    available[n].add("Installed metadata only")
                if kind == "cache metadata" and checkpoint:
                    available[n].add("Cached metadata only")
            if not code:
                continue
            if n in _KEPT and "connected.ask(" in code:
                key = _KEPT[n]
                token = f'{key}: ("' if n != 597 else "tool(717, rebuild,"
                if name.endswith(("/kept_images.py", "/kept_specialists.py", "/kept_text.py", "/table_reader.py")) and token in code:
                    add(n, _Hit(path, _number(code, code.index(token)), "Scout", f"Tool {key}, model unknown"), 3)
            called = None
            if direct or checkpoint:
                # A matching import, comment or test doesn't turn into an implementation.
                for i, match in enumerate(op[1].finditer(code)):
                    if i >= 24:
                        break
                    if _call(code, match, n):
                        called = match.start()
                        add(n, _Hit(path, _number(code, called), "source", "possible use"), 3)
                        break
                    alias = aliases.get(match[0])
                    if alias and (offset := code.find(alias + "(", match.end())) >= 0:
                        add(n, _Hit(path, _number(code, offset), "source", "import alias"), 3)
                        break
            if not name.endswith("/" + module + ".py") or symbol not in definitions:
                continue
            start = definitions[symbol].start()
            end = _DEFINITION.search(code, start + 1)
            body = code[start:end.start() if end else None]
            if not re.search(r"(?m)^ +return +\S", body) or "notimplemented" in body or "if false:" in body:
                continue
            line = _number(code, start)
            add(n, _Hit(path, line, "equivalent", symbol), 3)
            if symbol in bindings and called is not None and start < called < start + len(body):
                actual, position = bindings[symbol]
                add(n, _Hit(path, line, "adapter", f"{symbol}, Tool {actual} at line {_number(code, position)}"), 4)
    if stop():
        raise InterruptedError
    return _report(hits, available, adapters, counts, skipped, incomplete, sum(map(len, files.values())))


_STEPS = {
    "Wired": "Run the registered tool on this revision and check its output.",
    "Partial": "Trace this candidate through dispatch, feature checks and output.",
    "Reference only": "Locate an implementation or loader for this operation.",
    "Unknown": "Supply the missing source or a smaller complete selection.",
    "No evidence": "Check another authorized project or plan a new adapter.",
}


def _report(hits, available, adapters, counts, skipped, incomplete, input_bytes):
    totals, rows = Counter(), []
    for n, label, family, _, _, _, _ in _RULES:
        evidence = hits[n]
        rank = max(evidence, default=0)
        status = ("Wired" if rank == 4 else "Partial" if rank == 3 else "Reference only" if rank else
                  "Unknown" if skipped or incomplete or not counts else "No evidence")
        totals[status] += 1
        primary = evidence[rank].cite() if rank else "None in selected files"
        if rank >= 3 and 2 in evidence and evidence[2].kind != "source":
            primary += " + " + evidence[2].cite()
        technology = _MODELS.get(n, family)
        availability = ", ".join(sorted(available[n])) or "Unknown"
        next_step = _STEPS[status]
        if n in _MODELS and rank:
            next_step = "Match checkpoint, revision and selected loader before testing."
        elif n in range(506, 511) and rank:
            next_step = "Confirm the exact SQLite extension or equivalent semantics."
        rows.append(f"| HIVE-{n} | {label} | {technology} | {availability} | {status} | {primary} | {next_step} |")
    summary = " / ".join(f"{name} {totals[name]}" for name in ["Verified", *_STEPS])
    scope = ", ".join(f"{name} {qty}" for name, qty in sorted(counts.items())) or "no eligible files"
    lines = [
        "# HIVE technology audit 501-600", "",
        "These 100 IDs belong to the supplied reference map. They do not identify live HIVE tools.",
        "", f"**100 operations**  {summary}", "",
        f"Approved snapshot only. {sum(counts.values()) - incomplete} files searched, {skipped} skipped, "
        f"{incomplete} left at the time limit. Accepted inputs by type include {scope}.",
        f"Input {input_bytes:,} bytes. Revision, running environment, cache reads and writes, and cost are unknown.",
        "No network, project execution, live package checks, external roots or model loads. The source picker can "
        "exclude docs, manifests, caches, generated files, credentials, binaries and receipts.",
        "Wired means a static match for the adapter, Tool registration, pack list and coordinator dispatch "
        "in one selected root. Partial indicates a possible implementation with an incomplete trace. "
        "Neither proves runtime behavior. Imports, tests and shared dependencies are leads only.",
        "Column three names the target family. A generic class does not establish checkpoint identity. "
        "Supplied package or cache metadata cannot establish current installation or usable weights. "
        "No receipt is independently authenticated or matched to a revision here.", "",
        "| ID | Operation | Technology or equivalent | Availability | Integration | Evidence | Smallest remaining step |",
        "|---|---|---|---|---|---|---|", *rows, "", "## Reuse and remaining checks", "",
    ]
    by_count = sorted(adapters.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    for path, ids in by_count[:5]:
        lines.append(f"- \x60{path}\x60 has {len(ids)} candidate operations. Review these together.")
    if not by_count:
        lines.append("No implementation candidate was identified.")
    overlap = Counter(n for ids in adapters.values() for n in ids)
    duplicates = [str(n) for n, qty in sorted(overlap.items()) if qty > 1]
    lines += ["", "Multiple candidate files for " + ", ".join(duplicates) + ". Check for wrappers before consolidating."
              if duplicates else "No duplicate candidates identified within this scope.",
              f"Confirm missing connections for the {totals['Partial']} partial rows. "
              "Receipt freshness, conflicting results and runtime feature flags remain unchecked."]
    return "\n".join(lines) + "\n"


# Reference numbers are deliberately separate from the shipping registry.
_SPECIAL_MODULE = {**dict.fromkeys((663, 665, 670, 718, 719), "kept_specialists"),
                   **dict.fromkeys((664, 668, 669, 720), "kept_text"),
                   **dict.fromkeys((666, 667, 716), "kept_images"), 717: "table_reader"}
_LIMITED = {629: "Conflict preview only. Application is missing.",
            656: "Element clicks simulate taps. Test real touch events.",
            657: "Fixture dates change. Test a real browser time zone.",
            660: "Fixture CSS changes. Test the actual theme preference."}


def _registered(tool, live, module, symbol):
    """Refuse drift in the historic crosswalk. Do not call a tool or a fixture."""
    import functools
    import inspect
    if tool is None or tool.number != live:
        return None
    fn = tool.run
    if live in _SPECIAL_MODULE:
        module = _SPECIAL_MODULE[live]
        if live == 717:
            symbol = "rebuild"
        else:
            if not isinstance(fn, functools.partial) or len(fn.args) != 2 or fn.args[0] != live:
                return None
            fn, symbol = fn.args[1], "_run"
    fn = inspect.unwrap(fn)
    if (not inspect.isfunction(fn) or fn.__name__ != symbol
            or fn.__module__ != "scaffold.capabilities." + module):
        return None
    return f"scaffold/capabilities/{module}.py:{fn.__code__.co_firstlineno} {symbol}"


def installed_report(stop):
    """Read the coordinator's own registry and setup records. Never scan the user's disk."""
    import sys
    from scaffold.capabilities import libraries, operations
    from scaffold.scout import connected, needs

    totals, rows = Counter(), []
    for n, label, family, _, _, module, symbol in _RULES:
        if stop():
            raise InterruptedError
        live = n + 120
        key = f"HIVE-{live}"
        ref = _registered(operations.OPERATIONS.get(key), live, module, symbol)
        status, availability, step = "Unknown", "Unknown", "Check the catalog and adapter mapping."
        if ref:
            status, availability, step = "Wired", "Registered", f"Run an example of {key}"
            if live in _SPECIAL_MODULE:
                listed = connected.listed(key)
                if listed is True:
                    availability = "Kept model listed"
                else:
                    status = "Partial"
                    availability = "No usable entry found" if listed is False else "Scout offline"
                    step = needs.search_prompt(key) if listed is False else "Open Model Scout and check its status."
            elif live in libraries.NEEDS:
                if reason := libraries.missing(live):
                    status, availability, step = "Partial", "Dependency missing", reason
                else:
                    availability = libraries.NEEDS[live][1] + " module located"
            if live in _LIMITED and (live == 629 or sys.platform.startswith("linux")):
                status, step = "Partial", _LIMITED[live]
        totals[status] += 1
        cite = f"{key} / " + (chr(96) + ref + chr(96) if ref else "unconfirmed mapping")
        rows.append(f"| HIVE-{n} | {label} | {family} | {availability} | {status} | {cite} | {step} |")
    return "\n".join([
        "# HIVE technology audit 501-600", "",
        f"Installed registry on {sys.platform}. 100 operations. Wired {totals['Wired']}, "
        f"Partial {totals['Partial']}, Unknown {totals['Unknown']}, Verified 0.",
        "Use the live ID under Evidence. The first column belongs to the historical reference.",
        "Wired means the expected callable is registered. The setup check covers selected Python "
        "dependencies and kept specialist records only. A listed model may still fail validation.",
        "No tool, model, download or project scan ran. No matching runtime receipts were checked. "
        "Revision, cache use and cost are unknown. To inspect source, attach a project and say Run a technology audit.",
        "", "| ID | Operation | Technology or equivalent | Availability | Integration | Evidence | Smallest remaining step |",
        "|---|---|---|---|---|---|---|", *rows, ""])
