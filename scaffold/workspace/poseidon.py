"""HIVE-242/243. Local, user-selected stills only. Run with Python 3.11 -IB."""
import base64
import hashlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
import uuid

from PIL import Image, ImageOps, _imaging, __version__

ROOT = Path(__file__).resolve().parents[2]
_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_SRC  # noqa: E402
HOME = ROOT / "runtime/poseidon"
SOURCE = HIVE_SRC
LIMIT = 16 * 1024 * 1024
PROVIDER = "Pillow 13.0.0 / LANCZOS / exif-transpose / v1"
SCOPE = "poseidon.selected-stills.local-review.v1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def load_store():
    pins = json.loads((ROOT / "scaffold/durable/executor_dependencies_20261222.json").read_bytes())["files"]
    for name in ("hive/__init__.py", "hive/storage.py"):
        require(sha((SOURCE / name).read_bytes()) == pins["src/" + name], "Store pin changed")
    sys.path.insert(0, str(SOURCE))
    from hive.storage import Store
    return Store


Store = load_store()


def available():
    return (__version__ == "13.0.0" and sha(Path(_imaging.__file__).read_bytes()) ==
            "1ead5ef5fb2b0b40d5a92c4baa5e4e111b187e9f9f4e895a1ab8cea8e12318f2")


def recipe(width=800, height=800, fmt="PNG", parent=None):
    require(all(type(n) is int and 1 <= n <= 4096 for n in (width, height)), "Bounds must be 1–4096")
    require(fmt in ("PNG", "JPEG"), "Unsupported format")
    return dict(version=1 if not parent else parent["version"] + 1,
                parent=digest(parent) if parent else None, width=width, height=height,
                format=fmt, provider=PROVIDER, fallback=None, scope=SCOPE,
                steps=["decode.still", "HIVE-242.fit.no-upscale", "HIVE-243.encode", "reopen.v1"],
                inputs=["PNG", "JPEG"], rights="User-selected local review only")


def render(data, spec):
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as im:
        require(im.width * im.height <= 20_000_000 and not getattr(im, "is_animated", False),
                "Expected a still of at most 20 megapixels")
        image = ImageOps.exif_transpose(im).convert("RGBA")
    original = image.size
    # Pillow 13 pre-reduces RGBA by default; None keeps the pixels Pillow 12 produced.
    image.thumbnail((spec["width"], spec["height"]), Image.Resampling.LANCZOS, reducing_gap=None)
    if spec["format"] == "JPEG":
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        image = flat
    out = io.BytesIO()
    image.save(out, format=spec["format"])
    return original, out.getvalue()


def check(data, original, spec):
    w, h = original
    scale = min(1, spec["width"] / w, spec["height"] / h)
    with Image.open(io.BytesIO(data), formats=[spec["format"]]) as im:
        im.load()
        require(im.width <= min(w, spec["width"]) and im.height <= min(h, spec["height"])
                and abs(im.width - w * scale) <= 1 and abs(im.height - h * scale) <= 1,
                "Failed proportional fit")
        return dict(size=list(im.size), pixels=sha(im.convert("RGBA").tobytes()), sha256=sha(data))


def plain(path):
    s = path.lstat()
    require(not getattr(s, "st_file_attributes", 0) & 1024 and not path.is_symlink()
            and path.resolve() == path.absolute(), "Indirect path refused")
    return s


def snapshot(path):
    require(path.is_absolute() and path.drive.upper() in ("C:", "D:") and ":" not in str(path)[2:],
            "Select a local file on C or D")
    require(path.suffix.lower() in (".jpg", ".jpeg", ".png"), "Only PNG and JPEG files")
    s = plain(path)
    require(path.is_file() and s.st_nlink == 1 and s.st_size <= LIMIT, "Expected a local still up to 16 MiB")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) == s.st_size, "Source changed")
    return data


