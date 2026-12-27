#!/usr/bin/python3
"""Focus 6 three-boot proof, run inside the booted image (test images only; installed under
/usr/libexec/hexgenie/test/). The boot is identified from facts, never from a host argument:

  slot A, no boot1 record          -> boot 1: full product proof + RAUC refuse/install
  slot B (via healthcheck fail hook) -> boot 2: records the refused mark-good and grubenv
  slot A, boot1 record present     -> boot 3: fallback proof + state canary

Prints one 'HX_FOCUS6_BOOT<n>:<json>' line on /dev/ttyS0, then powers off (except the boot-2 hook,
where the healthcheck itself reboots).
"""
import hashlib
import json
import os
import pwd
import subprocess
import sys
import time

REC = "/var/lib/hexgenie/focus6-proof"
TEST = "/usr/libexec/hexgenie/test"
SWAYSOCK = "/run/hexgenie/sway-ipc.sock"
ART = "/run/hx-artifacts"  # / is read-only


def sh(argv, timeout=180, env=None, max_out=4000):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
        return {"rc": r.returncode, "out": (r.stdout[-max_out:] if max_out else r.stdout), "err": r.stderr[-2000:]}
    except Exception as exc:
        return {"rc": -1, "out": "", "err": repr(exc)}


def emit(n, obj):
    if not obj.get("pass"):
        obj["journal_tail"] = sh(["journalctl", "-b", "--no-pager", "-o", "short-monotonic", "-p", "warning"])["out"][-3500:]
        obj["coordinator_journal"] = sh(["journalctl", "-b", "--no-pager", "-o", "short-monotonic",
                                         "-u", "hexgenie-coordinator", "-n", "60"])["out"][-5000:]
        obj["rauc_journal"] = sh(["journalctl", "-b", "--no-pager", "-o", "short-monotonic", "-u", "rauc",
                                  "-u", "dbus", "-n", "60"])["out"][-4000:]
        obj["rauc_unit"] = sh(["systemctl", "status", "--no-pager", "rauc"])["out"][-1500:]
    line = f"HX_FOCUS6_BOOT{n}:" + json.dumps(obj, sort_keys=True)
    print(line, flush=True)
    with open("/dev/ttyS0", "w") as tty:
        tty.write("\n" + line + "\n")
        tty.flush()


def slot():
    for a in open("/proc/cmdline").read().split():
        if a.startswith("rauc.slot="):
            return a.split("=", 1)[1]


def grubenv():
    r = sh(["grub-editenv", "/boot/grub/grubenv", "list"])
    return dict(l.split("=", 1) for l in r["out"].splitlines() if "=" in l)


def rauc_status():
    r = sh(["rauc", "status", "--detailed", "--output-format=json"])
    try:
        data = json.loads(r["out"])
    except ValueError:
        return {"error": r}
    slots = {}
    for entry in data.get("slots", []):
        for name, s in entry.items():
            slots[name] = {"bootname": s.get("bootname"), "state": s.get("state"),
                           "boot_status": s.get("boot_status"), "device": s.get("device")}
    return {"booted": data.get("booted"), "boot_primary": data.get("boot_primary"), "slots": slots}


def os_facts():
    osr = dict(l.split("=", 1) for l in open("/etc/os-release").read().splitlines() if "=" in l)
    mounts = {l.split()[1]: l.split()[3].split(",")[0] for l in open("/proc/self/mounts")}
    pw = pwd.getpwnam("hexgenie")
    def mib(part):
        with open(f"/sys/class/block/vda{part}/size") as f:
            return int(f.read()) // 2048
    return {"firmware": "uefi" if os.path.isdir("/sys/firmware/efi") else "bios",
            "root_slots_mib": [mib(3), mib(4)], "esp_mib": mib(6),
            "codename": osr.get("VERSION_CODENAME"), "pretty": osr.get("PRETTY_NAME", "").strip('"'),
            "debian_version": open("/etc/debian_version").read().strip(), "kernel": os.uname().release,
            "root_mount": mounts.get("/"), "state_mount": mounts.get("/var/lib/hexgenie"),
            "boot_mount": mounts.get("/boot"),
            "hexgenie_user": {"uid": pw.pw_uid, "gid": pw.pw_gid, "home": pw.pw_dir, "shell": pw.pw_shell}}


