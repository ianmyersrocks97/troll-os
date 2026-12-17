"""WO-06. Two closed, private media capabilities, no arbitrary executable, source or output arguments."""
from dataclasses import asdict, dataclass
from pathlib import Path
import hashlib
import json
import msvcrt
import os
import re
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scaffold.creative.build import BLENDER, TOOLS, approved, require, run, sha
from scaffold.hive_root import HIVE_SRC  # noqa: E402

FIXTURE = ROOT / "artifacts/notes-film-yg1u6gfk"
STORE = HIVE_SRC
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SCRIPT = HERE/"inspect_scene.py"


@dataclass(frozen=True)
class Contract:
    seat: str
    program: str
    source: str
    pin: str
    output: str
    check: str
    version: int = 1
    rights: str = "read fixed synthetic input, create one private review artifact"


OPS = {
    "calendar": Contract("Daedalus", "Blender", "deadline.blend",
                         "8944a8fcc44da0fb90e906d14cec5463d47fb3ad1ea43b55e20df2389bae69d3",
                         "review.blend", "reopen in a second offline factory process at frame 106"),
    "poster": Contract("Poseidon", "FFmpeg", "notes.mp4",
                       "685f5ca26b7a3943586123300675e614ff3df9f60244ab3d433fbea9fe862e15",
                       "review.ppm", "decode 1600x900 P6 and compare pinned RGB digest"),
}


def pinned_store():
    for rel, pin in (("hive/__init__.py","d03e4251573bc42eb86852ce4557029ebbb552f8d079f554545710ccb1e32e38"),
                     ("hive/storage.py","011dfd092f0f34ccd7c0385a8ba7a10b78206b47c477150cef52bea5a8b22e92")):
        path = STORE/rel
        require(path.resolve() == path and sha(path) == pin, "Store pin drift")
    sys.path.insert(0,str(STORE))
    from hive.storage import Store
    return Store


