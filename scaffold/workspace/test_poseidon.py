"""Offline acceptance. Each child owns a new Store connection and process."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from poseidon import Forge, Image, digest, recipe, sha, snapshot


def child(home, phase):
    app = Forge(home / "state")
    if phase == "first":
        spec = recipe()
        app.save(spec)
        job = app.start(sorted(home.glob("*.png")), spec)
        app.claim(job)
        row = app.step(job)
        app.export(job, 0)
        start = time.perf_counter()
        app.stop(job)
        print(json.dumps(dict(job=job, stop_ms=(time.perf_counter() - start) * 1000,
                              effect=row["checkpoint"])))
    else:
        job = app.store.get("poseidon/latest")
        row = app.claim(job)
        while row["state"] == "RUNNING":
            row = app.step(job)
        for i, item in enumerate(row["results"]):
            if item["ok"]:
                app.export(job, i)
        print(json.dumps(row))
    app.close()


class TestForge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.src = self.home / "a.png"
        image = Image.new("RGB", (1600, 900), "#254963")
        image.paste("#f5bb63", (432, 72, 1011, 669))
        image.save(self.src)

    def open(self):
        app = Forge(self.home / "state")
        self.addCleanup(app.close)
        return app

    def test_restart(self):
        for name, size in [("b", (900, 1600)), ("c", (81, 60))]:
            Image.new("RGBA", size, "orange").save(self.home / (name + ".png"))
        (self.home / "d.png").write_bytes(b"invalid")
        def inputs():
            return {p.name: sha(snapshot(p)) for p in self.home.glob("*.png")}
        before = inputs()
        started = time.perf_counter()
        def run(phase):
            return json.loads(subprocess.check_output([sys.executable, "-IB", __file__, str(self.home), phase]))
        first = run("first")
        row = run("resume")
        app = self.open()
        self.assertEqual(first["job"], row["job"])
        self.assertEqual(first["effect"], row["results"][0]["effect"])
        self.assertEqual(row["state"], "FAILED")
        self.assertEqual([r.get("size") for r in row["results"]], [[800,450],[450,800],[81,60],None])
        self.assertIn("Decode", row["results"][-1]["error"])
        self.assertEqual(len(list(app.review.glob("*.png"))), 3)
        # A different decoder must see identical RGBA pixels, including alpha.
        binary = shutil.which("ffmpeg")
        with open(binary, "rb") as handle:
            pin = hashlib.file_digest(handle, "sha256").hexdigest()
        self.assertEqual(pin, "05f4251bce9293c2ab492cb17ca7724a0ffd0d06c881ba2ee83b82a89c2fc740")
        for i, r in enumerate(row["results"][:3]):
            pixels = subprocess.check_output([
                binary, "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe",
                "-f", "image2pipe", "-c:v", "png", "-i", "pipe:0", "-frames:v", "1",
                "-pix_fmt", "rgba", "-f", "rawvideo", "pipe:1"],
                input=app.export(row["job"], i).read_bytes(), timeout=15)
            self.assertEqual(sha(pixels), r["pixels"])
        self.assertEqual(len(set(r["effect"] for r in row["results"])), 4)
        changes = app.store.db.total_changes
        self.assertEqual(app.replay(row["job"]), row)
        self.assertEqual(changes, app.store.db.total_changes)
        original = app.tile()
        for spec in [recipe(400, 400, "JPEG", original), original]:
            app.save(spec)
            job = app.start([self.src], app.tile())
            app.claim(job)
            result = app.step(job)["results"][0]
            if spec == original:
                self.assertEqual(result["pixels"], row["results"][0]["pixels"])
            else:
                self.assertEqual(result["size"], [400, 225])
        self.assertEqual(inputs(), before)
        print(json.dumps(dict(first=first, batch=row, total_ms=(time.perf_counter()-started)*1000,
                              independent_png_decoder=pin, restored_pixels=result["pixels"], sources_unchanged=True)))

    def test_revoke_and_stale(self):
        app = self.open()
        job = app.start([self.src], recipe())
        old = app.claim(job)
        other = self.open()
        other.claim(job)
        with self.assertRaises(ValueError):
            app.step(job)
        from hive.storage import Fenced
        with self.assertRaises(Fenced):
            app.change(old, "ACCEPTED")
        other.stop(job, revoke=True)
        with self.assertRaises(ValueError):
            other.claim(job)

    def test_forged_and_corrupt(self):
        app = self.open()
        job = app.start([self.src], recipe())
        rec = app.claim(job)
        app.store.set("forge/" + job, dict(rec, state="ACCEPTED"))
        with self.assertRaisesRegex(ValueError, "History mismatch"):
            app.replay(job)
        app.store.set("forge/" + job, rec)
        (app.home / rec["inputs"][0]["ref"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "digest"):
            app.step(job)

    def test_saved_settings_survive_provider_upgrade(self):
        app = self.open()
        label = "Pillow 12.3.0 / LANCZOS / exif-transpose / v1"
        first = dict(recipe(320, 200, "JPEG"), provider=label)
        app.save(first)
        second = dict(recipe(640, 400, "PNG", parent=first), provider=label)
        app.save(second)
        tile = app.tile()
        self.assertEqual(tile, dict(second, provider=recipe()["provider"]))
        restored = app.saved_recipe("artifacts/" + tile["parent"] + ".json")  # Desk.restore
        self.assertEqual(restored, recipe(320, 200, "JPEG"))
        app.start([self.src], restored)

    def test_restart_reuse(self):
        app = self.open()
        job = app.start([self.src], recipe())
        app.claim(job)
        first = app.step(job)
        self.src.write_bytes(b"replacement")
        other = self.open()
        edited = other.reuse(job, recipe(640, 640, "PNG", first["spec"]))
        other.claim(edited)
        self.assertEqual(other.step(edited)["results"][0]["size"], [640, 360])
        restored = other.reuse(edited, first["spec"])
        other.claim(restored)
        self.assertEqual(other.step(restored)["results"][0]["pixels"], first["results"][0]["pixels"])

    def test_corrupt_data_is_not_retained(self):
        app = self.open()
        self.src.write_bytes(b"not an image")
        job = app.start([self.src], recipe())
        self.assertIsNone(app.replay(job)["inputs"][0]["ref"])
        app.claim(job)
        self.assertEqual(app.step(job)["state"], "FAILED")

    def test_stop_before_publication(self):
        app = self.open()
        job = app.start([self.src], recipe())
        app.claim(job)
        app.step(job)
        check = app.check_stop
        def stop_at_link():
            if list(app.home.glob("*.partial")):
                (app.home / "STOP").touch()
            check()
        app.check_stop = stop_at_link
        with self.assertRaisesRegex(ValueError, "STOP"):
            app.export(job, 0)
        self.assertFalse(list(app.review.glob("*.png")))
        self.assertFalse(list(app.home.glob("*.partial")))

    def test_late_render_cannot_commit_after_revocation(self):
        app = self.open()
        job = app.start([self.src], recipe())
        app.claim(job)
        callback = app.prepare_step(job)
        app.stop(job, revoke=True)
        with self.assertRaisesRegex(ValueError, "Lease lost"):
            app.finish_step(*callback())
        self.assertEqual(app.replay(job)["results"], [])
        with self.assertRaisesRegex(ValueError, "revoked"):
            app.reuse(job, recipe())

    def test_no_overwrite(self):
        app = self.open()
        job = app.start([self.src], recipe())
        app.claim(job)
        app.step(job)
        out = app.export(job, 0)
        out.write_bytes(b"conflict")
        with self.assertRaisesRegex(ValueError, "conflict"):
            app.export(job, 0)
        self.assertEqual(out.read_bytes(), b"conflict")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        child(Path(sys.argv[1]), sys.argv[2])
    else:
        unittest.main()
