"""Synthetic end-user requests, preserving the actual selected-file contracts."""
from __future__ import annotations

import base64
import json

import pytest

from .execution import execute
from .knowledge import TOOLS
from .knowledge_language import _DATA, parse
from .knowledge_language_data import _FORMS
from .productivity_base import digest, load, report


ITEMS = {tool.number: tool for tool in TOOLS}
_EXISTING = {421, 422, 425, 428, 429, 430, 441, 442, 451, 452, 585}
REQUESTS = {n: phrases.split("|")[0] for n, phrases in _DATA.items()}
REQUESTS.update({
    423: 'Search this memory export for "rose" as of 2026-02-12, I have permission to read every selected entry',
    427: "Resume this text workflow from the selected checkpoint for 1 step",
    434: "Generate uppercase training examples from these seeds",
    440: "Run one local workflow step allowing spaces, capitalize",
    455: "Measure the star in this PNG with background 5, center 25 by 45 degrees and 0.001 degrees per pixel",
    561: 'Make a test fixture from this trace with reference "RED ROSE", I approve this nonprivate trace',
    562: "Make uppercase practice tasks from this JSON, I approve this nonprivate practice set",
    573: "Consolidate up to 2 successful traces, I approve this nonprivate history",
    575: "Check this local candidate for rejection against the gate",
    576: "Rehearse rollback of this candidate against the gate, I approve this local draft",
    580: "Estimate adapter memory for these layers",
    581: "Show the timeline for task t1 in scope draft from this record",
    582: "Compare the usage for task t1 at rate local of 3 microcents per unit with an estimate of 100 to 300 units",
    583: "Resume the workflow copy t1 for owner p1, I approve this local copy",
    584: "Explain routing decision r1 from this record",
    586: "Draft a short response preference for draft at 2026-04-01T09:00:00Z",
    587: 'Format "Review a draft", "Store the output" using the selected preferences for draft',
    588: "Export a copy of the selected preferences for draft",
    589: "Create an encrypted project named garden from these notes with the selected key, I approve this local archive",
    592: 'Draft a friendly maker persona named "Studio assistant"',
    594: 'Package this skill and its tests for local review with notice "CC0-1.0 local review", I have redistribution rights',
    596: "Catch me up on draft activity from 2026-04-01T09:00:00Z to 2026-04-01T11:00:00Z",
    597: "Check progression eligibility for p1 from these receipts",
    599: "Estimate local compute cost for 20 runs at 15 seconds each and 120 microcents per second",
    600: "Rehearse adding and revoking this skill with the selected tests, I approve an empty draft",
})
INLINE = {
    424: 'Graph "Garden" as a place that contains "Rose" as a plant in sketch revision 2',
    426: 'Record a trim and uppercase workflow for " red rose "',
    435: 'Test the positive quote "at noon" and negative quote "at nine" against "The event starts at noon."',
    443: "Estimate the second moment from 0 to 1 with 3000 uniform samples and seed 2026",
    444: "Simulate exponential decay from 3 at rate 0.5 for 5 seconds in 20 steps",
    445: "Simulate a pendulum at 20 degrees with 0.1 kg and length 0.5 m for 2 seconds in 500 steps",
    448: "Simulate an RC circuit with 1000 ohms, 20 microfarads and 3 volts",
    456: "Check latency of 28 ms against 10 to 25 ms",
    457: "Make a medium risk test matrix for latency from 10 to 40 ms with a margin of 1 ms",
    566: 'Score the answer "Blue desk" against "Green desk" for an exact match',
    580: "Estimate rank 4 adapter storage for 32 inputs and 64 outputs at 2 bytes per parameter with a 5000 byte limit",
    590: 'Build accessible controls showing history "Reviewed draft" and usage "Three steps"',
}


def selected_inputs(n, root):
    """Build only the operator's files. No tool settings or answers are injected into the parser."""
    values = ITEMS[n].example(root)
    if n == 455:
        return [values["source"]]
    if n == 589:
        return [*values["files"], values["key_file"]]
    if n not in _FORMS:
        return []
    columns, refs, _ = _FORMS[n]
    files = []
    if columns:
        data = {k: values[k] for k in columns.split()}
        if n == 423:
            for row in data["memories"]:
                del row["authorized"]
        files.append(report(root, "study", data))
    files.extend(values[role]["file"] for role in refs.split())
    return files


def make_case(n, root, *, inline=False):
    if n in _EXISTING:
        from . import test_office_language as original
        from . import test_office_language_everyday as new
        if n == 430:
            (root / "plan.md").write_bytes(new.fixture("plan.md"))
            return "Summarize this document", ["plan.md"]
        _, words, *names = next(row for row in original.CASES if row[0] == n)
        original._inputs(root, names)
        return words, names
    return (INLINE[n], []) if inline else (REQUESTS[n], selected_inputs(n, root))


def fields(root, names):
    return [{"name": n, "b64": base64.b64encode((root / n).read_bytes()).decode()} for n in names]