def apparmor():
    pid = int(sh(["systemctl", "show", "-p", "MainPID", "--value", "hexgenie-coordinator.service"])["out"] or 0)
    label = open(f"/proc/{pid}/attr/apparmor/current").read().strip() if pid else None
    loaded = [l for l in open("/sys/kernel/security/apparmor/profiles").read().splitlines() if "hexgenie" in l]
    spid = int(sh(["systemctl", "show", "-p", "MainPID", "--value", "hexgenie-sway.service"])["out"] or 0)
    sway_label = None
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                if open(f"/proc/{p}/comm").read().strip() == "sway":
                    sway_label = open(f"/proc/{p}/attr/apparmor/current").read().strip()
            except OSError:
                pass
    netns_tcp = 0
    if pid:
        for f in (f"/proc/{pid}/net/tcp", f"/proc/{pid}/net/tcp6"):
            try:
                netns_tcp += sum(1 for l in open(f).read().splitlines()[1:] if l.split()[3] == "0A")
            except OSError:
                pass
    host_tcp = sum(1 for f in ("/proc/net/tcp", "/proc/net/tcp6") if os.path.exists(f)
                   for l in open(f).read().splitlines()[1:] if l.split()[3] == "0A")
    unit = sh(["systemctl", "show", "hexgenie-coordinator.service", "-p",
               "User,Group,PrivateNetwork,RestrictAddressFamilies,NoNewPrivileges,ProtectSystem,AppArmorProfile"])
    return {"coordinator_pid": pid, "coordinator_label": label, "sway_pid": spid, "sway_label": sway_label,
            "loaded": loaded, "enforce_mode": open("/sys/module/apparmor/parameters/enabled").read().strip(),
            "tcp_listen_host_ns": host_tcp, "tcp_listen_coordinator_ns": netns_tcp,
            "unit": dict(l.split("=", 1) for l in unit["out"].splitlines() if "=" in l)}


