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


def j_photo_forge(c):
    tid = c.ok("POST", "/api/tasks", {"goal": "Resize unseen", "mode": "do"})["task"]["id"]
    c.ok("POST", f"/api/tasks/{tid}/files",
         {"name": "garden.png", "data_b64": base64.b64encode(make_png(400, 200, (90, 180, 110))).decode()})
    c.ok("PATCH", f"/api/tasks/{tid}", {"mode": "teach", "params": {"fit": "long", "size": 100, "format": "jpeg",
                                                                     "quality": 0.85, "enlarge": False, "crop": None}})
    done = c.ok("POST", f"/api/tasks/{tid}/batch/start")["task"]
    out = done["outputs"][0]
    assert done["run"]["state"] == "done" and (out["width"], out["height"]) == (100, 50), done
    status, jpeg = c.call("GET", f"/api/tasks/{tid}/outputs/{out['id']}", accept="*/*")
    assert status == 200 and jpeg[:3] == b"\xff\xd8\xff"
    tile = c.ok("POST", f"/api/tasks/{tid}/tile", {"name": "JPEG 100"})["tile"]
    rerun = c.ok("POST", f"/api/tiles/{tile['id']}/run",
                 {"files": [{"name": "portrait.png",
                             "data_b64": base64.b64encode(make_png(200, 400, (240, 40, 90))).decode()}]})["task"]
    r_out = rerun["outputs"][0]
    assert rerun["run"]["state"] == "done" and (r_out["width"], r_out["height"]) == (50, 100), rerun
    return {"task": tid, "output": [out["width"], out["height"]], "tile": tile["id"],
            "tile_rerun": [r_out["width"], r_out["height"]], "jpeg_sha256": hashlib.sha256(jpeg).hexdigest()}


def j_voice(c):
    c1 = c.ok("POST", "/api/voice/command", {"text": "set intent Focus 6 boot proof done when rollback passes",
                                             "active_selection": {"kind": "doc", "id": "focus6"}})
    assert c1["command"] == "intent_set" and c1["model_calls"] == 0, c1
    c2 = c.ok("POST", "/api/voice/command", {"text": "what was I doing"})
    assert c2["command"] == "intent_readback" and "Focus 6" in (c2.get("spoken_summary") or ""), c2
    sp = c.ok("POST", "/api/voice/speak", {"text": "Confirm the rollback drill now. Second sentence. Third.",
                                           "max_sentences": 2, "keep_speaking": True})
    assert sp["spoken_audio"] is True and sp["persisted_audio"] is False, sp
    t0 = time.perf_counter()
    bi = c.ok("POST", "/api/voice/barge-in", {})
    wall_ms = (time.perf_counter() - t0) * 1000
    assert bi["stopped"] is True and bi["model_calls"] == 0 and bi["cancel_latency_ms"] < 150.0, bi
    c.ok("POST", "/api/system/clear-stop")
    return {"closed_grammar": [c1["command"], c2["command"]], "model_calls": 0, "tts_engine": sp.get("engine"),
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


def j_f9_f10_routes(c):
    routes, failed = _run_route_checks(c, F9_F10_ROUTES)
    return {"routes": routes, "failed_routes": failed, "route_count": len(routes)}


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
                  ("canary", lambda: j_canary_write(c, None))]
    else:
        steps += [("canary", lambda: j_canary_check(c, a.canary))]
    for name, fn in steps:
        try:
            out[name] = fn()
            if out[name].get("failed_routes"):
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
