"""Tests for HIVE Coordinator, DBOS 3.7.0 durable photo batch, RoleRegistry, and Harmonia integration."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.coordinator import photo_workflow  # noqa: E402
from scaffold.coordinator.role_registry import LAUNCH_ROLES, PRESENTERS, RoleRegistry  # noqa: E402
from scaffold.coordinator.server import create_app, validate_bind_host  # noqa: E402
from scaffold.coordinator.task_store import MODES, TaskStore  # noqa: E402


def make_png(width: int, height: int, rgb: tuple[int, int, int] = (36, 92, 148)) -> bytes:
    """Create a real arbitrary-size RGB PNG using stdlib zlib only (unseen non-fixture input)."""
    row = b"\x00" + bytes(rgb) * width
    raw = row * height

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TestRoleRegistryAndTaskStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_dir = Path(self._tmp.name) / "state"
        self.ts = TaskStore(self.state_dir)
        self.addCleanup(self.ts.close)

    def test_extensible_six_roles_and_presenters(self) -> None:
        roles = self.ts.roles.list_roles()
        self.assertEqual(
            [r["id"] for r in roles],
            ["craft", "image", "model3d", "plan", "device", "sound"],
        )
        self.assertEqual(
            [r["display_name"] for r in roles],
            ["Hephaestus", "Poseidon", "Daedalus", "Athena", "Hermes", "Apollo"],
        )
        # Declarative extension: add a 7th role without touching code
        added = self.ts.roles.register_role(
            {
                "id": "archive",
                "display_name": "Mnemosyne",
                "title": "Archivist",
                "skill_tree_id": "tree.archive",
                "theme_skin": "paper",
                "default_pose": "resting",
                "allowed_scopes": ["archive.read"],
            }
        )
        self.assertEqual(added["display_name"], "Mnemosyne")
        self.assertEqual(len(self.ts.roles.list_roles()), 7)

        # M3: HIVE cannot register roles, use forbidden IDs/scopes, or alter membrane/presenter
        with self.assertRaises(PermissionError):
            self.ts.roles.register_role(
                {
                    "id": "craft",
                    "display_name": "Hacked",
                    "skill_tree_id": "tree.craft",
                    "allowed_scopes": ["root.all"],
                },
                actor="hive",
            )
        for bad_id in ("constructor", "prototype"):
            with self.assertRaises(ValueError):
                self.ts.roles.register_role(
                    {"id": bad_id, "display_name": "Bad", "skill_tree_id": "tree.bad", "allowed_scopes": ["photo.edit"]},
                    actor="user",
                )
        for bad_scope in ("alter_membrane", "bypass_egress", "disable_stop", "membrane.alter", "egress.bypass"):
            with self.assertRaises(PermissionError):
                self.ts.roles.register_role(
                    {"id": "badscope", "display_name": "BadScope", "skill_tree_id": "tree.bad", "allowed_scopes": [bad_scope]},
                    actor="user",
                )

        # Selectable Butler/Genie/Pantheon without affinity-gating
        for p in PRESENTERS:
            self.assertEqual(self.ts.roles.set_presenter(p), p)
            self.assertEqual(self.ts.roles.get_presenter(), p)

    def test_task_record_modes_tile_revocation_and_grid05a_snapshot(self) -> None:
        rec = self.ts.create_task(goal="Resize unseen stills", mode="show", role_id="image")
        tid = rec["id"]
        for m in MODES:
            rec = self.ts.update_task(tid, mode=m)
            self.assertEqual(rec["mode"], m)
            self.assertEqual(rec["recovery"]["mode"], m)
        self.assertGreaterEqual(len(rec["teach_steps"]), 5)

        img1 = make_png(480, 320, (20, 120, 180))
        img2 = make_png(300, 600, (210, 90, 40))
        h1, h2 = _sha(img1), _sha(img2)
        rec = self.ts.add_input_bytes(tid, "unseen_one.png", img1)
        rec = self.ts.add_input_bytes(tid, "unseen_two.png", img2)
        self.ts.update_task(tid, params={"fit": "long", "size": 160, "format": "png", "quality": 0.9, "enlarge": False, "crop": None})

        # Run batch through core workflow synchronously to populate HIVE Store + forge/<job>
        rec_run = self.ts.prepare_batch_run(tid)
        item_ids = [it["id"] for it in rec_run["run"]["items"]]
        res = photo_workflow._run_batch_core(str(self.state_dir), tid, item_ids, photo_workflow._run_item_core)
        self.assertEqual(res["state"], "done")

        done = self.ts.get_task(tid)
        self.assertEqual(len(done["outputs"]), 2)
        self.assertEqual([o["width"] for o in done["outputs"]], [160, 80])
        # Originals remain byte-for-byte intact
        self.assertEqual(_sha(self.ts.read_blob_bytes(done["inputs"]["files"][0]["artifact_ref"])), h1)
        self.assertEqual(_sha(self.ts.read_blob_bytes(done["inputs"]["files"][1]["artifact_ref"])), h2)

        # Verify grid05a/forge.mjs snapshot() reads our Coordinator SQLite Store cleanly
        if shutil.which("node"):
            js = (
                "import {snapshot} from './scaffold/interface/grid05a/forge.mjs';"
                "console.log(JSON.stringify(snapshot(process.argv[1])));"
            )
            proc = subprocess.run(
                ["node", "-e", js, str(self.state_dir)],
                cwd=str(_REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=20,
                check=True,
            )
            snap = json.loads(proc.stdout.strip())
            self.assertEqual(snap["source"], "forge")
            self.assertEqual(snap["truth"], "live")
            self.assertEqual(snap["state"], "done")
            self.assertEqual(snap["progress"], {"done": 2, "total": 2})

        # Convert finished task into a reusable Forge Tile
        tile = self.ts.create_tile_from_task(tid, "Thumb 160 PNG")
        self.assertEqual(tile["params"]["size"], 160)
        self.assertEqual(len(self.ts.list_tiles()), 1)

        # Revocation clears outputs and blocks subsequent runs immediately
        revoked = self.ts.revoke_task(tid)
        self.assertEqual(revoked["outputs"], [])
        self.assertTrue(self.ts.is_revoked(revoked))
        with self.assertRaises(PermissionError):
            self.ts.prepare_batch_run(tid)


class TestCoordinatorServerAndAuth(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_dir = Path(self._tmp.name) / "state"
        self.html = Path(self._tmp.name) / "HexGenieOS.html"
        self.html.write_text(
            "<!doctype html><html><head><title>Test</title></head><body>OK</body></html>",
            encoding="utf-8",
        )
        self.token = "test-session-token-123"
        self.app = create_app(
            self.state_dir,
            token=self.token,
            html_path=self.html,
            allowed_origins={"http://127.0.0.1:8765"},
            use_dbos=False,
        )

    def test_photo_tile_preview_matches_persisted_png_and_defaults_do_not_change(self) -> None:
        headers = {"X-HG-Token": self.token, "Origin": "http://127.0.0.1:8765"}
        with TestClient(self.app, base_url="http://127.0.0.1:8765", headers=headers) as client:
            saved = {"fit": "long", "size": 800, "format": "jpeg", "quality": 0.86, "enlarge": False, "crop": None}
            tid = client.post("/api/tasks", json={"params": saved}).json()["task"]["id"]
            path = f"/api/tasks/{tid}/tile"
            tile = client.post(path, json={"name": "Review image", "editable": ["size", "format"], "expected_params": saved}).json()["tile"]
            other = client.post(path, json={"name": "Review image", "editable": []}).json()["tile"]
            self.assertNotEqual(tile["id"], other["id"])
            self.assertEqual(other["editable"], [])
            original = make_png(1200, 900)
            files = [{"name": "garden.png", "data_b64": base64.b64encode(original).decode("ascii")}]
            preview = {**saved, "size": 320, "format": "png"}
            run = client.post(f"/api/tiles/{tile['id']}/run", json={"files": files, "params": preview})
            self.assertEqual(run.status_code, 200, run.text[:250])
            task = run.json()["task"]
            self.assertEqual(task["tile_id"], tile["id"])
            self.assertEqual(task["inputs"]["params"], preview)
            self.assertEqual(task["run"]["params"], preview)
            self.assertEqual(task["run"]["state"], "done")
            output, = task["outputs"]
            dl = client.get(f"/api/tasks/{task['id']}/outputs/{output['id']}")
            self.assertEqual(dl.headers["content-type"], "image/png")
            self.assertEqual(dl.content[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", dl.content[16:24]), (320, 240))
            self.assertEqual(_sha(dl.content), output["sha256"])
            reopened = TaskStore(self.state_dir)
            try:
                stored = reopened.get_task(task["id"])
                self.assertEqual(reopened.read_blob_bytes(stored["outputs"][0]["artifact_ref"]), dl.content)
                self.assertEqual(reopened.read_blob_bytes(stored["inputs"]["files"][0]["artifact_ref"]), original)
                self.assertEqual(reopened.get_tile(tile["id"]), tile)
                self.assertEqual(reopened.get_task(tid)["inputs"]["params"], saved)
            finally:
                reopened.close()
            # A subsequent quick run uses the immutable defaults. Size includes the fit and enlarge controls.
            rerun = client.post(f"/api/tiles/{tile['id']}/run", json={"files": files}).json()["task"]
            self.assertEqual(rerun["run"]["params"], saved)
            out = rerun["outputs"][0]
            self.assertEqual((out["width"], out["height"], out["type"]), (800, 600, "image/jpeg"))
            percent = TaskStore.tile_run_params(tile, {"fit": "percent", "size": 120, "enlarge": True})
            self.assertEqual(percent, {**saved, "fit": "percent", "size": 120, "enlarge": True})

    def test_photo_tile_stale_or_invalid_inputs_leave_no_partial_work(self) -> None:
        headers = {"X-HG-Token": self.token, "Origin": "http://127.0.0.1:8765"}
        with TestClient(self.app, base_url="http://127.0.0.1:8765", headers=headers) as client:
            task = client.post("/api/tasks", json={}).json()["task"]
            path = f"/api/tasks/{task['id']}/tile"
            stale = {**task["inputs"]["params"], "format": "png"}
            self.assertEqual(client.post(path, json={"expected_params": stale}).status_code, 409)
            self.assertEqual(client.post(path, json={"editable": ["not-a-field"]}).status_code, 400)
            self.assertEqual(client.get("/api/tiles").json()["tiles"], [])
            locked = client.post(path, json={"editable": []}).json()["tile"]
            url = f"/api/tiles/{locked['id']}/run"
            files = [{"name": "fixture.png", "data_b64": base64.b64encode(make_png(90, 60)).decode("ascii")}]
            for params in (None, [], {"format": "png"}, {"size": 320}, {"quality": 0.9}, {"fit": "width"},
                           {"enlarge": True}, {"size": False}, {"crop": {}}, {"other": 12}):
                with self.subTest(params=params):
                    self.assertEqual(client.post(url, json={"files": files, "params": params}).status_code, 400)
            bad_image = base64.b64encode(b"not a photo").decode("ascii")
            truncated = base64.b64encode(make_png(90, 60)[:-3]).decode("ascii")
            damaged = bytearray(make_png(90, 60))
            damaged[49] ^= 255
            corrupt = base64.b64encode(damaged).decode("ascii")
            for bad in (None, {}, {"data_b64": 1}, {"data_b64": "bad!"}, {"data_b64": ""},
                        {"data_b64": bad_image}, {"data_b64": truncated}, {"data_b64": corrupt}):
                with self.subTest(file=bad):
                    self.assertEqual(client.post(url, json={"files": files + [bad]}).status_code, 400)
            self.assertEqual(client.post("/api/tiles/index/run", json={"files": files}).status_code, 404)
            self.assertEqual([t["id"] for t in client.get("/api/tasks").json()["tasks"]], [task["id"]])
            self.assertFalse(list((self.state_dir / "artifacts").glob("*")))

    def test_photo_guard_rejects_worker_guest_stop_and_firewall_before_writes(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        hdr = {"X-HG-Token": self.token, "Origin": "http://127.0.0.1:8765"}
        with TestClient(self.app, base_url="http://127.0.0.1:8765", headers=hdr) as client:
            tid = client.post("/api/tasks", json={}).json()["task"]["id"]
            tile_id = client.post(f"/api/tasks/{tid}/tile", json={"name": "Baseline"}).json()["tile"]["id"]
            files = [{"data_b64": base64.b64encode(make_png(88, 112)).decode("ascii")}]
            cases = [("PATCH", f"/api/tasks/{tid}", {"goal": "Should not change"}),
                     ("POST", f"/api/tasks/{tid}/tile", {"name": "Denied"}),
                     ("POST", f"/api/tiles/{tile_id}/run", {"files": files})]
            original = client.get("/api/tasks").json()["tasks"]

            def denied(expected: int, headers=None):
                for method, route, payload in cases:
                    response = client.request(method, route, json=payload, headers=headers)
                    self.assertEqual(response.status_code, expected, response.text[:240])
                store = TaskStore(self.state_dir)
                try:
                    self.assertEqual(store.list_tasks(), original)
                    self.assertEqual([tile["id"] for tile in store.list_tiles()], [tile_id])
                    self.assertIsNone(store.store.get("poseidon/latest"))
                    self.assertEqual(list(store.store.artifacts.iterdir()), [])
                finally:
                    store.close()

            denied(403, {"X-HG-Token": self.app.state.hive_token})
            client.post("/api/profiles/guest/enter").raise_for_status()
            denied(403)
            client.post("/api/profiles/guest/exit").raise_for_status()
            with patch("scaffold.coordinator.server.EffectFirewall.evaluate",
                       return_value=SimpleNamespace(verdict="ESCALATE")):
                denied(403)
            gates = self.app.state.f17_gates
            original_snapshot = gates.action_snapshot
            for change, expected in ((lambda: gates.profile_changing("profile_switch"), 409),
                                     (lambda: gates.close_motion("global_stop"), 423)):
                def changed(read_id):
                    admission = original_snapshot(read_id)
                    change()
                    return admission
                with patch.object(gates, "action_snapshot", side_effect=changed):
                    denied(expected)
            client.post("/api/stop").raise_for_status()
            denied(423)

    def test_photo_gate_rechecked_after_heavy_io_and_partial_commit_is_rolled_back(self) -> None:
        from unittest.mock import patch
        from scaffold.coordinator import pillow_worker

        hdr = {"X-HG-Token": self.token, "Origin": "http://127.0.0.1:8765"}
        with TestClient(self.app, base_url="http://127.0.0.1:8765", headers=hdr) as client:
            tid = client.post("/api/tasks", json={}).json()["task"]["id"]
            tile_id = client.post(f"/api/tasks/{tid}/tile", json={}).json()["tile"]["id"]
            url = f"/api/tiles/{tile_id}/run"
            files = [{"data_b64": base64.b64encode(make_png(width, 60)).decode("ascii")} for width in (90, 45)]
            original = client.get("/api/tasks").json()["tasks"]
            gates = self.app.state.f17_gates
            validate = pillow_worker.validate_still
            stage = TaskStore._photo_input
            attach = TaskStore._attach_photo
            prepare = TaskStore.prepare_batch_run
            rename = Path.replace
            moved = []

            def profile_switch(*args, **kwargs):
                validate(*args, **kwargs)
                gates.profile_changing("profile_switch")

            def stopped(*args, **kwargs):
                entry = stage(*args, **kwargs)
                gates.close_motion("global_stop")
                return entry

            def fail_second(ts, rec, entry):
                if rec["inputs"]["files"]:
                    raise ValueError("Injected metadata failure")
                attach(ts, rec, entry)

            def fail_after_snapshot(ts, task_id):
                prepare(ts, task_id)
                raise ValueError("Injected failure after staging a Forge event")

            def fail_second_rename(path, dest):
                if path.parent.name.startswith(".tile-"):
                    if moved:
                        raise ValueError("Injected failure after publishing one blob")
                    moved.append(dest)
                return rename(path, dest)

            for fault, expected in ((patch.object(pillow_worker, "validate_still", side_effect=profile_switch), 409),
                                    (patch.object(TaskStore, "_photo_input", side_effect=stopped), 423),
                                    (patch.object(TaskStore, "_attach_photo", fail_second), 400),
                                    (patch.object(TaskStore, "prepare_batch_run", fail_after_snapshot), 400),
                                    (patch.object(Path, "replace", fail_second_rename), 400)):
                with fault:
                    response = client.post(url, json={"files": files})
                self.assertEqual(response.status_code, expected, response.text[:160])
                self.assertEqual(client.get("/api/tasks").json()["tasks"], original)
                self.assertFalse(list((self.state_dir / "artifacts").glob("*")))
                self.assertFalse(list(self.state_dir.glob(".tile-*")))
            self.assertEqual(len(moved), 1)

    def test_loopback_only_auth_origin_harmonia_and_tile_routes(self) -> None:
        with self.assertRaises(PermissionError):
            validate_bind_host("0.0.0.0")

        with TestClient(self.app, base_url="http://127.0.0.1:8765") as client:
            # Unauthenticated GET / and hive-token GET / NEVER expose session_token (Fix A / M3)
            unauth_home = client.get("/")
            self.assertEqual(unauth_home.status_code, 401)
            self.assertNotIn(self.token, unauth_home.text)
            hive_home = client.get("/", headers={"X-HG-Token": self.app.state.hive_token})
            self.assertEqual(hive_home.status_code, 401)
            self.assertNotIn(self.token, hive_home.text)

            # Single-use ?boot= swaps to HttpOnly cookie and redirects; replay is 401
            boot_resp = client.get(f"/?boot={self.app.state.boot_token}", follow_redirects=False)
            self.assertEqual(boot_resp.status_code, 303)
            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn('meta name="hg-coordinator"', home.text)
            self.assertIn(self.token, home.text)
            self.assertNotIn("hg-coordinator", self.html.read_text(encoding="utf-8"))
            self.assertEqual(client.get(f"/?boot={self.app.state.boot_token}", follow_redirects=False).status_code, 401)

            # Missing/wrong token refused (401), foreign Origin refused (403)
            self.assertEqual(client.get("/api/snapshot").status_code, 401)
            self.assertEqual(client.get("/api/snapshot", headers={"X-HG-Token": "wrong"}).status_code, 401)
            self.assertEqual(
                client.get("/api/snapshot", headers={"X-HG-Token": self.token, "Origin": "http://evil.example"}).status_code,
                403,
            )

            # Separate HIVE worker token cannot mutate roles, presenter, membrane, or user stop (M3 -> 403)
            hive_hdrs = {"X-HG-Token": self.app.state.hive_token, "Origin": "http://127.0.0.1:8765"}
            self.assertEqual(client.get("/api/snapshot", headers=hive_hdrs).status_code, 200)
            self.assertEqual(client.put("/api/presenter", headers=hive_hdrs, json={"presenter": "pantheon"}).status_code, 403)
            self.assertEqual(client.post("/api/harmonia/state", headers=hive_hdrs, json={"manual_lock": True}).status_code, 403)
            self.assertEqual(client.post("/api/harmonia/override", headers=hive_hdrs, json={"kind": "auto_mode"}).status_code, 403)
            self.assertEqual(client.post("/api/harmonia/flush", headers=hive_hdrs).status_code, 403)
            self.assertEqual(client.post("/api/harmonia/intent", headers=hive_hdrs, json={"intent": "hack"}).status_code, 403)
            self.assertEqual(client.post("/api/stop", headers=hive_hdrs).status_code, 403)
            self.assertEqual(
                client.post(
                    "/api/roles",
                    headers=hive_hdrs,
                    json={"id": "xrole", "display_name": "X", "skill_tree_id": "tree.x", "allowed_scopes": ["task.custom"]},
                ).status_code,
                403,
            )
            self.assertEqual(
                client.post("/api/stop", headers={"X-HG-Token": self.token, "X-HG-Actor": "hive", "Origin": "http://127.0.0.1:8765"}).status_code,
                403,
            )
            # HIVE token cannot spoof source='harmonia' on /api/harmonia/proposals, read /why, or pause/resume/revoke tasks
            spoof_prop = {
                "id": "prop_spoof_1",
                "source": "harmonia",
                "kind": "nudge",
                "interruption_class": "critical",
                "risk_tier": 0,
                "data_class": "P2",
                "payload": {"say": "Spoofed critical"},
                "provenance": {"rule_id": "safety.emergency", "why_plain": "Spoofed critical alert.", "signals": []},
                "overrides": ["why"],
            }
            self.assertEqual(client.post("/api/harmonia/proposals", headers=hive_hdrs, json=spoof_prop).status_code, 403)
            self.assertEqual(client.get("/api/harmonia/why", headers=hive_hdrs).status_code, 403)

            hdrs = {"X-HG-Token": self.token, "Origin": "http://127.0.0.1:8765"}
            snap = client.get("/api/snapshot", headers=hdrs).json()
            self.assertTrue(snap["ok"])
            self.assertEqual(len(snap["roles"]), 6)

            # Create task, upload unseen photo, run batch, save tile, re-run tile
            created = client.post("/api/tasks", headers=hdrs, json={"goal": "Resize unseen", "mode": "do"}).json()["task"]
            tid = created["id"]
            png_b64 = base64.b64encode(make_png(400, 200, (90, 180, 110))).decode("ascii")
            client.post(f"/api/tasks/{tid}/files", headers=hdrs, json={"name": "garden.png", "data_b64": png_b64})
            client.patch(
                f"/api/tasks/{tid}",
                headers=hdrs,
                json={"mode": "teach", "params": {"fit": "long", "size": 100, "format": "jpeg", "quality": 0.85, "enlarge": False, "crop": None}},
            )
            started = client.post(f"/api/tasks/{tid}/batch/start", headers=hdrs)
            self.assertEqual(started.status_code, 200)
            finished = started.json()["task"]
            self.assertEqual(finished["run"]["state"], "done")
            self.assertEqual(finished["outputs"][0]["width"], 100)
            self.assertEqual(finished["outputs"][0]["height"], 50)

            # Download exported image bytes
            dl = client.get(f"/api/tasks/{tid}/outputs/{finished['outputs'][0]['id']}", headers=hdrs)
            self.assertEqual(dl.status_code, 200)
            self.assertTrue(dl.content.startswith(b"\xff\xd8\xff"))  # valid JPEG

            # HIVE token cannot pause, resume, or revoke user tasks
            self.assertEqual(client.post(f"/api/tasks/{tid}/batch/pause", headers=hive_hdrs).status_code, 403)
            self.assertEqual(client.post(f"/api/tasks/{tid}/batch/resume", headers=hive_hdrs).status_code, 403)
            self.assertEqual(client.post(f"/api/tasks/{tid}/revoke", headers=hive_hdrs).status_code, 403)

            # Save as Forge tile and apply to new unseen image
            tile = client.post(f"/api/tasks/{tid}/tile", headers=hdrs, json={"name": "JPEG 100"}).json()["tile"]
            png2_b64 = base64.b64encode(make_png(200, 400, (240, 40, 90))).decode("ascii")
            rerun = client.post(
                f"/api/tiles/{tile['id']}/run",
                headers=hdrs,
                json={"files": [{"name": "portrait.png", "data_b64": png2_b64}]},
            ).json()["task"]
            self.assertEqual(rerun["run"]["state"], "done")
            self.assertEqual((rerun["outputs"][0]["width"], rerun["outputs"][0]["height"]), (50, 100))

            # Harmonia why? & stop routes
            why = client.get("/api/harmonia/why", headers=hdrs).json()["why"]
            self.assertIsNotNone(why)
            self.assertIn("hive.photo", why["rule_id"])
            stop = client.post("/api/stop", headers=hdrs).json()
            self.assertTrue(stop["stopped"])
            self.assertEqual(stop["model_calls"], 0)


@unittest.skipUnless(photo_workflow.HAS_DBOS, "DBOS 3.7.0 runtime required for live crash/resume subprocess test")
class TestDBOSCrashResume(unittest.TestCase):
    def test_mid_batch_kill_and_dbos_resume_zero_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "dbos-state"
            ts = TaskStore(state_dir)
            rec = ts.create_task(goal="Crash resume unseen 3", mode="do")
            tid = rec["id"]
            ts.update_task(tid, params={"fit": "long", "size": 120, "format": "png", "quality": 0.9, "enlarge": False, "crop": None})
            originals = {}
            for idx, (w, h, rgb) in enumerate([(360, 240, (10, 20, 30)), (240, 360, (40, 50, 60)), (300, 300, (70, 80, 90))]):
                raw = make_png(w, h, rgb)
                originals[f"img_{idx}.png"] = _sha(raw)
                ts.add_input_bytes(tid, f"img_{idx}.png", raw)
            ts.close()

            # Launch real DBOS batch with per-item delay; redirect stdout/stderr to file so DBOS logs never block 4KB pipe.
            env = dict(os.environ)
            env["HIVE_TEST_ITEM_DELAY_MS"] = "900"
            log_path = Path(td) / "dbos-child.log"
            log_file = open(log_path, "wb")
            proc = subprocess.Popen(
                [sys.executable, "-B", "-m", "scaffold.coordinator.photo_workflow", "start", "--state-dir", str(state_dir), "--task-id", tid],
                cwd=str(_REPO_ROOT),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
            try:
                saw_one = False
                deadline = time.monotonic() + 30.0
                while time.monotonic() < deadline:
                    time.sleep(0.15)
                    probe = TaskStore(state_dir)
                    try:
                        cur = probe.get_task(tid)
                        done_count = len(cur.get("outputs", []))
                    finally:
                        probe.close()
                    if done_count >= 1:
                        saw_one = True
                        break
                self.assertTrue(saw_one, "expected item 0 to complete before kill")
                proc.kill()
                proc.wait(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                log_file.close()

            # Confirm batch was interrupted before finishing all 3 items
            mid = TaskStore(state_dir)
            try:
                mid_rec = mid.get_task(tid)
                self.assertLess(len(mid_rec["outputs"]), 3)
            finally:
                mid.close()

            # Resume in a fresh DBOS process without delay
            res_env = dict(os.environ)
            res_env.pop("HIVE_TEST_ITEM_DELAY_MS", None)
            resumed = subprocess.run(
                [sys.executable, "-B", "-m", "scaffold.coordinator.photo_workflow", "resume", "--state-dir", str(state_dir)],
                cwd=str(_REPO_ROOT),
                env=res_env,
                capture_output=True,
                text=True,
                timeout=45,
                check=True,
            )
            self.assertIn("resumed", resumed.stdout)

            final_ts = TaskStore(state_dir)
            try:
                fin = final_ts.get_task(tid)
                self.assertEqual(fin["run"]["state"], "done")
                self.assertEqual(len(fin["outputs"]), 3)
                out_ids = [o["inputId"] for o in fin["outputs"]]
                self.assertEqual(len(set(out_ids)), 3)  # Zero duplicates!
                for f in fin["inputs"]["files"]:
                    self.assertEqual(_sha(final_ts.read_blob_bytes(f["artifact_ref"])), originals[f["name"]])
            finally:
                final_ts.close()


if __name__ == "__main__":
    unittest.main()