def private_home(token, create=False):
    require(sys.flags.isolated and not sys.flags.optimize and sys.dont_write_bytecode
            and Path(sys.executable) == PYTHON and Path.cwd() == ROOT and approved(), "wrong launch or STOP")
    require(re.fullmatch("[0-9a-f]{32}",token), "private trial only")
    home = ROOT/"runtime"/("media-"+token)
    require(home.resolve() == home, "indirect profile")
    if create:
        from importlib.util import spec_from_file_location, module_from_spec
        helper = ROOT/"scaffold/runner/test_paired_trial.py"
        require(sha(helper) == "682c78a5f038ead338c175c2bab222dfc6169c494c7f5bee01fc9deff4201786", "ACL helper")
        spec = spec_from_file_location("media_home",helper)
        mod = module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not home.parent.exists():
            mod.create_home(home.parent)
        mod.create_home(home)
    guard = """
    $ErrorActionPreference='Stop'
    $owner=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    foreach($path in '..','.') {
      $acl=Get-Acl -LiteralPath $path
      if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $owner -or
          $acl.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access) -cne
          'D:P(A;OICI;FA;;;CO)(A;;FA;;;OW)'){exit 2}
    }"""
    subprocess.run([r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                    "-NoProfile","-NonInteractive","-Command",guard],cwd=home,timeout=10,check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    for path in home.rglob("*"):
        require(path.resolve() == path and not path.lstat().st_file_attributes & 1024
                and (path.is_dir() or path.stat().st_nlink == 1), "indirect entry")
    return home


def blender(folder, scene, verb, guard=None):
    return run(folder, BLENDER,"--background","--factory-startup","--disable-autoexec","--offline-mode",
               folder/scene,"-t","2","--python-exit-code","3","--python",SCRIPT,"--",verb,timeout=45,guard=guard)


def verify(folder, op, guard=None):
    out = folder/op.output
    require(out.resolve() == out and out.is_file() and out.stat().st_nlink == 1
            and 0 < out.stat().st_size < 8 << 20, "missing or unsafe output")
    before = sha(out)
    if op == OPS["calendar"]:
        require("W28-REOPEN-OK" in blender(folder,op.output,"verify",guard), "Blender reopen failed")
    else:
        magic, dimensions, depth, pixels = out.read_bytes().split(b"\n",3)
        require((magic,dimensions,depth) == (b"P6",b"1600 900",b"255") and len(pixels) == 4320000
                and hashlib.sha256(pixels).hexdigest() ==
                "095b4ffcc94f2a6201b7c4ae89d2fcb28dfb3ad834538afb06ad4d2bc3416cef", "poster mismatch")
    require(sha(out) == before,"checker changed artifact")
    return before


class Withdrawn(PermissionError):
    """The active worker can no longer publish this job."""


def withdraw(store, job, seat, lease):
    """Trusted host only. Use a second pinned Store on the same private profile."""
    require(re.fullmatch("[0-9a-f]{64}", job) and re.fullmatch("[0-9a-f]{32}", lease),
            "invalid job or lease")
    key = "media/" + job
    row = store.get(key)
    require(row and row["effect"] == job and row["spec"]["grant"] == seat
            and job == hashlib.sha256(json.dumps(row["spec"],sort_keys=True).encode()).hexdigest(),
            "wrong target")
    if row["state"] == "revoked" and row.get("withdrawn_lease") == lease:
        return row
    require(row["state"] == "running" and row["lease"] == lease, "stale lease")
    # Hold the same writer lock as acceptance. Signal before writing the
    # full HIVE event, whose durable flush can exceed a short media operation.
    store.db.execute("BEGIN IMMEDIATE")
    try:
        latest = store.get(key)
        if latest["state"] == "revoked" and latest.get("withdrawn_lease") == lease:
            store.db.execute("ROLLBACK")
            return latest
        require(latest == row, "stale lease")
        marker = store.root / job / ("withdraw-" + lease)
        if not os.path.lexists(marker):
            with marker.open("xb") as flag:
                flag.write(b"revoked")
                flag.flush()
                os.fsync(flag.fileno())
        result = store.commit_in_txn(key, job_id=job, event_id=job+".revoked",
            event_type="creative.revoked", fence_of=lambda r:r,
            fence=dict(state="running",lease=lease,event_cursor=row["event_cursor"]),
            mutate=lambda r:r.update(state="revoked", lease=None, withdrawn_lease=lease, utc=time.time()))
        store.db.execute("COMMIT")
    except BaseException:
        store.db.execute("ROLLBACK")
        raise
    return result["record"]


class Trial:
    """One coordinator per private profile. The HIVE record is authoritative after process death."""
    def __init__(self,home):
        self.home = home
        self.lock = (home/"owner.lock").open("a+b")
        self.lock.seek(0)
        msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
        self.store = pinned_store()(home)

    def close(self):
        self.store.close()
        self.lock.close()

    def get(self, job):
        view = self.store.project_job(job)
        require(not view["gaps"] and view["record"] == self.store.get("media/"+job), "record drift")
        return view["record"]

    def change(self, job, state, *, expected=None, **fields):
        require(approved() and not (self.home/"STOP").exists(), "STOP")
        db = self.store.db
        db.execute("BEGIN IMMEDIATE")
        try:
            old = self.store.get("media/"+job)
            if expected is not None:
                if old != expected or os.path.lexists(self.home/job/("withdraw-"+expected["lease"])):
                    raise Withdrawn("stale media lease")
            require((old is None and state == "queued") or
                    (old and old["state"] == "queued" and state in ("running","revoked","cancelled")) or
                    (old and old["state"] == "running" and state == "checked" and expected is not None),
                    "invalid transition")
            fence = {"state":old["state"],"event_cursor":old["event_cursor"]} if old else None
            result = self.store.commit_in_txn("media/"+job,job_id=job,create=old is None,
                fence=fence,fence_of=lambda r:r,event_id=job+"."+state,event_type="creative."+state,
                mutate=lambda row:row.update(state=state,utc=time.time(),**fields))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        return result["record"]

    def submit(self, capability, seat, trial):
        require(capability in OPS and trial in ("cancel","revoke","recover"),"undeclared capability")
        op = OPS[capability]
        require(seat == op.seat,"seat denied")
        binary = BLENDER if capability == "calendar" else "ffmpeg"
        binding = dict(contract=asdict(op), provider=TOOLS[binary], capability=capability,
                       grant=seat, trial=trial, script=sha(SCRIPT), adapter=sha(Path(__file__)), runner=sha(HERE/"build.py"))
        job = hashlib.sha256(json.dumps(binding,sort_keys=True).encode()).hexdigest()
        if not self.store.get("media/"+job):
            self.change(job,"queued",spec=binding,effect=job,lease=None,dispatches=0)
        return job

    def stop(self,job,revoke):
        require(self.get(job)["state"] == "queued","not queued")
        self.change(job,"revoked" if revoke else "cancelled",lease=None)

    def dispatch(self,job,seat,*,crash=False):
        require(re.fullmatch("[0-9a-f]{64}",job) and approved() and not (self.home/"STOP").exists(), "STOP or job")
        row = self.get(job)
        binding = row["spec"]
        op = OPS[binding["capability"]]
        require(row["state"] in ("queued","running","checked") and seat == op.seat == binding["grant"],
                "dispatch denied")
        require(job == row["effect"] == hashlib.sha256(json.dumps(binding,sort_keys=True).encode()).hexdigest()
                and binding["contract"] == asdict(op) and binding["script"] == sha(SCRIPT)
                and binding["adapter"] == sha(Path(__file__)) and binding["runner"] == sha(HERE/"build.py"), "binding drift")
        folder = self.home/job
        if row["state"] == "checked":
            require(sha(folder/op.output) == row["artifact"],"artifact drift")
            return row
        source = folder/("source"+Path(op.source).suffix)
        try:
            return self._execute(job, row, op, folder, source, crash)
        except Withdrawn:
            # Only the coordinator can discard its generated private staging file.
            # A terminal withdrawal remains authoritative even after a worker crash.
            staged = folder / op.output
            latest = self.store.get("media/"+job)
            signalled = latest["lease"] and os.path.lexists(folder/("withdraw-"+latest["lease"]))
            if (latest["state"] == "revoked" or signalled) and staged.is_file():
                require(staged.resolve() == staged and staged.stat().st_nlink == 1, "indirect staging")
                staged.unlink()
            raise

    def _execute(self, job, row, op, folder, source, crash):
        active = row

        def guard():
            if (not approved() or os.path.lexists(self.home/"STOP")
                    or os.path.lexists(folder/("withdraw-"+active["lease"]))
                    or self.store.get("media/"+job) != active):
                raise Withdrawn("media lease no longer active")

        binding = row["spec"]
        if row["state"] == "queued":
            original = FIXTURE/op.source
            require(original.resolve() == original and original.stat().st_size < 8 << 20
                    and sha(original) == op.pin, "fixture changed")
            folder.mkdir(exist_ok=True)
            if not source.exists():
                with source.open("xb") as out:
                    out.write(original.read_bytes())
            require(sha(source) == op.pin and not (folder/op.output).exists(),"staging conflict")
            tool = BLENDER if op == OPS["calendar"] else "ffmpeg"
            version = run(folder,tool,"--version" if tool == BLENDER else "-version",timeout=15).splitlines()[0]
            require(approved() and binding["provider"] == TOOLS[tool], "pin drift")
            active = self.change(job,"running",lease=uuid.uuid4().hex,dispatches=1,probe=version)
            if tool == BLENDER:
                blender(folder,source.name,"save",guard)
            else:
                run(folder,"ffmpeg","-v","error","-nostdin","-n","-protocol_whitelist","file",
                    "-f","mov","-i",source,"-ss","1","-frames:v","1","-an","-pix_fmt","rgb24",
                    "-c:v","ppm","-f","image2","-update","1",folder/op.output,timeout=30,guard=guard)
            if crash:
                os._exit(83)
        # Never redispatch an uncertain effect. Reconcile existing bytes or require human review.
        require(sha(source) == op.pin,"source drift")
        guard()
        artifact = verify(folder,op,guard)
        guard()
        return self.change(job,"checked",expected=active,lease=None,artifact=artifact,origin="OBS",checkpoint="checked",
                           reconciled=row["state"]=="running",checker=op.check)
