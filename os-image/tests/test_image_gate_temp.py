"""Offline tests for os-image/scripts/image_gates.sh. Runs the real script in a disposable fixture with fake tools only.
Usage: python -IB os-image/tests/test_image_gate_temp.py [test] [contract] [security]   (no argument = all groups)"""
import hashlib, os, re, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve()
SCRIPT = HERE.parents[1] / "scripts" / "image_gates.sh"
PACKET = HERE.parents[2] / "ledger" / "overseer" / "packets" / "REC-06-TEMP" / "a3"   # fixtures live only here
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
GIT_BASH_SHA = "a80d0cc4ed45f99c6073e8504bcdd9935c553afd9460627cbbb4bec103e7ef60"
WIN = os.name == "nt"

FAKES = {
"syft": r'''#!/usr/bin/env bash
echo "syft $1 TMPDIR=$TMPDIR" >> "$FAKE_LOG"
[ -d "$TMPDIR" ] || exit 97
[ -z "${FAKE_SLEEP:-}" ] || sleep "$FAKE_SLEEP"
case "$1" in containers-storage:*) [ -z "${FAKE_SYFT_OS_RC:-}" ] || exit "$FAKE_SYFT_OS_RC";;
 *litellm*) [ -z "${FAKE_SYFT_LITE_RC:-}" ] || exit "$FAKE_SYFT_LITE_RC";; esac
echo "{\"sbom\":\"$1\"}"
''',
"python3": r'''#!/usr/bin/env bash
[ "$1" = -I ] && shift
if [ "$1" = -c ]; then case "$2" in *llama_swap_cpu*) echo reg.example/llama@sha256:bb;; *) echo reg.example/litellm@sha256:aa;; esac; exit 0; fi
script="$1"; shift
while [ $# -gt 0 ]; do case "$1" in --sbom) pair="$2";; --out) out="$2";; --tar) tar="$2";; esac; shift; done
case "$script" in
 *license_gate.py) n="${pair%%=*}"; f="${pair#*=}"; echo "gate $n sbom=$f" >> "$FAKE_LOG"
   [ -s "$f" ] || exit 98
   v="FAKE_LG_${n//-/_}"; rc="${!v:-0}"; [ -n "${FAKE_LG_NOOUT:-}" ] || echo "{\"gate\":\"$n\"}" > "$out"; exit "$rc";;
 *secret_scan.py) echo "scan tar=$tar bytes=$(wc -c < "$tar")" >> "$FAKE_LOG"
   [ -s "$tar" ] || exit 98
   [ -n "${FAKE_SS_NOOUT:-}" ] || echo '{"scan":1}' > "$out"; exit "${FAKE_SS:-0}";;
esac; exit 99
''',
"podman": r'''#!/usr/bin/env bash
CID=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
echo "podman $1 $2" >> "$FAKE_LOG"
case "$1" in
 create)
   if [ -n "${FAKE_CREATE_RC:-}" ]; then echo "${FAKE_CREATE_STDOUT:-}"; exit "$FAKE_CREATE_RC"; fi
   printf '%s\n' "${FAKE_CREATE_STDOUT-$CID}";;
 export) [ -z "${FAKE_EXPORT_KILL:-}" ] || kill -TERM "$PPID"; [ -n "${FAKE_EXPORT_EMPTY:-}" ] && exit 0; printf 'TAR'; exit "${FAKE_EXPORT_RC:-0}";;
 rm) exit "${FAKE_RM_RC:-0}";;
esac
''',
}
PREC = '  if [ "$r" = 1 ]; then lg=1; elif [ "$r" != 0 ] && [ "$lg" != 1 ]; then lg=2; fi'
FILES = ["sbom-os-{r}.json", "sbom-litellm.json", "sbom-llama-swap.json", "license-gate-os-{r}.json",
         "license-gate-litellm-{r}.json", "license-gate-llama-swap-{r}.json", "secret-scan-image-{r}.json"]


def bash():
    if WIN:
        assert hashlib.sha256(GIT_BASH.read_bytes()).hexdigest() == GIT_BASH_SHA, "unexpected Git Bash"
        return str(GIT_BASH)
    return shutil.which("bash") or "/bin/bash"