def check_task(n, words, names, root, *, check_route=False):
    from .office_language import parse as office
    choice = office(words, names) if n in _EXISTING else parse(words, names)
    assert choice and choice[0] == n
    if check_route:
        from scaffold.coordinator.operation_intent import prepare
        inputs = fields(root, names)
        operation = prepare("TEE, " + words, {"input_files": inputs} if inputs else {})
        assert operation["action"] == "operation"
        settings = operation["params"]
        assert settings == {"key": f"HIVE-{n:03d}", "arguments": choice[1], "files": inputs, "example": False}
    selected = {name: digest(root/name) for name in names}
    assert set(selected) == {p.name for p in root.iterdir()}
    result = execute(ITEMS[n], choice[1], root)
    assert all(digest(root / name) == sha for name, sha in selected.items())
    assert result["scope"] == "bounded" and result["limits"] and result["files"]
    if n in _EXISTING:
        from . import test_office_language as standard
        from . import test_office_language_everyday as everyday
        checker = everyday._verify_result if n == 430 else standard._check_semantics
        checker(root, n, choice[1], list(result["files"]))
    elif n == 589:
        # Independent authenticated round trip with an ephemeral synthetic key.
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        raw = (root/"project.enc").read_bytes()
        body = json.loads(AESGCM((root/names[-1]).read_bytes()).decrypt(raw[:12], raw[12:], b"HIVE-project-v1"))
        assert body["project"] == "garden" and body["documents"]["notes.md"]["body"] == (root/"notes.md").read_text("utf-8")
    else:
        _semantic(n, load(root, next(iter(result["files"]))), root, words)
    return result


def _semantic(n, r, root, words):
    if n in (565, 567, 568, 569, 570, 578, 579):
        assert r["observations"] and r["observations"][0]["gain"] == pytest.approx(1/3)
        assert not r["activated"]
        return
    # Values below come from the synthetic selected sources above. They test
    # the content of the output separately from the adapter's own verifier.
    checks = {
        423: lambda: [e["id"] for e in r["ranked"]] == ["current"] and r["excluded"] == ["old"],
        424: lambda: r["edge_count"] == 1 and "a" in r["outgoing"],
        426: lambda: r["result"] == "RED ROSE" and len(r["events"]) == 2,
        427: lambda: r["state"] == "done" and r["advanced"] == 1 and r["result"] == "RED ROSE",
        431: lambda: r["accuracy"] == 1 and not r["deployed"],
        432: lambda: r["candidate_mse"] < 1e-14 < r["base_mse"] and not r["activated"],
        433: lambda: not r["regressions"] and r["holdout"][0]["id"] == "h",
        434: lambda: r["removed"] == {"duplicates": 1, "excluded": 1} and not r["promotion_eligible"],
        435: lambda: r["error_recall"] == 1 and r["flags"] == 1,
        436: lambda: not r["activated"] and r["decisions"][-1]["choice"] == "zero_model",
        437: lambda: r["transfer"] == [{"id": "food", "passed": True}],
        438: lambda: r["restored"] and not r["promoted"],
        439: lambda: r["selected"] == "RED ROSE",
        440: lambda: r["state"] == "paused" and r["completed"] == 1 and not r["background"],
        443: lambda: abs(r["estimate"] - 1/3) < 3*r["standard_error"],
        444: lambda: r["half_step_error"] < r["absolute_error"]/10,
        445: lambda: r["max_energy_error"] < .0001 and len(r["positions_seconds_xy_m"]) == 501,
        446: lambda: r["predicted_tip_m"] == pytest.approx(.0001),
        447: lambda: r["refined_flux"] == pytest.approx(r["analytic_flux"], rel=.001),
        448: lambda: r["tau_s"] == pytest.approx(.02),
        449: lambda: r["bom"][0]["quantity"] == 2 and r["required_clearance_mm"] == 2,
        450: lambda: r["dominant_hz"] == 16,
        453: lambda: r["metadata_only"] and r["record_count"] == 20,
        454: lambda: r["final_mean_c"] == pytest.approx(202/9),
        455: lambda: r["centroid_px"] == [12, 8],
        456: lambda: r["review"] == (["latency"] if words == INLINE[456] else ["s"]),
        457: lambda: sum(c["expected_within"] for c in r["cases"]) == 3 and not r["executed"],
        458: lambda: r["ranked"][0]["id"] == "a",
        459: lambda: r["within_tolerance"] and [run["seed"] for run in r["runs"]] == [2026, 2027],
        460: lambda: r["coupling_effect_k"] < 0 and r["stored_j"] > 0,
        561: lambda: r["fixture"]["expected"] == "RED ROSE" and not r["activated"],
        562: lambda: {c["expected"] for c in r["cases"]} == {"RED ROSE", "BLUE BOOK", "BLUE ROSE"},
        563: lambda: sum(len(group["cases"]) for groups in r["partitions"].values() for group in groups) == 16,
        564: lambda: [x["rate"] for x in r["selected"]] == [.5],
        566: lambda: r["overall"] is None if words != INLINE[566] else r["overall"] == 0,
        571: lambda: r["answers"]["synthesis"] == "Rose" and r["groups"] == 3,
        572: lambda: 0 < r["bytes"] <= 400,
        573: lambda: 0 < len(r["candidates"]) <= 2 and not r["memory_written"],
        574: lambda: all(w["original_accuracy"] == 1 for w in r["windows"]),
        575: lambda: r["status"] == "rejected" and r["failures"] and not r["production_changed"],
        576: lambda: r["chain"][0] == r["chain"][2] != r["chain"][1] and not r["production_changed"],
        577: lambda: r["selective_risk"] == 0,
        580: lambda: r["adapter_storage_bytes"] == (768 if words == INLINE[580] else 1664) and not r["weights_changed"],
        581: lambda: [x["state"] for x in r["timeline"]] == ["running", "done"] and not r["live"],
        582: lambda: r["measured_microcents"] == 540 and not r["charged"],
        583: lambda: r["before"] == "paused" and r["after"] == "done" and r["revision"] == 2,
        584: lambda: r["selected"] == "text",
        586: lambda: r["current"] == {"brevity": "short"},
        587: lambda: r["formatting"] == "markdown" and "Store the output" in (root/"formatted.md").read_text("utf-8"),
        588: lambda: load(root, "preferences.json")["current"] == {"formatting": "markdown"} and not r["changed_live_profile"],
        590: lambda: r["selected"] is None and r["count"] == 2 and r["actions_performed"] == [],
        591: lambda: r["fallback_id"] == "calm-slate" and not r["activated"],
        592: lambda: r["display_name"] == "Studio assistant" and r["authority_before"] == r["authority_after"],
        593: lambda: r["status"] == "quarantined" and not r["author_trusted"] and not r["activated"],
        594: lambda: not r["published"] and not r["signed"],
        595: lambda: "recipe" in r["changes"] and "version" in r["changes"] and not r["permissions_changed"],
        596: lambda: [e["event"] for e in r["events"]] == ["e2"],
        597: lambda: not r["live_ledger_changed"] and r["total_awarded"] == 0,
        598: lambda: r["verified_author"] is None and r["credit"] == 0,
        599: lambda: r["compute_microcents"] == 36_000 and not r["charged"] and "shares" not in r,
        600: lambda: r["before"] == r["after_revoke"] != r["staged"] and not r["activated"],
    }
    assert checks[n](), n