def journeys(*args):
    r = sh(["/usr/bin/python3", "-IB", f"{TEST}/focus6_journeys.py", *args], timeout=600, max_out=65536)
    try:
        return json.loads(r["out"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"pass": False, "raw": r}


def sway_and_stop():
    env = dict(os.environ, SWAYSOCK=SWAYSOCK)
    ver = sh(["swaymsg", "-t", "get_version", "-r"], env=env)
    cfg = sh(["swaymsg", "-t", "get_config", "-r"], env=env)
    text = json.loads(cfg["out"] or "{}").get("config", "") if cfg["rc"] == 0 else ""
    out = {"version": json.loads(ver["out"]).get("human_readable") if ver["rc"] == 0 else ver,
           "bound_mod4_escape": "bindsym --locked --inhibited $mod+Escape exec /usr/libexec/hexgenie/hardware-stop.sh" in text,
           "bound_xf86stop": "bindsym --locked --inhibited XF86Stop exec /usr/libexec/hexgenie/hardware-stop.sh" in text,
           "outputs": [o.get("name") for o in json.loads(sh(["swaymsg", "-t", "get_outputs", "-r"], env=env)["out"] or "[]")]}
    if os.path.exists("/var/lib/hexgenie/STOP"):
        os.remove("/var/lib/hexgenie/STOP")
    # Run the bound command through the compositor's own exec path (same user + AppArmor label as a key press).
    out["exec_via_sway"] = sh(["swaymsg", "exec", "/usr/libexec/hexgenie/hardware-stop.sh"], env=env)["rc"]
    for _ in range(30):
        if os.path.exists("/var/lib/hexgenie/STOP"):
            break
        time.sleep(1)
    out["stop_file"] = os.path.exists("/var/lib/hexgenie/STOP")
    snap = journeys_call("GET", "/api/snapshot")
    out["stop_latched"] = (snap or {}).get("control_state", {}).get("stop_latched")
    if out["stop_file"]:
        os.remove("/var/lib/hexgenie/STOP")
    # The proof user can release the software latch only after the proof-only hardware marker is gone.
    journeys_call("POST", "/api/system/clear-stop")
    return out


def journeys_call(method, path):
    sys.path.insert(0, TEST)
    import focus6_journeys as fj
    info = json.load(open("/run/hexgenie/coordinator.json"))
    try:
        return fj.Client(info["token"], uds=info["uds"]).ok(method, path, {} if method == "POST" else None)
    except Exception as exc:
        return {"error": repr(exc)}


def kiosk():
    xdg = "/run/hexgenie/xdg"
    disp = sorted(f for f in os.listdir(xdg) if f.startswith("wayland-") and not f.endswith(".lock"))
    env = ["env", "-i", f"XDG_RUNTIME_DIR={xdg}", f"WAYLAND_DISPLAY={disp[0] if disp else ''}", "HOME=/var/lib/hexgenie",
           "GDK_BACKEND=wayland", "WEBKIT_DISABLE_COMPOSITING_MODE=1", "PATH=/usr/bin:/usr/sbin"]
    r = sh(["runuser", "-u", "hexgenie", "--", *env, "/usr/libexec/hexgenie/hexgenie-kiosk.py", "--self-check"],
           timeout=180)
    for line in r["out"].splitlines():
        if line.startswith("HX_KIOSK_SELF_CHECK:"):
            return json.loads(line.split(":", 1)[1])
    return {"pass": False, "raw": r}


def h1a():
    """H1a kiosk gates against the LIVE kiosk (the one Sway started, not --self-check). They must run before
    kiosk(): a --self-check instance rebinds the test gate socket and would orphan the live kiosk's."""
    r = sh(["/usr/bin/python3", "-IB", f"{TEST}/h1a_kiosk_gates.py", "all"], timeout=1800, max_out=0)
    rows, summary = {}, None
    text = r["out"]
    if not text:  # a killed or timed-out run: the gate script also appends every row to a tmpfs log as it goes
        try:
            text = open("/run/hx-h1a-rows.ndjson", encoding="utf-8").read()
        except OSError:
            text = ""
    for line in text.splitlines():
        line = line[line.find("HX_H1A"):] if "HX_H1A" in line else ""
        if line.startswith("HX_H1A:"):
            try:
                row = json.loads(line.split(":", 1)[1])
                rows[row["gate"]] = row
            except (ValueError, KeyError):
                pass
        elif line.startswith("HX_H1A_SUMMARY:"):
            summary = json.loads(line.split(":", 1)[1])
    return {"rows": rows, "summary": summary, "rc": r["rc"], "stderr": r["err"][-600:]}


def file_hash(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dbos_recovery():
    """Crash the proof VM's own coordinator between item commits and observe the same workflow."""
    sys.path.insert(0, TEST)
    import base64
    import focus6_journeys as fj

    unit = "hexgenie-coordinator.service"

    def getpid():
        return int(sh(["systemctl", "show", unit, "-p", "MainPID", "--value"])["out"].strip() or "0")

    def client():
        with open("/run/hexgenie/coordinator.json") as ready:
            info = json.load(ready)
        return fj.Client(info["token"], uds=info["uds"])

    before = getpid()
    c = client()
    if before < 2 or c.ok("GET", "/api/health")["dbos"] is not True:
        raise RuntimeError("no durable coordinator")
    task = c.ok("POST", "/api/tasks", {"goal": "Resize proof cards", "mode": "do"})["task"]
    uri = "/api/tasks/" + task["id"]
    for i in range(3):
        png = fj.make_png(320, 160, (45 * i, 90, 240))
        c.ok("POST", uri + "/files", {"name": f"proof{i}.png", "data_b64": base64.b64encode(png).decode()})
    c.ok("PATCH", uri, {"params": {"fit": "long", "size": 100, "format": "png",
                                    "quality": 0.9, "enlarge": False, "crop": None}})
    started = c.ok("POST", uri + "/batch/start")
    flow = started["workflow_id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        partial = c.ok("GET", uri)["task"]
        if partial.get("outputs"):
            break
        time.sleep(0.1)
    if not flow or not (0 < len(partial.get("outputs", [])) < 3) or partial["run"]["state"] != "running":
        raise RuntimeError("workflow was not interrupted mid-batch")
    original = {o["id"]: o["sha256"] for o in partial["outputs"]}
    if getpid() != before or sh(["systemctl", "kill", "--kill-whom=main", "--signal=SIGKILL", unit])["rc"]:
        raise RuntimeError("proof coordinator crash injection failed")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        time.sleep(0.5)
        after = getpid()
        if after < 2 or after == before:
            continue
        try:
            recovered = client()
            if recovered.ok("GET", "/api/health").get("dbos") is True:
                break
        except (OSError, ValueError, AssertionError):
            continue
    else:
        raise RuntimeError("DBOS did not recover")
    final = fj.wait_batch(recovered, recovered.ok("GET", uri)["task"])
    outputs = final["outputs"]
    ids = {o["id"] for o in outputs}
    events = [e["data"]["item"] for e in final["events"] if e["kind"] == "exported"]
    checks = {
        "same_workflow": final["run"]["workflow_id"] == flow,
        "three_inputs": len(final["run"]["items"]) == 3,
        "one_per_item": len(outputs) == len(ids) == 3 and ids == {it["id"] for it in final["run"]["items"]},
        "no_duplicate_exports": sorted(ids) == sorted(events),
        "preserved_commits": original.items() <= {o["id"]: o["sha256"] for o in outputs}.items(),
        "output_content": len({o["sha256"] for o in outputs}) == 3,
    }
    for o in outputs:
        code, raw = recovered.call("GET", uri + "/outputs/" + o["id"], accept="*/*")
        if code != 200 or hashlib.sha256(raw).hexdigest() != o["sha256"] or (o["width"], o["height"]) != (100, 50):
            checks["output_content"] = False
    return {"pass": all(checks.values()), "checks": checks, "before": before, "after": after,
            "completed_before_crash": len(original), "completed_after_restart": len(outputs)}


def _creator_proof(phase):
    """Report the private image checks separately from the standard journey and rollback results."""
    result = sh(["/usr/bin/python3", "-IB", f"{TEST}/creation_proof.py", phase], timeout=600, max_out=16384)
    if result["rc"] == 0:
        try:
            report = json.loads(result["out"])
            if isinstance(report, dict) and report.get("phase") == phase:
                return report
        except ValueError:
            pass
    return {"pass": False, "phase": phase, "rc": result["rc"]}


def boot1():
    os.makedirs(ART, exist_ok=True)
    mnt = sh(["mount", "-o", "ro", "/dev/disk/by-label/HX_ARTIFACTS", ART])
    res = {"slot": slot(), "os": os_facts(), "apparmor": apparmor(), "grubenv_before": grubenv()}
    try:
        sys.path.insert(0, TEST)
        import hosted_proof
        import focus6_journeys as fj
        with open("/run/hexgenie/coordinator.json") as ready:
            info = json.load(ready)
        res["hosting"] = hosted_proof.verify(fj.Client(info["token"], uds=info["uds"]))
    except Exception as exc:
        res["hosting"] = {"pass": False, "error": f"{type(exc).__name__}: {exc}"[:320]}
    res["journeys"] = journeys("full")
    res["sway"] = sway_and_stop()
    try:
        res["h1a"] = h1a()
    except Exception as exc:
        res["h1a"] = {"rows": {}, "summary": None, "error": f"{type(exc).__name__}: {exc}"[:320]}
    if os.path.isfile("/usr/share/hexgenie/local-tools.lock"):
        native = res["h1a"]["rows"].get("native_intent", {})
        res["creation_proof"] = (_creator_proof("create") if native.get("status") == "PASS" else
                                 {"pass": False, "phase": "create", "error": "native input unavailable"})
    res["kiosk"] = kiosk()
    try:
        res["dbos_recovery"] = dbos_recovery()
    except Exception as exc:
        res["dbos_recovery"] = {"pass": False, "error": f"{type(exc).__name__}: {exc}"[:320]}
    res["rauc_status"] = rauc_status()
    files = {f: file_hash(f"{ART}/{f}")
             for f in sorted(os.listdir(ART)) if f.endswith(".raucb")} if mnt["rc"] == 0 else {"mount": mnt}
    res["bundles"] = files
    wrong = sh(["rauc", "install", f"{ART}/hexgenie-wrong-key.raucb"], timeout=300)
    wmsg = (wrong["out"] + wrong["err"])[-600:]
    res["install_wrong_key"] = {"rc": wrong["rc"], "msg": wmsg,
                                "refused_for_signature": "signature" in wmsg.lower() or "verif" in wmsg.lower()}
    good = sh(["rauc", "install", f"{ART}/hexgenie-faulty-b.raucb"], timeout=900)
    res["install_faulty_b"] = {"rc": good["rc"], "msg": (good["out"] + good["err"])[-600:]}
    res["grubenv_after"] = grubenv()
    res["rauc_status_after"] = rauc_status()
    canary = res["journeys"].get("canary", {})
    os.makedirs(REC, mode=0o700, exist_ok=True)
    json.dump({"canary": canary, "at": time.time()}, open(f"{REC}/boot1.json", "w"))
    res["pass"] = bool(res["hosting"].get("pass") and res["dbos_recovery"].get("pass") and res["journeys"].get("pass") and res["sway"]["stop_file"] and res["sway"]["stop_latched"]
                       and res["kiosk"].get("pass") and wrong["rc"] != 0 and res["install_wrong_key"]["refused_for_signature"]
                       and good["rc"] == 0)
    sh(["umount", ART])
    return res


def boot2(health_json):
    res = {"slot": slot(), "os": os_facts(), "healthcheck": json.loads(health_json) if health_json else None,
           "grubenv": grubenv(), "rauc_status": rauc_status(),
           "inject_flag": os.path.exists("/etc/hexgenie/inject-healthcheck-fail")}
    os.makedirs(REC, mode=0o700, exist_ok=True)
    json.dump(res, open(f"{REC}/boot2.json", "w"))
    res["pass"] = bool(res["slot"] == "B" and res["inject_flag"] and res["healthcheck"]
                       and res["healthcheck"].get("mark_good") == "refused")
    return res


def boot3():
    b1 = json.load(open(f"{REC}/boot1.json"))
    canary = b1["canary"]
    res = {"slot": slot(), "grubenv": grubenv(), "rauc_status": rauc_status(),
           "boot2_recorded": os.path.exists(f"{REC}/boot2.json"), "os": os_facts(), "apparmor": apparmor()}
    res["journeys"] = journeys("verify", "--canary", canary.get("content", ""))
    if os.path.isfile("/usr/share/hexgenie/local-tools.lock"):
        res["creation_proof"] = _creator_proof("reopen")
    got = res["journeys"].get("canary", {}).get("state_canary_sha256")
    res["state_canary_sha256_boot1"] = canary.get("state_canary_sha256")
    res["state_canary_sha256_boot3"] = got
    res["canary_intact"] = bool(got and got == canary.get("state_canary_sha256"))
    res["pass"] = bool(res["slot"] == "A" and res["journeys"].get("pass") and res["canary_intact"]
                       and res["boot2_recorded"])
    return res


def main(argv):
    if argv[:1] == ["--health-fail"]:
        if slot() == "B":
            emit(2, boot2(argv[1] if len(argv) > 1 else ""))
            return 0
        # good slot A failed its healthcheck: a real failure, stop here instead of a fallback loop
        emit(1 if not os.path.exists(f"{REC}/boot1.json") else 3,
             {"pass": False, "slot": slot(), "healthcheck": json.loads(argv[1]) if len(argv) > 1 else None})
        subprocess.run(["sync"])
        subprocess.run(["systemctl", "--force", "--force", "poweroff"])
        return 0
    s = slot()
    if s == "B":
        emit(2, dict(boot2(""), unexpected="healthcheck passed on faulty slot B"))
    elif os.path.exists(f"{REC}/boot1.json"):
        emit(3, boot3())
    else:
        emit(1, boot1())
    subprocess.run(["sync"])
    subprocess.run(["systemctl", "--no-block", "poweroff"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:  # a crashed proof is a FAIL marker, never a silent hang
        import traceback
        n = 3 if os.path.exists(f"{REC}/boot1.json") else 1
        emit(2 if slot() == "B" else n, {"pass": False, "slot": slot(), "crash": traceback.format_exc()[-3000:]})
        subprocess.run(["sync"])
        subprocess.run(["systemctl", "--no-block", "poweroff"])
        sys.exit(1)