def write_executable(path, data):
    """Create a fresh fixture file. Mounted Windows files can be executable but deny chmod."""
    with path.open("xb") as stream:
        stream.write(data)
        if not WIN and not os.access(path, os.X_OK):
            os.fchmod(stream.fileno(), 0o755)
    if not WIN and not os.access(path, os.X_OK):
        raise AssertionError(f"fixture not executable: {path}")


class Fx:
    def __init__(self):
        self.td = tempfile.TemporaryDirectory(dir=PACKET, prefix="tmp-fx-")
        self.root = Path(self.td.name).resolve()
        osd = self.root / "os-image"; (osd / "scripts").mkdir(parents=True); (osd / "pins").mkdir()
        self.script = osd / "scripts" / "image_gates.sh"
        write_executable(self.script, SCRIPT.read_bytes())
        (osd / "pins" / "os-pins.yaml").write_text("{}\n")
        self.fake = self.root / "fakebin"; self.fake.mkdir()
        for k, v in FAKES.items():
            write_executable(self.fake / k, v.encode())
        self.ev = self.root / "evidence"; self.log = self.root / "events.log"
        self.caller_tmp = self.root / "caller-tmp"; self.caller_tmp.mkdir()
        (self.caller_tmp / "keep.txt").write_text("caller")
        self.log.write_text("")

    def env(self, **kw):
        sysp = "C:/Program Files/Git/usr/bin" if WIN else "/usr/bin:/bin"
        e = {"PATH": f"{self.fake.as_posix()}{';' if WIN else ':'}{sysp}", "FAKE_LOG": self.log.as_posix(),
             "EVIDENCE_DIR": self.ev.as_posix(), "TMPDIR": self.caller_tmp.as_posix(), "HOME": self.root.as_posix()}
        if WIN: e.update(SYSTEMROOT=os.environ.get("SYSTEMROOT", "C:/Windows"), TEMP=self.caller_tmp.as_posix(), TMP=self.caller_tmp.as_posix())
        e.update(kw); return e

    def check(self, env):
        """Fail explicitly unless syft, python3 and podman all resolve to the synthetic fakes (never a host tool) and the copy is runnable."""
        if self.script.is_symlink() or any((self.fake / name).is_symlink() for name in FAKES):
            raise AssertionError("symlink in executable fixture")
        r = subprocess.run([bash(), "--noprofile", "--norc", "-c", 'for t in syft python3 podman; do p=$(command -v "$t") && [ "$p" -ef "$1/$t" ] && [ -x "$p" ] || { echo "misrouted $t: ${p:-none}" >&2; exit 1; }; done',
                            "_", self.fake.as_posix()], cwd=self.root, env=env, capture_output=True, text=True)
        if r.returncode: raise AssertionError(f"fake tool resolution failed: {r.stderr.strip()}")
        if not WIN and not os.access(self.script, os.X_OK): raise AssertionError("candidate script not executable")

    def raw(self, env, *args, cmd=None):
        """Run bash (script + args, or -c cmd with the script as $0) after the resolution check."""
        self.check(env)
        argv = [bash(), "--noprofile", "--norc"] + (["-c", cmd, self.script.as_posix()] if cmd else [self.script.as_posix(), *args])
        return subprocess.run(argv, cwd=self.root, env=env, capture_output=True, text=True, timeout=120)

    def popen(self, rel, **kw):
        env = self.env(**kw); self.check(env)
        return subprocess.Popen([bash(), "--noprofile", "--norc", self.script.as_posix(), rel], cwd=self.root,
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def run(self, rel, **kw):
        p = self.popen(rel, **kw); o, e = p.communicate(timeout=120); return p.returncode, o, e

    def events(self): return self.log.read_text().splitlines()
    def listing(self): return sorted(str(p.relative_to(self.ev)) for p in self.ev.rglob("*")) if self.ev.exists() else []
    def reports(self): return sorted(p for p in self.ev.glob("gate-*") if p.is_dir())


def ok(cond, msg):
    if not cond: raise AssertionError(msg)


def clean(fx, extra=()):
    ok(not [n for n in fx.listing() if ".scratch-" in n], f"scratch left: {fx.listing()}")
    ok((fx.caller_tmp / "keep.txt").read_text() == "caller" and len(list(fx.caller_tmp.iterdir())) == 1, "caller tmp touched")


def with_fx(fn):
    def w():
        fx = Fx()
        try: fn(fx)
        finally: fx.td.cleanup()
    w.__name__ = fn.__name__; return w


# ---- contract
@with_fx
def contract_success_and_reports(fx):
    rc, out, err = fx.run("v1")
    ok(rc == 0 and out == "license_gate_rc=0 secret_scan_rc=0\n", (rc, out, err))
    (d,) = fx.reports()
    ok(sorted(p.name for p in d.iterdir()) == sorted(f.format(r="v1") for f in FILES), list(d.iterdir()))
    ok(str(d.as_posix()) in err.replace("\\", "/"), err)
    ok(sum(e.startswith("gate ") for e in fx.events()) == 3, fx.events())
    ok(not any(".tar" in n for n in fx.listing()), "export tar left behind"); clean(fx)

def contract_precedence_line():
    ok(PREC in SCRIPT.read_text().split("\n"), "exact precedence line missing")

@with_fx
def contract_precedence_matrix(fx):
    cases = [({"FAKE_LG_os": "1", "FAKE_LG_litellm": "2"}, 1), ({"FAKE_LG_os": "2", "FAKE_LG_litellm": "1"}, 1),
             ({"FAKE_LG_llama_swap": "1", "FAKE_LG_os": "2"}, 1), ({"FAKE_LG_os": "2"}, 2), ({"FAKE_LG_llama_swap": "2"}, 2),
             ({"FAKE_LG_litellm": "7"}, 2), ({"FAKE_LG_os": "1", "FAKE_SS": "1"}, 1), ({"FAKE_LG_os": "2", "FAKE_SS": "1"}, 1),
             ({"FAKE_SS": "1"}, 1), ({"FAKE_SS": "9"}, 1), ({"FAKE_LG_NOOUT": "1"}, 2), ({"FAKE_SS_NOOUT": "1"}, 1)]
    for i, (kw, want) in enumerate(cases):
        before = len(fx.events())
        rc, out, _ = fx.run(f"p{i}", **kw)
        ok(rc == want, (kw, rc, want, out))
        ok(sum(e.startswith("gate ") for e in fx.events()[before:]) == 3, ("all three gates must run", kw))
        ok(re.fullmatch(r"license_gate_rc=\d secret_scan_rc=\d\n", out), out)
    clean(fx)

@with_fx
def contract_repeat_same_release(fx):
    seen = []
    for _ in range(2):
        rc, out, err = fx.run("v1"); ok(rc == 0, (rc, err)); seen.append(out)
    ok(len(fx.reports()) == 2, fx.listing())
    first, second = fx.reports()
    ok(sorted(p.name for p in first.iterdir()) == sorted(p.name for p in second.iterdir()), "same basenames")
    ok(seen[0] == seen[1] == "license_gate_rc=0 secret_scan_rc=0\n", seen); clean(fx)

@with_fx
def contract_parallel_same_release(fx):
    ps = [fx.popen("v1", FAKE_SLEEP="1") for _ in range(3)] + [fx.popen("v2", FAKE_SLEEP="1")]
    res = [(p.communicate(timeout=120), p.returncode) for p in ps]
    ok(all(rc == 0 for _, rc in res), res)
    ok(len(fx.reports()) == 4, fx.listing())
    tmps = [e.split("TMPDIR=")[1] for e in fx.events() if e.startswith("syft containers")]
    ok(len(set(tmps)) == 4 and all("/.scratch-" in t for t in tmps), tmps); clean(fx)


# ---- security
@with_fx
def security_sentinels_survive(fx):
    ev = fx.ev; (ev / "tmp").mkdir(parents=True)
    sent = {ev / "tmp" / "s.txt": "t", ev / "fs-v1.tar": "old tar", ev / "sbom-litellm.json": "old", ev / "license-gate-os-v1.json": "old gate",
            ev / "secret-scan-image-v1.json": "old scan", ev / "keep.txt": "k"}
    for p, v in sent.items(): p.write_text(v)
    outside = fx.root / "outside.txt"; outside.write_text("outside"); link = ev / "sbom-os-v1.json"
    try: os.symlink(outside, link)
    except OSError: link = None
    for kw in ({}, {"FAKE_EXPORT_RC": "5"}, {"FAKE_SYFT_OS_RC": "6"}, {"FAKE_SS": "1"}):
        fx.run("v1", **kw)
    for p, v in sent.items(): ok(p.read_text() == v, f"sentinel changed: {p}")
    ok(outside.read_text() == "outside" and (link is None or link.is_symlink()), "symlink target touched")
    ok([e for e in fx.events() if "TMPDIR=" in e and (ev / "tmp").as_posix() in e] == [], "shared tmp used"); clean(fx)

@with_fx
def security_malformed_release_ids(fx):
    bad = ["", "..", "../x", "a/b", "a\\b", ".hid", "-rf", "a b", "a;b", "$(touch pwn)", "`x`", "a..b", "x" * 65, "é"]
    for b in bad:
        rc, _, err = fx.run(b)
        ok(rc == (1 if b == "" else 64) and ("release id" in err), f"{b!r}: wrong rejection {rc} {err!r}")   # the validator itself, not a launch failure
    # Windows argv would split a newline, so hand the id over through bash itself
    r = fx.raw(fx.env(), cmd=f'{shlex.quote(bash())} --noprofile --norc "$0" "$(printf "a\\nb")"')
    ok(r.returncode == 64 and "unsafe release id" in r.stderr, ("newline id not rejected by validator", r.returncode, r.stderr))
    ok(not fx.ev.exists() and fx.events() == [] and not (fx.root / "pwn").exists(), "effects before validation")
    rc, _, _ = fx.run("v1.2-rc_3"); ok(rc == 0, "valid id refused")

@with_fx
def security_unset_evidence_dir(fx):
    e = fx.env(); e.pop("EVIDENCE_DIR")
    r = fx.raw(e, "v1")
    ok(r.returncode != 0 and fx.events() == [] and not list(fx.root.glob("gate-*")), r)

@with_fx
def security_never_publishes(fx):
    fx.run("v1")
    ok(not any(re.search(r"(push|sign|curl|git)", e) for e in fx.events()), fx.events())


# ---- injected failures
@with_fx
def test_tool_failures_preserve_code_and_clean(fx):
    (fx.ev).mkdir(); (fx.ev / "keep.txt").write_text("k")
    cases = [({"FAKE_SYFT_OS_RC": "5"}, 5, False), ({"FAKE_SYFT_LITE_RC": "6"}, 6, False), ({"FAKE_CREATE_RC": "7"}, 7, False),
             ({"FAKE_EXPORT_RC": "8"}, 8, True), ({"FAKE_EXPORT_EMPTY": "1"}, 1, True)]
    for kw, want, container in cases:
        fx.log.write_text("")
        rc, out, err = fx.run("v1", **kw)
        ok(rc == want, (kw, rc, err)); ok("license_gate_rc" not in out, ("no success line", kw, out))
        ev = fx.events()
        ok(any(e.startswith("podman rm") for e in ev) == container, (kw, ev))
        ok(not any(e.startswith("scan ") for e in ev), ("no secret scan without export", kw))
        ok(fx.listing() == ["keep.txt"], (kw, fx.listing()))   # partial reports and scratch removed, nothing else touched
    clean(fx)

@with_fx
def test_container_removed_exactly_once_on_success(fx):
    fx.run("v1"); ev = fx.events()
    ok([sum(e.startswith("podman " + v) for e in ev) for v in ("create", "export", "rm")] == [1, 1, 1], ev)
    ok(sum(e.startswith("scan tar=") and e.endswith("bytes=3") for e in ev) == 1, ev)


ID = "0123456789abcdef" * 4

@with_fx
def test_failed_create_stdout_never_owned(fx):
    for out in ("foreign-id", ID, "--all"):
        fx.log.write_text("")
        rc, o, err = fx.run("v1", FAKE_CREATE_RC="71", FAKE_CREATE_STDOUT=out)
        ev = fx.events()
        ok(rc == 71 and "license_gate_rc" not in o, (out, rc, err))
        ok(not any(e.startswith("podman rm") or e.startswith("podman export") for e in ev), ("removed or exported after failed create", out, ev))
    ok(fx.listing() == [], fx.listing()); clean(fx)

@with_fx
def test_malformed_success_id_refused(fx):
    bad = ["", "foreign-id", "--all", ID[:63], ID + "0", ID.upper(), "g" * 64, ID + "\n" + ID, ID + "\nfoo", "x\n" + ID, ID[:32] + " " + ID[32:]]
    for out in bad:
        fx.log.write_text("")
        rc, o, err = fx.run("v1", FAKE_CREATE_STDOUT=out)
        ev = fx.events()
        ok(rc == 1 and "malformed container id" in err and "license_gate_rc" not in o, (out, rc, err))
        ok(not any(e.startswith(("podman rm", "podman export", "scan ")) for e in ev), (out, ev))
    ok(fx.listing() == [], fx.listing()); clean(fx)

@with_fx
def test_persistent_removal_error_fails_closed(fx):
    for kw, want in (({"FAKE_RM_RC": "9"}, 9), ({"FAKE_RM_RC": "9", "FAKE_EXPORT_RC": "8"}, 8)):   # export error keeps its own code
        fx.log.write_text("")
        rc, o, err = fx.run("v1", **kw)
        rms = [e for e in fx.events() if e.startswith("podman rm")]
        ok(rc == want and "license_gate_rc" not in o and "not removed" in err, (kw, rc, o, err))
        ok(len(rms) == (2 if "FAKE_EXPORT_RC" not in kw else 1) and all(e == f"podman rm {ID}" for e in rms), (kw, rms))   # bounded retry, exact id
        ok(fx.listing() == [], ("partial reports or scratch left", fx.listing()))
    clean(fx)

@with_fx
def test_interrupt_cleans_owned_only(fx):
    fx.ev.mkdir(); (fx.ev / "keep.txt").write_text("k")
    rc, o, err = fx.run("v1", FAKE_EXPORT_KILL="1")
    ev = fx.events()
    ok(rc == 143 and "license_gate_rc" not in o, (rc, err))
    ok([e for e in ev if e.startswith("podman rm")] == [f"podman rm {ID}"] and fx.listing() == ["keep.txt"], (ev, fx.listing())); clean(fx)

def security_misrouting_detected():
    fx = Fx()
    try:
        e = fx.env(); e["PATH"] = "C:/Program Files/Git/usr/bin" if WIN else "/usr/bin:/bin"   # fakes off the path
        try: fx.check(e)
        except AssertionError as ex: ok("fake tool resolution failed" in str(ex), ex)
        else: raise AssertionError("misrouting not detected")
        ok(fx.events() == [] and not fx.ev.exists(), "script launched despite misrouting")
    finally: fx.td.cleanup()

GROUPS = {"test": [test_tool_failures_preserve_code_and_clean, test_container_removed_exactly_once_on_success, test_failed_create_stdout_never_owned,
                   test_malformed_success_id_refused, test_persistent_removal_error_fails_closed, test_interrupt_cleans_owned_only],
          "contract": [contract_success_and_reports, contract_precedence_line, contract_precedence_matrix,
                       contract_repeat_same_release, contract_parallel_same_release],
          "security": [security_sentinels_survive, security_malformed_release_ids, security_unset_evidence_dir, security_never_publishes, security_misrouting_detected]}

if __name__ == "__main__":
    PACKET.mkdir(parents=True, exist_ok=True)
    want = [a.strip(",") for a in sys.argv[1:]] or list(GROUPS)
    bad = [w for w in want if w not in GROUPS]
    if bad: sys.exit(f"unknown group {bad}")
    failed = 0
    for g in want:
        for t in GROUPS[g]:
            t0 = time.time()
            try: t(); print(f"PASS {g}/{t.__name__} {time.time() - t0:.1f}s")
            except Exception as ex:
                failed += 1; print(f"FAIL {g}/{t.__name__}: {type(ex).__name__}: {ex}")
    print(f"{'FAILED' if failed else 'OK'}: {failed} failure(s)"); sys.exit(1 if failed else 0)