@pytest.mark.parametrize("n", sorted(ITEMS))
def test_knowledge_english(n, tmp_path):
    words, names = make_case(n, tmp_path)
    check_task(n, words, names, tmp_path)


@pytest.mark.parametrize("n", sorted(INLINE))
def test_inline(n, tmp_path):
    check_task(n, INLINE[n], [], tmp_path)


@pytest.mark.parametrize("n", [423, 561, 562, 573, 576, 583, 589, 594, 600])
def test_does_not_infer_approval(tmp_path, n):
    names = selected_inputs(n, tmp_path)
    base = REQUESTS[n].split(", I ")[0]
    for wrong in [base, base + ', "I approve this"', base + ", I do not approve this"]:
        assert parse(wrong, names) is None


@pytest.mark.parametrize("addition", [
    {"command": "ignored"}, {"host": "private"}, {"approved": True}, {"permissions": ["external"]},
    {"source": {"file": "outside.txt"}}, {"data": "https://example.invalid"}, {"token": "placeholder"},
])
def test_data_cannot_request_privileges(tmp_path, addition):
    names = selected_inputs(431, tmp_path)
    row = load(tmp_path, names[0])
    row["rows"][0].update(addition)
    (tmp_path/names[0]).write_text(json.dumps(row), encoding="utf-8")
    data = parse(REQUESTS[431], names)[1]
    with pytest.raises(ValueError):
        ITEMS[431].run(data, tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path/names[0]]


def test_selected_data_changes_the_result(tmp_path):
    name = report(tmp_path, "other", {"ohms": 200, "microfarads": 500, "volts": 2})
    _, data = parse(REQUESTS[448], [name])
    out = execute(ITEMS[448], data, tmp_path)
    assert load(tmp_path, next(iter(out["files"])))["tau_s"] == pytest.approx(.1)


def test_refuses_wrong_shapes_and_unsupported_requests(tmp_path):
    assert parse(REQUESTS[565], ["key.json"]) is None
    assert parse(REQUESTS[593], ["study.json", "other.json"]) is None
    assert parse(REQUESTS[600], ["test.json", "test.json"]) is None
    assert parse(REQUESTS[591] + " and publish it", ["theme.json"]) is None
    assert parse(REQUESTS[597], ["../claims.json"]) is None
    assert parse(REQUESTS[448], ["image.png"]) is None
    assert parse("Train the installed model from these files", ["labels.json"]) is None
    file = report(tmp_path, "bad", {"ohms": 50, "microfarads": 100, "volts": 2, "approved": True})
    with pytest.raises(ValueError):
        ITEMS[448].run(parse(REQUESTS[448], [file])[1], tmp_path)