def private_home():
    from importlib.util import module_from_spec, spec_from_file_location
    require(sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode, "Launch with -IB")
    script = Path("D:/hive-work/hx-resume-20261213/integration/scaffold/runner/test_paired_trial.py")
    require(sha(script.read_bytes()) == "66b0e4405f80d97b705ab780c0082cbf250fdead4d999dae08dbcdf9f9fc70b6",
            "Home helper changed")
    spec = spec_from_file_location("home_helper", script)
    helper = module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.plain(ROOT)
    for directory in (HOME.parent, HOME):
        if not os.path.lexists(directory):
            helper.create_home(directory)
        helper.plain(directory)
    verify = """
    $ErrorActionPreference = 'Stop'
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    foreach ($p in 'runtime','runtime/poseidon') {
        $acl = Get-Acl -LiteralPath $p
        if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $owner -or
            $acl.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access) -cne
            'D:P(A;OICI;FA;;;CO)(A;;FA;;;OW)') { exit 2 }
    }
    """
    result = subprocess.run([r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                             "-NoProfile", "-NonInteractive", "-Command", verify],
                            cwd=ROOT, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    require(result.returncode == 0, "Owner-only storage required")


class Forge:
    def __init__(self, home=HOME):
        self.home = home
        self.check_stop()
        if home == HOME:
            private_home()
        else:
            home.mkdir(parents=True, exist_ok=True)
        plain(home)
        for p in home.iterdir():
            plain(p)
        self.review = home / "review"
        self.review.mkdir(exist_ok=True)
        plain(self.review)
        self.store = Store(home)
        self.owner = uuid.uuid4().hex

    def check_stop(self):
        for p in (ROOT / "STOP", ROOT / "ledger/overseer/STOP", self.home / "STOP"):
            require(not os.path.lexists(p), "STOP")

    def close(self):
        self.store.close()

    def replay(self, job):
        view = self.store.project_job(job)
        require(not view["gaps"] and view["record"] == self.store.get("forge/" + job), "History mismatch")
        return view["record"]

    def save(self, spec):
        self.check_stop()
        ref = self.store.put_artifact(spec)
        self.store.set("poseidon/tile", ref)
        return ref

    def tile(self):
        ref = self.store.get("poseidon/tile")
        return self.saved_recipe(ref) if ref else recipe()

    def saved_recipe(self, ref):
        """Saved settings outlive a Pillow upgrade: same recipe and history, current provider label."""
        return dict(self.store.read_artifact(ref), provider=PROVIDER)

    def start(self, paths, spec):
        self.check_stop()
        previous = self.store.get("poseidon/latest")
        if previous:
            require(self.replay(previous)["state"] in ("ACCEPTED", "FAILED", "WITHDRAWN"),
                    "Resume or revoke the previous batch")
        return self.queue_inputs(self.read_inputs(paths), spec, previous)

    def read_inputs(self, paths, cancelled=lambda: False):
        require(0 < len(paths) <= 128 and len(set(paths)) == len(paths), "Choose 1–128 distinct images")
        items, total, validated = [], 0, []
        for path in paths:
            require(not cancelled(), "Import cancelled")
            self.check_stop()
            data = snapshot(path)
            total += len(data)
            require(total <= 128 * 1024 * 1024, "Batch exceeds 128 MiB")
            try:
                with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as im:
                    require(im.width * im.height <= 20_000_000 and not getattr(im, "is_animated", False),
                            "Unsupported size or animation")
                    im.load()
                validated.append(data)
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                validated.append(None)
            items.append(dict(name=path.name, sha256=sha(data), ref=None))
        return items, validated

    def queue_inputs(self, batch, spec, previous):
        require(available() and spec["provider"] == PROVIDER and spec["scope"] == SCOPE,
                "Provider or scope unavailable")
        recipe(spec["width"], spec["height"], spec["format"])
        require(self.store.get("poseidon/latest") == previous, "The active job changed")
        if previous:
            require(self.replay(previous)["state"] in ("ACCEPTED", "FAILED", "WITHDRAWN"),
                    "Resume or revoke the previous batch")
        self.check_stop()
        items, validated = batch
        require(0 < len(items) == len(validated) <= 128, "Invalid batch")
        for item, data in zip(items, validated):
            self.check_stop()
            if data is not None:
                item["ref"] = self.store.put_artifact(base64.b64encode(data).decode())
        return self._queue(items, spec, previous)

    def reuse(self, job, spec):
        self.check_stop()
        require(available() and spec["provider"] == PROVIDER and spec["scope"] == SCOPE,
                "Provider or scope unavailable")
        recipe(spec["width"], spec["height"], spec["format"])
        rec = self.replay(job)
        require(rec["state"] in ("ACCEPTED", "FAILED"), "Cannot reuse pending or revoked inputs")
        return self._queue(rec["inputs"], spec, job)

    def _queue(self, items, spec, previous):
        self.check_stop()
        job = uuid.uuid4().hex
        rec = dict(job=job, parent=previous, spec=spec, inputs=items,
                   scope=SCOPE, seat="Poseidon", model=None, state="QUEUED", requirement_revision=digest(spec),
                   generation=0, owner=None, results=[], cursor=0, checkpoint="inputs", utc=time.time())
        s = self.store
        s.db.execute("BEGIN IMMEDIATE")
        try:
            require(s.get("poseidon/latest") == previous, "Another batch started")
            s.commit_in_txn("forge/" + job, create=True, fence=None, job_id=job,
                            event_id=job + ".start", event_type="forge.queued", mutate=lambda r: r.update(rec))
            s.set("poseidon/latest", job)
            s.db.execute("COMMIT")
        except BaseException:
            s.db.execute("ROLLBACK")
            raise
        return job

    def change(self, rec, state, **fields):
        self.check_stop()
        return self.store.commit_record("forge/" + rec["job"], job_id=rec["job"],
            fence={k: rec[k] for k in ("generation", "owner", "requirement_revision", "event_cursor")},
            fence_of=lambda r: r, event_id=uuid.uuid4().hex, event_type="forge." + state.lower(),
            mutate=lambda r: r.update(state=state, utc=time.time(), **fields))["record"]

    def claim(self, job):
        rec = self.replay(job)
        require(rec["state"] in ("QUEUED", "RUNNING", "HELD") and rec["scope"] == SCOPE,
                "Job is closed or permission revoked")
        require(available() and rec["spec"]["provider"] == PROVIDER, "Provider changed")
        require(digest(rec["spec"]) == rec["requirement_revision"], "Recipe changed")
        return self.change(rec, "RUNNING", owner=self.owner, generation=rec["generation"] + 1)

    def stop(self, job, revoke=False):
        rec = self.replay(job)
        require(rec["state"] in ("RUNNING", "HELD", "QUEUED"), "Job already closed")
        return self.change(rec, "WITHDRAWN" if revoke else "HELD", owner=None,
                           generation=rec["generation"] + 1)

    def step(self, job):
        return self.finish_step(*self.prepare_step(job)())

    def prepare_step(self, job):
        """Return a render callback without a Store handle or write operations."""
        self.check_stop()
        rec = self.replay(job)
        require(rec["state"] == "RUNNING" and rec["owner"] == self.owner, "Lease lost")
        i, spec = rec["cursor"], rec["spec"]
        item = rec["inputs"][i]
        effect = digest([job, rec["requirement_revision"], i, item["sha256"]])
        if item["ref"]:
            data = base64.b64decode(self.store.read_artifact(item["ref"]), validate=True)
            require(sha(data) == item["sha256"], "Input integrity failure")
        def compute():
            output = None
            start = time.perf_counter()
            result = dict(effect=effect, name=item["name"], origin="OBS", check="reopen.v1", attempt=rec["generation"])
            try:
                require(item["ref"], "Invalid input")
                original, output = render(data, spec)
                result.update(check(output, original, spec), original=list(original))
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                result.update(ok=False, error="Decode or fit failed / " + type(exc).__name__)
            else:
                result.update(ok=True)
            result["ms"] = round((time.perf_counter() - start) * 1000, 2)
            return rec, result, output
        return compute

    def finish_step(self, rec, result, output):
        self.check_stop()
        require(self.replay(rec["job"]) == rec and rec["owner"] == self.owner, "Lease lost")
        i, effect = rec["cursor"], result["effect"]
        if result["ok"]:
            result["ref"] = self.store.put_artifact(base64.b64encode(output).decode())
        results = rec["results"] + [result]
        state = "RUNNING" if i + 1 < len(rec["inputs"]) else (
            "ACCEPTED" if all(r["ok"] for r in results) else "FAILED")
        return self.change(rec, state, results=results, cursor=i + 1, checkpoint=effect)

    def export(self, job, index):
        self.check_stop()
        rec = self.replay(job)
        require(rec["state"] != "WITHDRAWN", "Permission revoked")
        require(type(index) is int and 0 <= index < len(rec["results"]), "Invalid result")
        row = rec["results"][index]
        require(row["ok"], "Failed check")
        data = base64.b64decode(self.store.read_artifact(row["ref"]), validate=True)
        require(sha(data) == row["sha256"], "Output changed")
        expected = digest([job, rec["requirement_revision"], index, rec["inputs"][index]["sha256"]])
        require(row["effect"] == expected, "Invalid export identity")
        plain(self.review)
        label = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(row["name"]).stem)[:36].strip("-") or "image"
        suffix = ".png" if rec["spec"]["format"] == "PNG" else ".jpg"
        path = self.review / f"{index+1:03}-{label}-{expected[:24]}{suffix}"
        db = self.store.db
        db.execute("BEGIN IMMEDIATE")
        try:
            current = self.replay(job)
            require(current == rec and current["state"] != "WITHDRAWN", "Stale export")
            self.check_stop()
            if not os.path.lexists(path):
                tmp = self.home / (uuid.uuid4().hex + ".partial")
                handle = tmp.open("xb")
                try:
                    with handle as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                    self.check_stop()
                    os.link(tmp, path)
                finally:
                    tmp.unlink(missing_ok=True)
            plain(path)
            require(sha(path.read_bytes()) == row["sha256"], "Output conflict")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        return path
