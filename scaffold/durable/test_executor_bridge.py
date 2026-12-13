"""Controls proving the bridge invokes the LIVE executor's own functions, read-only.

  <python with yaml> test_executor_bridge.py --out evidence/s0-06-builder/executor-bridge-tests-<n>.json

A. progress: new verified progress -> real checkpoint() returns (True, True, False) and writes c<n>.json
B. new route: no progress but a new focus/fingerprint -> (True, False, True)
C. stalled: nothing new since the previous checkpoint -> (False, False, False)  (the executor would park)
D. statefulness: after A the same state, called again, is stalled (the real function updated st['seen'])
E. real code ran: a deliberately malformed state raises inside project_run.py (traceback frame in the owner file)
F. frozen source: sha256 unchanged before/after, owner tree (scripts/, src/hive/) file list+mtime+size unchanged, no
   __pycache__ created there, import audit shows zero writes / spawns / network at import
G. tamper: a one-byte-different copy of project_run.py is REFUSED by the bridge (separate process)
All writes go to an owned temp run dir; the canonical store is never passed.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import executor_bridge as eb  # noqa: E402

OWNER_ROOT = eb.SRC.parents[1]


def tree(paths):
    out = {}
    for base in paths:
        for root, dirs, files in os.walk(base):
            for f in files:
                p = Path(root, f)
                st = p.stat()
                out[str(p)] = (st.st_size, st.st_mtime_ns)
    return out


def fresh_state():
    return {"policy": "adaptive", "invocations": 3, "started_at": 1000.0, "best_passed": ["t01"], "passed_ever": [], "focus": None,
            "exhausted": {}, "tokens_in": 10, "tokens_out": 20, "win": {"foci": [], "fps": []}, "seen": {"passed": 0, "foci": [], "fps": []}}


def main():
    out = {"python": sys.version.split()[0], "platform": sys.platform, "controls": {}}
    owner_before = tree([OWNER_ROOT / "scripts", OWNER_ROOT / "src" / "hive"])
    sha_before = eb.sha(eb.SRC)
    b = eb.load()
    run = Path(tempfile.mkdtemp(prefix="bridge-run-"))
    (run / "best").mkdir()
    (run / "best" / "f.txt").write_bytes(b"artifact")
    want_hash = hashlib.sha256(b"artifact").hexdigest()
    clock = lambda: 1060.0  # noqa: E731
    C = out["controls"]
    code = b.checkpoint.__code__
    C["real_function_objects"] = {"checkpoint_file": code.co_filename, "checkpoint_line": code.co_firstlineno,
                                  "is_owner_source": Path(code.co_filename).resolve() == eb.SRC.resolve() and code.co_firstlineno == 254,
                                  "save_line": b.save.__code__.co_firstlineno}

    st = fresh_state()
    st["passed_ever"] = ["t01"]
    r = b.checkpoint(run, st, ["f.txt"], clock)
    doc = json.loads((run / "checkpoints" / "c3.json").read_text(encoding="utf-8"))
    C["A_progress"] = {"returned": list(r), "ok": r == (True, True, False) and doc["new_progress"] is True and doc["new_route"] is False
                       and doc["best_sha256"] == {"f.txt": want_hash} and doc["elapsed_s"] == 60.0}

    st2 = fresh_state()
    st2["invocations"] = 4
    st2["win"] = {"foci": ["t02"], "fps": ["fp-x"]}
    r = b.checkpoint(run, st2, ["f.txt"], clock)
    doc = json.loads((run / "checkpoints" / "c4.json").read_text(encoding="utf-8"))
    C["B_new_route_no_progress"] = {"returned": list(r), "ok": r == (True, False, True) and doc["new_route"] is True and doc["new_progress"] is False
                                    and doc["foci_since_last"] == ["t02"]}

    st3 = fresh_state()
    st3["invocations"] = 5
    st3["seen"] = {"passed": 0, "foci": ["t02"], "fps": ["fp-x"]}
    st3["win"] = {"foci": ["t02"], "fps": ["fp-x"]}
    r = b.checkpoint(run, st3, ["f.txt"], clock)
    doc = json.loads((run / "checkpoints" / "c5.json").read_text(encoding="utf-8"))
    C["C_stalled"] = {"returned": list(r), "ok": r == (False, False, False) and doc["new_progress"] is False and doc["new_route"] is False}

    st["invocations"] = 6  # state `st` came back from control A with seen updated by the real function
    r = b.checkpoint(run, st, ["f.txt"], clock)
    C["D_real_function_updated_state"] = {"seen_after_A": st["seen"], "returned": list(r), "ok": r == (False, False, False) and st["seen"]["passed"] == 1}

    try:
        b.checkpoint(run, {"invocations": 7}, ["f.txt"], clock)
        C["E_raises_inside_owner_code"] = {"ok": False, "note": "no exception"}
    except KeyError:
        frames = [f.filename for f in traceback.extract_tb(sys.exc_info()[2])]
        C["E_raises_inside_owner_code"] = {"ok": any(Path(f).resolve() == eb.SRC.resolve() for f in frames), "frames": frames[-2:]}

    sp = run / "state-save.json"
    b.save(sp, {"k": 1})
    C["save_is_owner_atomic_writer"] = {"ok": json.loads(sp.read_text(encoding="utf-8")) == {"k": 1} and not Path(str(sp) + ".tmp").exists()}

    owner_after = tree([OWNER_ROOT / "scripts", OWNER_ROOT / "src" / "hive"])
    pyc = [p for p in owner_after if "__pycache__" in p and p not in owner_before]
    C["F_frozen_source_and_no_owner_writes"] = {"sha_before": sha_before, "sha_after": eb.sha(eb.SRC), "frozen": eb.FROZEN_SHA256,
        "owner_files_checked": len(owner_before), "owner_tree_identical": owner_before == owner_after, "new_pycache_files": pyc,
        "import_audit": {k: v for k, v in b.audit.items() if k != "modules_loaded"}, "modules_loaded_at_import": b.audit["modules_loaded"],
        "ok": sha_before == eb.sha(eb.SRC) == eb.FROZEN_SHA256 and owner_before == owner_after and not pyc
              and not any(b.audit[k] for k in ("write_opens", "fs_mutations", "network", "spawns", "ctypes"))}

    tampered = Path(tempfile.mkdtemp(prefix="bridge-tamper-")) / "project_run.py"
    tampered.write_bytes(eb.SRC.read_bytes() + b"\n# one extra line\n")
    p = subprocess.run([sys.executable, "-I", "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import executor_bridge as e; e.load()", str(HERE)],
                       env={**{k: v for k, v in os.environ.items()}, "HIVE_EXECUTOR_SRC": str(tampered)}, capture_output=True, text=True)
    C["G_tampered_source_refused"] = {"ok": p.returncode != 0 and "BridgeRefused" in p.stderr and "changed" in p.stderr, "stderr_tail": p.stderr.strip().splitlines()[-1][:200]}
    # H: side effects at import are blocked BEFORE they happen (fake owner modules, owned sentinel paths)
    def run_load(src, frozen, manifest, extra_env=None):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import executor_bridge as e; from pathlib import Path\n"
                "m = None if sys.argv[4] == '-' else Path(sys.argv[4])\n"
                "b = e.load(src=Path(sys.argv[2]), frozen_sha=sys.argv[3], manifest_path=m); print('LOADED')")
        return subprocess.run([sys.executable, "-I", "-B", "-c", code, str(HERE), str(src), frozen, str(manifest or "-")],
                              env={**os.environ, **(extra_env or {})}, capture_output=True, text=True)

    prelude = ("import os, sys, subprocess, socket\nS = os.environ['FAKE_SENTINEL']\n"
               "def checkpoint(*a): pass\ndef save(*a): pass\ndef pid_alive(p): return False\n")
    fakes = {"write_file": "open(S, 'w').write('x')\n", "mkdir": "os.mkdir(S)\n",
             "spawn_child": "subprocess.run([sys.executable, '-c', 'open(' + repr(S) + ', \"w\").write(\"c\")'])\n",
             "network_connect": "socket.create_connection(('127.0.0.1', 9), timeout=1)\n",
             "write_inside_except_Exception": "try:\n    open(S, 'w').write('x')\nexcept Exception:\n    pass\n",
             "write_inside_except_BaseException": "try:\n    open(S, 'w').write('x')\nexcept BaseException:\n    pass\n"}
    H = {}
    base = Path(tempfile.mkdtemp(prefix="bridge-fake-"))
    for name, body in list(fakes.items()) + [("harmless_positive_control", "x = 1\n")]:
        d = base / name
        (d / "scripts").mkdir(parents=True)
        fake = d / "scripts" / "project_run.py"
        fake.write_text(prelude + body, encoding="utf-8")
        sentinel = d / "SENTINEL"
        r = run_load(fake, eb.sha(fake), None, {"FAKE_SENTINEL": str(sentinel)})
        if name == "harmless_positive_control":
            H[name] = {"ok": r.returncode == 0 and "LOADED" in r.stdout and not sentinel.exists()}
        else:
            H[name] = {"ok": r.returncode != 0 and "BridgeRefused" in r.stderr and not sentinel.exists(),
                       "sentinel_exists": sentinel.exists(), "stderr_tail": r.stderr.strip().splitlines()[-1][:160] if r.stderr.strip() else ""}
    C["H_import_side_effects_blocked_before_effect"] = {"cases": H, "ok": all(v["ok"] for v in H.values())}

    # I: a tampered TRANSITIVE dependency is refused before anything executes; the untampered copy loads
    import shutil
    mani = json.loads(eb.MANIFEST.read_text(encoding="utf-8"))
    tmproot = Path(tempfile.mkdtemp(prefix="bridge-dep-"))
    shutil.copytree(OWNER_ROOT / "src" / "hive", tmproot / "src" / "hive", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))  # incl. packaged data files
    shutil.copytree(OWNER_ROOT / "configs", tmproot / "configs")  # source-layout config data the owner modules read at import
    shutil.copyfile(OWNER_ROOT / "pyproject.toml", tmproot / "pyproject.toml")
    (tmproot / "scripts").mkdir()
    shutil.copyfile(OWNER_ROOT / "scripts" / "project_run.py", tmproot / "scripts" / "project_run.py")
    entry = tmproot / "scripts" / "project_run.py"
    ok_load = run_load(entry, eb.FROZEN_SHA256, eb.MANIFEST)
    dep = tmproot / "src" / "hive" / "bounded.py"
    sentinel = tmproot / "DEP_SENTINEL"
    dep.write_bytes(dep.read_bytes() + ("\nopen(" + repr(str(sentinel)) + ", 'w').write('x')\n").encode())
    bad_load = run_load(entry, eb.FROZEN_SHA256, eb.MANIFEST)
    C["I_transitive_dependency_pinned"] = {"untampered_copy_loads": ok_load.returncode == 0 and "LOADED" in ok_load.stdout,
        "tampered_dependency_refused": bad_load.returncode != 0 and "import closure differs" in bad_load.stderr,
        "dependency_code_never_ran": not sentinel.exists(), "manifest_files": len(mani["files"]),
        "ok": ok_load.returncode == 0 and bad_load.returncode != 0 and "import closure differs" in bad_load.stderr and not sentinel.exists()}
    C["I_runtime_loaded_owner_modules_hashed"] = {"count": len(b.info["owner_modules_loaded_with_sha256"]), "all_in_manifest": all(
        mani["files"].get(k) == v for k, v in b.info["owner_modules_loaded_with_sha256"].items()), "ok": all(
        mani["files"].get(k) == v for k, v in b.info["owner_modules_loaded_with_sha256"].items())}
    out["overall"] = "PASS" if all(c.get("ok") or c.get("is_owner_source") for c in C.values()) and C["real_function_objects"]["is_owner_source"] else "FAIL"
    out["source_sha256"] = {"executor_bridge.py": eb.sha(HERE / "executor_bridge.py"), "test_executor_bridge.py": eb.sha(HERE / "test_executor_bridge.py")}
    if "--out" in sys.argv:
        with open(sys.argv[sys.argv.index("--out") + 1], "x", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
    print(json.dumps({k: (v if k != "controls" else {c: (d.get("ok", d.get("is_owner_source"))) for c, d in v.items()}) for k, v in out.items()}, indent=1))
    return 0 if out["overall"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
