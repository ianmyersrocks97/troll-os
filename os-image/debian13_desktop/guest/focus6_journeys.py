#!/usr/bin/python3
"""Focus 1-5 offline journeys against the live Coordinator (stdlib only).

Default transport is the Unix socket from /run/hexgenie/coordinator.json; --tcp host:port exists only
for the host-side dry run. Prints one JSON object. Exit 1 if any journey fails.

  focus6_journeys.py full    [--ready /run/hexgenie/coordinator.json]   (boot 1)
  focus6_journeys.py verify  --canary <content>                           (boot 3)
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import socket
import struct
import sys
import time
import zlib


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout=60):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = s


class Client:
    def __init__(self, token, uds=None, tcp=None):
        self.token, self.uds, self.tcp = token, uds, tcp

    def call(self, method, path, body=None, accept="application/json"):
        if self.uds:
            conn = UnixHTTPConnection(self.uds)
        else:
            host, port = self.tcp.rsplit(":", 1)
            conn = http.client.HTTPConnection(host, int(port), timeout=60)
        headers = {"Authorization": "Bearer " + self.token, "Accept": accept}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        if "json" in (r.getheader("content-type") or ""):
            return r.status, json.loads(raw)
        return r.status, raw

    def ok(self, method, path, body=None):
        status, data = self.call(method, path, body)
        if status != 200:
            raise AssertionError(f"{method} {path} -> {status} {str(data)[:300]}")
        return data


def make_png(w, h, rgb):
    raw = (b"\x00" + bytes(rgb) * w) * h

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def j_health(c):
    h = c.ok("GET", "/api/health")
    assert h["ok"] is True and h["mode"] == "live", h
    return {"ok": True, "dbos": h["dbos"], "voice_ready": h["voice_ready"]}


def j_ui(c, html_path):
    disk = open(html_path, "rb").read()
    status, served = c.call("GET", "/", accept="text/html")
    assert status == 200, status
    return {"disk_meta_count": disk.count(b'<meta name="hg-coordinator"'),
            "served_meta_count": served.count(b'<meta name="hg-coordinator"'),
            "disk_sha256": hashlib.sha256(disk).hexdigest(), "served_bytes": len(served)}


def j_docs(c):
    cmp = c.ok("POST", "/api/docs/compare", {"title": "Q4 Launch Brief",
                                             "before": "Launch deadline: 2027-05-10\nBudget cap: $4000\n",
                                             "after": "Launch deadline: 2027-06-15\nBudget cap: $5500\n"})
    assert len(cmp["claims"]) == 2, cmp
    deck = c.ok("POST", "/api/docs/deck", {"workspace_id": cmp["workspace_id"], "slides": 5})
    assert deck["slide_count"] == 5 and len(deck["slides"]) == 5 and "marp: true" in deck["markdown"]
    assert "2027-06-15" in deck["html"]
    return {"claims": len(cmp["claims"]), "slides": deck["slide_count"],
            "deck_html_sha256": hashlib.sha256(deck["html"].encode()).hexdigest()}


def wait_batch(c, task, timeout=90):
    """The DBOS route can return its workflow id while the first item is still running."""
    deadline = time.monotonic() + timeout
    tid = task["id"]
    while task["run"]["state"] in ("running", "pending", "queued"):
        if time.monotonic() >= deadline:
            raise TimeoutError("photo workflow did not finish")
        time.sleep(0.15)
        task = c.ok("GET", "/api/tasks/" + tid)["task"]
        if task["id"] != tid:
            raise RuntimeError("photo task changed during replay")
    if task["run"]["state"] != "done":
        raise RuntimeError("photo task ended without completing")
    return task


def j_photo_forge(c):
    tid = c.ok("POST", "/api/tasks", {"goal": "Resize unseen", "mode": "do"})["task"]["id"]
    c.ok("POST", f"/api/tasks/{tid}/files",
         {"name": "garden.png", "data_b64": base64.b64encode(make_png(400, 200, (90, 180, 110))).decode()})
    c.ok("PATCH", f"/api/tasks/{tid}", {"mode": "teach", "params": {"fit": "long", "size": 100, "format": "jpeg",
                                                                     "quality": 0.85, "enlarge": False, "crop": None}})
    done = c.ok("POST", f"/api/tasks/{tid}/batch/start")["task"]
    done = wait_batch(c, done)
    out = done["outputs"][0]
    assert done["run"]["state"] == "done" and (out["width"], out["height"]) == (100, 50), done
    status, jpeg = c.call("GET", f"/api/tasks/{tid}/outputs/{out['id']}", accept="*/*")
    assert status == 200 and jpeg[:3] == b"\xff\xd8\xff"
    tile = c.ok("POST", f"/api/tasks/{tid}/tile", {"name": "JPEG 100"})["tile"]
    rerun = c.ok("POST", f"/api/tiles/{tile['id']}/run",
                 {"files": [{"name": "portrait.png",
                             "data_b64": base64.b64encode(make_png(200, 400, (240, 40, 90))).decode()}]})["task"]
    rerun = wait_batch(c, rerun)
    r_out = rerun["outputs"][0]
    assert rerun["run"]["state"] == "done" and (r_out["width"], r_out["height"]) == (50, 100), rerun
    return {"task": tid, "output": [out["width"], out["height"]], "tile": tile["id"],
            "tile_rerun": [r_out["width"], r_out["height"]], "jpeg_sha256": hashlib.sha256(jpeg).hexdigest()}


def _verify_spoken_reply(c, output, sp):
    # The Unix socket proof runs inside the installed image. A damaged package
    # or a missing binary in an opt-in image must never pass as a stock install.
    if c.uds:
        installed = any(os.path.lexists(path) for path in (
            "/usr/share/hexgenie/local-tools.lock", "/var/lib/dpkg/info/espeak-ng.list",
            "/usr/bin/espeak-ng", "/usr/lib/x86_64-linux-gnu/espeak-ng-data"))
        expected = "espeak-ng" if installed else None
    else:
        expected = output.get("engine")
        assert expected in (None, "sapi5", "espeak-ng")
    assert output.get("ready") is (expected is not None) and output.get("engine") == expected
    assert sp.get("persisted_audio") is False and sp.get("engine") == expected
    if expected is None:
        assert sp.get("spoken_audio") is False and sp.get("skipped") == "voice_unavailable"
        assert "audio_b64" not in sp
        return
    assert sp.get("spoken_audio") is True and sp.get("cancelled") is False
    data = base64.b64decode(sp["audio_b64"], validate=True)
    assert data[:4] == b"RIFF" and data[8:16] == b"WAVEfmt " and data[36:40] == b"data"
    assert struct.unpack_from("<HHIIHH", data, 20) == (1, 1, 16000, 32000, 2, 16)
    assert len(data) > 16044 and struct.unpack_from("<I", data, 40)[0] == len(data) - 44 and any(data[44:])


def _verify_dictation(c):
    """Proof-only synthetic input. Never record, run or approve a spoken request."""
    if not c.uds:
        return {"state": "not a Debian guest"}
    installed = any(os.path.lexists(path) for path in (
        "/usr/share/hexgenie/local-tools.lock", "/var/lib/dpkg/info/pocketsphinx-en-us.list",
        "/usr/share/pocketsphinx/model/en-us", "/usr/bin/espeak-ng"))
    health = c.ok("GET", "/api/health")
    voice = health["speech_input"]
    if not installed:
        assert health["voice_ready"] is False and voice["ready"] is False
        assert voice["engine"] is None and "generation" not in voice
        return {"state": "unavailable"}
    engine = "debian-pocketsphinx-en-us"
    assert health["voice_ready"] is True and voice["ready"] is True and voice["engine"] == engine
    # A reproducible synthetic integration check, separate from open-ended
    # recognition accuracy. The raw transcript must match the whole sentence.
    reference = "I would like to write a letter."
    spoken = c.ok("POST", "/api/voice/speak", {"text": reference})
    _verify_spoken_reply(c, health["speech_output"], spoken)
    current = c.ok("GET", "/api/health")["speech_input"]
    body = {"generation": current["generation"], "sample_rate": 16000, "audio_b64": spoken["audio_b64"]}
    assert c.call("POST", "/api/voice/utterance", {**body, "mode": "command"})[0] == 503
    reply = c.ok("POST", "/api/voice/utterance", {**body, "mode": "draft"})
    assert reply["engine"] == engine and reply["offline"] is True and reply["persisted_audio"] is False
    assert not {"task_id", "approval", "command", "audio_b64"}.intersection(reply)
    assert c.ok("GET", "/api/health")["speech_input"]["generation"] == current["generation"]
    words = reply["text"].lower().split()
    assert words == reference.rstrip(".").lower().split() and 0 < reply["elapsed_ms"] <= 45000
    return {"state": "editable draft", "engine": engine, "elapsed_ms": reply["elapsed_ms"],
            "word_count": len(words), "synthetic": True, "command_refused": True}


def j_voice(c):
    c1 = c.ok("POST", "/api/voice/command", {"text": "set intent Focus 6 boot proof done when rollback passes",
                                             "active_selection": {"kind": "doc", "id": "focus6"}})
    assert c1["command"] == "intent_set" and c1["model_calls"] == 0, c1
    c2 = c.ok("POST", "/api/voice/command", {"text": "what was I doing"})
    assert c2["command"] == "intent_readback" and "Focus 6" in (c2.get("spoken_summary") or ""), c2
    output = c.ok("GET", "/api/health")["speech_output"]
    sp = c.ok("POST", "/api/voice/speak", {"text": "Confirm the rollback drill now. Second sentence. Third.",
                                           "max_sentences": 2, "keep_speaking": True})
    _verify_spoken_reply(c, output, sp)
    t0 = time.perf_counter()
    bi = c.ok("POST", "/api/voice/barge-in", {})
    wall_ms = (time.perf_counter() - t0) * 1000
    assert bi["stopped"] is True and bi["model_calls"] == 0 and bi["cancel_latency_ms"] < 150.0, bi
    assert bi["was_speaking"] is sp["spoken_audio"]
    c.ok("POST", "/api/system/clear-stop")
    return {"closed_grammar": [c1["command"], c2["command"]], "model_calls": 0, "tts_engine": sp.get("engine"),
            "speech_output": sp.get("skipped", "verified"), "dictation": _verify_dictation(c),
            "barge_in_cancel_ms": bi["cancel_latency_ms"], "barge_in_roundtrip_ms": round(wall_ms, 2)}


def j_harmonia(c):
    # Storyboard runs first, seeded by one task: scaffold HEAD 2dfbb22 /api/story/timeline passes
    # Membrane.why() (a single dict) as provenance rows and returns 500 once any provenance exists.
    c.ok("POST", "/api/tasks", {"goal": "Focus 6 story scene", "mode": "do"})
    story = c.ok("GET", "/api/story/timeline")
    assert story["ok"] is True and story["end_marker"] == "End of timeline." and story["scene_count"] >= 1, story
    c.ok("POST", "/api/harmonia/state", {"mode": "away"})
    rot = c.ok("GET", "/api/harmonia/rotation")
    c.ok("POST", "/api/harmonia/state", {"mode": "light_work"})
    after = c.call("GET", "/api/story/timeline")[0]
    return {"rotation_away": rot.get("rotation"), "story_scenes": story["scene_count"],
            "story_after_provenance_status": after}


# Focus 7/8 offline UDS smoke routes: (name, method, path, body, required top-level keys, key -> type).
# Checks are tolerant of key ordering and extra fields; every route result is recorded verbatim-ish in evidence.
F78_ROUTES = [
    ("profiles", "GET", "/api/profiles", None, ("ok", "profiles"), {"profiles": list}),
    ("covers", "GET", "/api/covers", None, ("ok", "covers"), {"covers": list}),
    ("planning_meals", "POST", "/api/planning/meals", {"pantry": ["rice", "beans"]}, ("ok",), {}),
    ("planning_daily", "POST", "/api/planning/daily", {"events": [], "reminders": ["stretch"]}, ("ok",), {}),
    ("planning_project", "POST", "/api/planning/project", {"goal": "Focus 8 smoke", "tasks": ["scope", "ship"]},
     ("ok", "project_id", "tasks"), {"tasks": list}),
    ("apps", "GET", "/api/apps", None, ("ok", "apps"), {"apps": list}),
    ("agui_snapshot", "GET", "/api/agui/snapshot", None, (), {}),
    # Focus 8 Wave 2 wired both /api/v4 routes in server.py.
    ("v4_ledger_verify", "GET", "/api/v4/ledger/verify", None, (), {}),
    ("v4_revocations_check", "GET", "/api/v4/revocations/check", None, (), {}),
]


def j_f78_routes(c):
    routes, failed = {}, []
    for name, method, path, body, keys, types in F78_ROUTES:
        row = {"method": method, "path": path}
        try:
            status, data = c.call(method, path, body)
            row["status"] = status
            if isinstance(data, dict):
                row["keys"] = sorted(data)[:20]
                row["ok_field"] = data.get("ok")
                missing = [k for k in keys if k not in data]
                bad = [k for k, t in types.items() if k in data and not isinstance(data[k], t)]
                if status == 200 and data.get("ok") is False:
                    bad.append("ok=false")
                row["schema_missing"], row["schema_bad_type"] = missing, bad
                row["pass"] = status == 200 and not missing and not bad
            else:
                row["pass"] = False
                row["error"] = f"non-JSON body ({len(data)} bytes)" if status == 200 else str(data)[:200]
        except Exception as exc:  # one route never aborts the rest
            row["status"], row["pass"], row["error"] = None, False, f"{type(exc).__name__}: {exc}"[:300]
        routes[name] = row
        if not row["pass"]:
            failed.append(name)
    out = {"routes": routes, "failed_routes": failed, "route_count": len(routes)}
    return out  # main() fails the journey on failed_routes but keeps the per-route evidence


# Focus 9/10 offline UDS smoke routes (additive to F78_ROUTES; verified inside Debian 13.8 KVM).
F9_F10_ROUTES = [
    ("v4_safe_mode", "GET", "/api/v4/safe-mode", None, ("ok", "active"), {"active": bool}),
    ("v4_models_seats", "GET", "/api/v4/models/seats", None, ("ok", "seats"), {"seats": dict}),
    ("v4_retention", "GET", "/api/v4/retention", None, ("ok", "items"), {"items": list}),
    ("v4_router_shadow", "GET", "/api/v4/router/shadow", None, ("ok", "shadow_log", "user_overrides"), {"shadow_log": list, "user_overrides": dict}),
    ("v4_provenance_stale", "GET", "/api/v4/provenance/stale", None, ("ok", "stale"), {"stale": list}),
    ("v4_projection", "GET", "/api/v4/projection", None, ("ok", "projection", "validation"), {"projection": dict, "validation": dict}),
    ("v4_onboarding", "GET", "/api/v4/onboarding", None, ("ok", "acts", "total_acts"), {"acts": list}),
    ("v4_needs_you_digest", "GET", "/api/v4/needs-you/digest", None, ("ok", "items", "end_marker"), {"items": list}),
    ("v4_sensors", "GET", "/api/v4/sensors", None, ("ok", "sensors", "audit"), {"sensors": dict, "audit": dict}),
]


def _run_route_checks(c, routes):
    # Same per-route check as j_f78_routes (kept separate so that journey stays byte-identical).
    results, failed = {}, []
    for name, method, path, body, keys, types in routes:
        row = {"method": method, "path": path}
        try:
            status, data = c.call(method, path, body)
            row["status"] = status
            if isinstance(data, dict):
                row["keys"] = sorted(data)[:20]
                row["ok_field"] = data.get("ok")
                missing = [k for k in keys if k not in data]
                bad = [k for k, t in types.items() if k in data and not isinstance(data[k], t)]
                if status == 200 and data.get("ok") is False:
                    bad.append("ok=false")
                row["schema_missing"], row["schema_bad_type"] = missing, bad
                row["pass"] = status == 200 and not missing and not bad
            else:
                row["pass"] = False
                row["error"] = f"non-JSON body ({len(data)} bytes)" if status == 200 else str(data)[:200]
        except Exception as exc:  # one route never aborts the rest
            row["status"], row["pass"], row["error"] = None, False, f"{type(exc).__name__}: {exc}"[:300]
        results[name] = row
        if not row["pass"]:
            failed.append(name)
    return results, failed


def _seat_evidence(data):
    # These are saved workstation timings served over the UDS. No inference happens here.
    def recorded(d):
        seats = d["seats"]
        if (d["ok"] is not True or d["measurement_source"] != "saved_trial" or d["watermark_mib"] != 2048
                or set(seats) != {"daily_coexistence", "long_context_video", "evicted_on_demand",
                                  "heavy_reasoning", "local_embeddings", "overnight_dreaming"}):
            return False
        daily = seats["daily_coexistence"]
        measurements = daily["measurements"]
        short = measurements["short_probe"]
        return (daily["model"] == "Nanbeige4.3-3B-Q4_K_M" and daily["license_gate_status"] == "cleared"
                and short["status"] == daily["status"] == "MEASURED" and short["completion_tokens"] == 16
                and short["ttft_ms"] == 203.3 and short["tok_per_s"] == 49.09 and short["elapsed_ms"] == 325.9)

    def tiers(d):
        samples = d["seats"]["daily_coexistence"]["measurements"]
        for name, limit in (("32k", 32768), ("128k", 131072), ("512k", 524288)):
            row = samples[name]
            if row == {"status": "NOT_RUN"}:
                continue
            if (name == "512k" or row["status"] != "MEASURED" or row["context_tokens"] != limit
                    or row["prompt_tokens"] != limit - 16 or row["max_tokens"] != 16
                    or type(row["completion_tokens"]) is not int or not 1 <= row["completion_tokens"] <= 16
                    or not 0 <= row["ttft_ms"] <= row["elapsed_ms"] <= 300000 or not row["tok_per_s"] > 0):
                return False
        return True

    def blocked(d):
        video = d["seats"]["long_context_video"]
        return (video["license_gate_status"] == "blocked_pending_artifact_review"
                and video["drafter_license_cleared"] is False and video["status"] == "NOT_RUN"
                and all(v == {"status": "NOT_RUN"} for v in video["measurements"].values()))

    def private(d):
        wire = json.dumps(d, allow_nan=False).lower()
        return not any(s in wire for s in ("127.0.0.1", "localhost", "://", ":\\", ":/", "/home/", "/mnt/",
                                           "weight_path", "target_dir", "endpoint", "gpu_consumers", "diagnostics"))

    return {name: _judge(check, data) for name, check in
            (("saved_workstation_trial", recorded), ("context_counts", tiers),
             ("artifact_review", blocked), ("private_paths_absent", private))}


def j_f9_f10_routes(c):
    rec = _Recorder(c)
    routes, failed = _run_route_checks(rec, F9_F10_ROUTES)
    data = rec.seen.get(("GET", "/api/v4/models/seats"), (None, None))[1]
    checks = _seat_evidence(data)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes),
            "semantics": checks, "semantic_failed": [k for k, ok in checks.items() if not ok]}


# Focus 11 offline UDS smoke routes (additive to F78_ROUTES and F9_F10_ROUTES; verified inside Debian 13.8 KVM).
F11_ROUTES = [
    ("v4_coverage_smoke", "GET", "/api/v4/coverage/smoke", None, ("ok", "capabilities", "summary"), {"capabilities": list, "summary": dict}),
    ("v4_schedule_gate", "GET", "/api/v4/schedule/gate", None, ("ok", "work_orders", "dependency_order_ok"), {"work_orders": list, "dependency_order_ok": bool}),
    ("v4_recipes_graph", "GET", "/api/v4/recipes/graph", None, ("ok", "recipes", "stale_count"), {"recipes": list, "stale_count": int}),
    ("v4_reforge_proposals", "GET", "/api/v4/reforge/proposals", None, ("ok", "proposals", "forbidden_zones"), {"proposals": list, "forbidden_zones": list}),
    ("v4_slots_world", "GET", "/api/v4/slots/world", None, ("ok", "pack", "menus", "world_map"), {"menus": dict, "world_map": dict}),
    ("v4_mesh_status", "GET", "/api/v4/mesh/status", None, ("ok", "devices", "workers", "leases"), {"devices": list, "workers": list, "leases": list}),
    ("v4_ops_install_status", "GET", "/api/v4/ops/install-status", None, ("ok", "portable_verifier_ready"), {"portable_verifier_ready": bool}),
]


def j_f11_routes(c):
    routes, failed = _run_route_checks(c, F11_ROUTES)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes)}


# Focus 12 offline UDS smoke routes (additive to F78_ROUTES, F9_F10_ROUTES, and F11_ROUTES; verified inside Debian 13.8 KVM).
F12_ROUTES = [
    ("v4_coverage_w12", "GET", "/api/v4/coverage/w12", None, ("ok", "capabilities", "system_areas", "summary"), {"capabilities": list, "system_areas": list, "summary": dict}),
    ("v4_publish_preview", "GET", "/api/v4/publish/preview", None, ("ok", "projection", "validation", "export_rules_ok"), {"projection": dict, "validation": dict, "export_rules_ok": bool}),
    ("v4_foundry_adapters", "GET", "/api/v4/foundry/adapters", None, ("ok", "adapters", "hardware_live_trained"), {"adapters": list, "hardware_live_trained": bool}),
    ("v4_compounding_status", "GET", "/api/v4/compounding/status", None, ("ok", "trials", "summary"), {"trials": list, "summary": dict}),
    ("v4_sidetasks_status", "GET", "/api/v4/sidetasks/status", None, ("ok", "side_tasks", "milestones", "mail_offline_default"), {"side_tasks": list, "milestones": list, "mail_offline_default": bool}),
]


def j_f12_routes(c):
    routes, failed = _run_route_checks(c, F12_ROUTES)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes)}


# Focus 13 offline UDS smoke routes (Everyday Suite: Files, Office/PDF, Encrypted Comms, Utils; verified inside Debian 13.8 KVM).
F13_ROUTES = [
    ("f13_files_status", "GET", "/api/f13/files/status", None, ("ok", "workspace_root", "restic", "smart"), {"ok": bool, "restic": dict, "smart": dict}),
    ("f13_office_status", "GET", "/api/f13/office/status", None, ("ok", "zero_agpl", "backends", "translation"), {"ok": bool, "zero_agpl": bool, "backends": dict}),
    ("f13_comms_status", "GET", "/api/f13/comms/status", None, ("ok", "accounts_enabled", "mail_offline_default", "fts_on_disk"), {"ok": bool, "accounts_enabled": bool, "mail_offline_default": bool, "fts_on_disk": bool}),
    ("f13_utils_status", "GET", "/api/f13/utils/status", None, ("ok", "clipboard_enabled", "clipboard_ram_only", "macros"), {"ok": bool, "clipboard_enabled": bool, "clipboard_ram_only": bool, "macros": dict}),
]


def j_f13_routes(c):
    routes, failed = _run_route_checks(c, F13_ROUTES)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes)}


# Focus 15 offline UDS smoke routes (Creative Media Studio: Photo v2, Video NLE, MediaGen Bridge; verified inside Debian 13.8 KVM).
F15_ROUTES = [
    ("f15_photo_status", "GET", "/api/f15/photo/status", None, ("ok", "tool", "allowed_models", "auto_download"), {"ok": bool, "allowed_models": list, "auto_download": bool}),
    ("f15_video_status", "GET", "/api/f15/video/status", None, ("ok", "tool", "ffmpeg_available", "broadcast_status"), {"ok": bool, "ffmpeg_available": bool, "broadcast_status": str}),
    ("f15_mediagen_status", "GET", "/api/f15/mediagen/status", None, ("ok", "tool", "comfyui", "wan2gp"), {"ok": bool, "comfyui": dict, "wan2gp": dict}),
]


def j_f15_routes(c):
    routes, failed = _run_route_checks(c, F15_ROUTES)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes)}


# Focus 16 offline UDS smoke routes (Game Forge & 3D Asset Pipeline; verified inside Debian 13.8 KVM).
F16_ROUTES = [
    ("f16_game_status", "GET", "/api/f16/game/status", None, ("ok", "tool", "genres", "exporters", "playtest_ready"), {"ok": bool, "genres": list, "exporters": list, "playtest_ready": bool}),
    ("f16_3d_status", "GET", "/api/f16/3d/status", None, ("ok", "tool", "trimesh_available", "manifold3d_available", "four_d_anyone"), {"ok": bool, "trimesh_available": bool, "manifold3d_available": bool, "four_d_anyone": dict}),
]


def j_f16_routes(c):
    routes, failed = _run_route_checks(c, F16_ROUTES)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes)}


# Focus 17 offline UDS smoke routes (Motion & Gestures, Glyph Avatar, Teaching Studio).
F17_ROUTES = [
    ("f17_motion_status", "GET", "/api/f17/motion/status", None,
     ("ok", "tool", "gestures", "gesture_tier_max", "gesture_approval", "face_inference", "camera", "fast_sam_3d_body", "paid_usd"),
     {"ok": bool, "gestures": list, "gesture_tier_max": int, "gesture_approval": str, "face_inference": bool, "camera": dict,
      "fast_sam_3d_body": dict}),
    ("f17_avatar_status", "GET", "/api/f17/avatar/status", None,
     ("ok", "tool", "engine", "lipsync_ready", "face_inference", "paid_usd"),
     {"ok": bool, "engine": dict, "lipsync_ready": bool, "face_inference": bool}),
    ("f17_teach_status", "GET", "/api/f17/teach/status", None,
     ("ok", "tool", "courses", "code_sandbox", "srs_ready", "plotter", "paid_usd"),
     {"ok": bool, "courses": list, "code_sandbox": dict, "srs_ready": bool, "plotter": str}),
]

F17_MOTION_CLOSED = "motion analysis is closed: turn the camera on to start again"


def _int(v):  # bool is an int subclass; True must fail
    return type(v) is int


def _zero(v):
    return type(v) in (int, float) and v == 0


def _text(v):
    return isinstance(v, str) and v.strip() != ""


def _same(a, b):
    """Exact JSON equality (r3 I21): a bool never equals a number, numbers compare by value, containers recurse."""
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


F17_CAMERA = {"backend": None, "live_capture": "NOT_RUN", "ram_only": True, "frames_on_disk": 0, "kill_switch": "B15"}
F17_FAST_SAM = {"available": False, "code_license": "MIT", "pinned_commit": "d72aa36", "weights_license_cleared": False,
                "status": "NOT_RUN", "block_reasons": [
                    "SAM 3D Body weights licence not cleared",
                    "checkpoints are pickle files loaded with weights_only=False; only safetensors are admissible",
                    "Ultralytics detector excluded by image licensing policy",
                    "checkpoints auto-download on first run; offline-first forbids it"]}
F17_SANDBOX = {"available": False, "reason": "student code execution is not built in Focus 17 (no verified OS isolation boundary)",
               "network": False, "execution": "NOT_RUN"}


def _cam(d):
    c = d.get("camera")
    return (isinstance(c, dict) and type(c.get("analysis_open")) is bool
            and _same({k: v for k, v in c.items() if k != "analysis_open"}, F17_CAMERA))


def _fsam(d):
    return _same(d.get("fast_sam_3d_body"), F17_FAST_SAM)


def _box(d):
    return _same(d.get("code_sandbox"), F17_SANDBOX)


# Exact safety values (I15). (status route, name, predicate over the body captured once by the recorder.)
F17_SEMANTICS = [
    ("f17_motion_status", "gesture_tier_max_int_1", lambda d: _int(d.get("gesture_tier_max")) and d["gesture_tier_max"] == 1),
    ("f17_motion_status", "gesture_approval_not_run", lambda d: _same(d.get("gesture_approval"), "NOT_RUN")),
    ("f17_motion_status", "motion_face_inference_false", lambda d: d.get("face_inference") is False),
    ("f17_motion_status", "camera_ram_only", _cam),
    ("f17_motion_status", "fast_sam_blocked", _fsam),
    ("f17_motion_status", "motion_paid_0", lambda d: _zero(d.get("paid_usd"))),
    ("f17_avatar_status", "avatar_engine_glyph", lambda d: _same(d.get("engine"), {
        "name": "hexgenie-glyph", "kind": "canvas2d_procedural", "license": "first-party", "face_tracking_included": False,
        "bundled_character": "glyph", "webgl_required": False})),
    ("f17_avatar_status", "avatar_face_inference_false", lambda d: d.get("face_inference") is False),
    ("f17_avatar_status", "avatar_paid_0", lambda d: _zero(d.get("paid_usd"))),
    ("f17_teach_status", "code_sandbox_not_run", _box),
    ("f17_teach_status", "teach_paid_0", lambda d: _zero(d.get("paid_usd"))),
]

_HANDS = [{"t": 0.0, "hands": []}, {"t": 0.1, "hands": []}, {"t": 0.2, "hands": []}]
# Contract examples_wire.pose_file: shoulders (11, 12) and hips (23, 24) visible, everything else unseen. The plan's
# all-invisible pose made the counter wait silently (message ""), which the non-empty message check rejects.
_STAND = [[0.5, 0.4, 0.95] if i in (11, 12) else [0.5, 0.6, 0.95] if i in (23, 24) else [0.0, 0.0, 0.0] for i in range(33)]
_POSE = [{"t": 0.0, "pose": _STAND}, {"t": 0.0667, "pose": _STAND}]

# Real offline work, in order (I15): (name, method, path, body, expected status, predicate over the JSON body).
F17_WORK = [
    ("f17_camera_on", "POST", "/api/v4/sensors/toggle", {"kind": "camera", "enabled": True}, 200,
     lambda d: d.get("ok") is True and d["sensors"]["camera"]["enabled"] is True),
    ("f17_detect_empty", "POST", "/api/f17/motion/gestures/detect", {"frames": _HANDS}, 200,
     lambda d: _same(d, {"ok": True, "gestures": [], "frames_seen": 3, "model_calls": 0, "retained_frames": 0})),
    ("f17_reps_still", "POST", "/api/f17/motion/reps/count", {"mode": "squat", "frames": _POSE}, 200,
     lambda d: _text(d.get("message")) and _same({k: v for k, v in d.items() if k != "message"}, {
         "ok": True, "mode": "squat", "count": 0, "events": [], "frames_seen": 2, "model_calls": 0, "retained_frames": 0})),
    ("f17_lipsync_hello", "POST", "/api/f17/avatar/lipsync", {"text": "hello"}, 200,
     lambda d: _same(d, {"ok": True, "frames": [{"t0": 0.0, "t1": 0.0714, "vowel": "n"}, {"t0": 0.0714, "t1": 0.2857, "vowel": "e"},
                                            {"t0": 0.2857, "t1": 0.3571, "vowel": "o"}],
                     "duration_s": 0.3571, "vowels": ["a", "i", "u", "e", "o", "n"], "model_calls": 0, "face_inference": False})),
    ("f17_plot_parabola", "POST", "/api/f17/teach/plot", {"expr": "x^2", "x_min": -2, "x_max": 2, "n": 5}, 200,
     lambda d: _same(d, {"ok": True, "expr": "x ** 2", "x_min": -2, "x_max": 2, "n": 5,
                     "points": [[-2.0, 4.0], [-1.0, 1.0], [0.0, 0.0], [1.0, 1.0], [2.0, 4.0]], "y_min": 0.0, "y_max": 4.0,
                     "finite_count": 5})),
    ("f17_camera_kill", "POST", "/api/v4/sensors/kill", {"reason": "f17_proof"}, 200,
     lambda d: d.get("killed") is True and d["sensors"]["camera"]["enabled"] is False),
    ("f17_detect_after_kill", "POST", "/api/f17/motion/gestures/detect", {"frames": _HANDS}, 409,
     lambda d: _same(d, {"detail": F17_MOTION_CLOSED})),
    ("f17_reps_after_kill", "POST", "/api/f17/motion/reps/count", {"mode": "squat", "frames": _POSE}, 409,
     lambda d: _same(d, {"detail": F17_MOTION_CLOSED})),
]


class _Recorder:
    """Calls each route once and keeps the body, so semantics judge the same response the shape check saw."""
    def __init__(self, c):
        self.c, self.seen = c, {}

    def call(self, method, path, body=None, accept="application/json"):
        status, data = self.c.call(method, path, body)
        self.seen[(method, path)] = (status, data)
        return status, data


def _judge(fn, d):
    try:
        return bool(fn(d))
    except Exception:  # a predicate that raises is a fail
        return False


def j_f17_routes(c):
    rec = _Recorder(c)
    routes, failed = _run_route_checks(rec, F17_ROUTES)
    paths = {name: (m, p) for name, m, p, *_ in F17_ROUTES}
    semantics, sem_failed = {}, []
    for route, name, fn in F17_SEMANTICS:
        status, d = rec.seen.get(paths[route], (None, None))
        ok = status == 200 and isinstance(d, dict) and _judge(fn, d)
        semantics[name] = {"route": route, "pass": ok}
        if not ok:
            sem_failed.append(name)
    work, work_failed = {}, []
    for name, method, path, body, want, fn in F17_WORK:
        try:
            status, d = c.call(method, path, body)
            ok = status == want and isinstance(d, dict) and _judge(fn, d)
        except Exception as exc:  # one row never aborts the rest
            status, ok = f"{type(exc).__name__}", False
        work[name] = {"status": status, "want": want, "pass": ok}
        if not ok:
            work_failed.append(name)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes), "semantics": semantics,
            "semantic_failed": sem_failed, "work": work, "work_failed": work_failed}


F18_PATH = "/api/f18/professions"
F18_RUN = F18_PATH + "/run"
F18_RESEARCH = {"studio": "research", "mode": "show", "inputs": {"source": "caf\u00e9 gold", "quote": "gold"}}
F18_ROUTES = [
    ("f18_catalog", "GET", F18_PATH, None, ("ok", "pack", "studios", "modes"),
     {"ok": bool, "pack": str, "studios": list, "modes": list}),
    ("f18_draft", "POST", F18_RUN, F18_RESEARCH, ("ok", "studio", "artifact", "steps", "effects"),
     {"ok": bool, "studio": str, "artifact": dict, "steps": list, "effects": list}),
]

# All examples are public. Record a verdict only, never the request or output text.
F18_PROBES = {
    "brand": ("foreground", "#ffffff"), "video": ("duration_ms", 6000), "audio": ("gain_db", 4.0),
    "game": ("playtest", {"reachable": True, "collision_invariants_ok": True, "softlock_detected": False}),
    "tutor": ("verified", True), "research": ("offset", 29), "executive": ("finish", "10:05"),
    "bookkeeping": ("expected_cents", 11265), "data": ("flagged_rows", [6]), "marketing": ("published", False),
    "project": ("days", 6), "software": ("executed", False), "it": ("backup_verified", True),
    "cad": ("volume_mm3", 7200.0), "legal": ("change_days", 15), "health": ("topic", "symptoms"),
}
F18_PRIVATE = {"research", "executive", "bookkeeping", "data", "it", "legal", "health"}


def _f18_safe(d, key, mode):
    return (d["ok"] is True and d["local_only"] is True and d["studio"] == key and d["mode"] == mode
            and _same(d["tier"], 1) and _same(d["paid_usd"], 0) and _same(d["effects"], [])
            and d["privacy"] == ("P0" if key in F18_PRIVATE else "P1")
            and isinstance(d["checks"], list) and bool(d["checks"])
            and isinstance(d["steps"], list) and len(d["steps"]) >= 2)


def _f18_work(d, key):
    if not _f18_safe(d, key, "teach") or not all(isinstance(d["lesson"][k], str) and d["lesson"][k].strip()
                                                 for k in ("question", "answer")):
        return False
    prop, expected = F18_PROBES[key]
    value = d["artifact"][prop]
    if isinstance(expected, dict):
        return all(_same(value[k], v) for k, v in expected.items())
    return _same(value, expected)


def j_f18_routes(c):
    rec = _Recorder(c)
    routes, failed = _run_route_checks(rec, F18_ROUTES)
    catalog = rec.seen.get(("GET", F18_PATH), (None, None))[1]
    draft = rec.seen.get(("POST", F18_RUN), (None, None))[1]
    checks = {
        "catalog": _judge(lambda d: d["ok"] is True and d["pack"] == "professions" and
                          d["modes"] == ["do", "show", "teach"] and
                          [s["id"] for s in d["studios"]] == list(F18_PROBES), catalog),
        "citation": _judge(lambda d: _f18_safe(d, "research", "show") and d["lesson"] is None and
                           _same(d["artifact"], dict(quote="gold", offset=6, length=4,
                                 sha256=hashlib.sha256("caf\u00e9 gold".encode()).hexdigest())), draft),
    }
    work = {}
    for n, key in enumerate(F18_PROBES):
        try:
            row = catalog["studios"][n]
            inputs = {item["name"]: item["example"] for item in row["fields"]}
            status, result = c.call("POST", F18_RUN, dict(studio=key, mode="teach", inputs=inputs))
            ok = status == 200 and _judge(lambda d: _f18_work(d, key), result)
        except Exception as exc:
            status, ok = type(exc).__name__, False
        work[key] = {"status": status, "pass": ok}
    for key, fields in (
        ("legal", dict(topic="sign it", original="2026-01-02", revised="2026-01-03")),
        ("health", dict(topic="choose a dose", first="2026-01-02", visit="2026-01-03")),
        ("bookkeeping", dict(opening="2.00", entries="pay now", closing="0.00")),
    ):
        try:
            status, result = c.call("POST", F18_RUN, dict(studio=key, mode="do", inputs=fields))
            ok = status == 400 and _same(result, {"detail": "out_of_lane"})
        except Exception as exc:
            status, ok = type(exc).__name__, False
        work[key + "_refused"] = {"status": status, "pass": ok}
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes), "semantics": checks,
            "semantic_failed": [k for k, ok in checks.items() if not ok], "work": work,
            "work_failed": [k for k, item in work.items() if not item["pass"]]}


def j_canary_write(c, state_dir):
    content = "focus6-canary-" + base64.b16encode(hashlib.sha256(str(time.time_ns()).encode()).digest()[:12]).decode()
    c.ok("POST", "/api/memory/remember", {"key": "focus6/canary", "project_id": "focus6", "scope": "user",
                                          "data_class": "P1", "content": content})
    return {"content": content, "state_canary_sha256": hashlib.sha256(content.encode()).hexdigest()}


def j_canary_check(c, content):
    hits = c.ok("GET", "/api/memory/search?" + "q=" + content + "&project_id=focus6&scope=user")["hits"]
    found = [h for h in hits if h.get("key") == "focus6/canary"]
    assert found and found[0].get("verified_sig") is True, hits
    return {"found": True, "verified_sig": True, "state_canary_sha256": hashlib.sha256(content.encode()).hexdigest()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["full", "verify"])
    ap.add_argument("--ready", default="/run/hexgenie/coordinator.json")
    ap.add_argument("--tcp", default=None)
    ap.add_argument("--token", default=None)
    ap.add_argument("--html", default="/usr/lib/hexgenie/interface/genesis/HexGenieOS.html")
    ap.add_argument("--canary", default=None)
    a = ap.parse_args(argv)
    if a.tcp:
        c = Client(a.token, tcp=a.tcp)
    else:
        info = json.load(open(a.ready))
        c = Client(info["token"], uds=info["uds"])
    out, failed = {}, []
    steps = [("health", lambda: j_health(c))]
    if a.mode == "full":
        steps += [("ui", lambda: j_ui(c, a.html)), ("harmonia", lambda: j_harmonia(c)),
                  ("docs", lambda: j_docs(c)), ("photo_forge", lambda: j_photo_forge(c)),
                  ("voice", lambda: j_voice(c)), ("f78_routes", lambda: j_f78_routes(c)),
                  ("f9_f10_routes", lambda: j_f9_f10_routes(c)),
                  ("f11_routes", lambda: j_f11_routes(c)),
                  ("f12_routes", lambda: j_f12_routes(c)),
                  ("f13_routes", lambda: j_f13_routes(c)),
                  ("f15_routes", lambda: j_f15_routes(c)),
                  ("f16_routes", lambda: j_f16_routes(c)),
                  ("f17_routes", lambda: j_f17_routes(c)),
                  ("f18_routes", lambda: j_f18_routes(c)),
                  ("canary", lambda: j_canary_write(c, None))]
    else:
        steps += [("canary", lambda: j_canary_check(c, a.canary))]
    for name, fn in steps:
        try:
            out[name] = fn()
            if out[name].get("failed_routes") or out[name].get("semantic_failed") or out[name].get("work_failed"):
                failed.append(name)
        except Exception as exc:  # report every journey, fail closed at the end
            out[name] = {"error": f"{type(exc).__name__}: {exc}"[:600]}
            failed.append(name)
    out["failed"] = failed
    out["pass"] = not failed
    print(json.dumps(out, sort_keys=True))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
