"""Control a fresh builder while CPUs are paused. Allow no host file sharing."""
import ctypes
import hashlib
import os
import re
import selectors
import signal
import subprocess
import time

from proof import canonical, need, unique
import json


def devices(buses):
    # The fixed builder uses one PCI bus. Reject unexamined bridges as well as NICs.
    need(type(buses) is list and len(buses) == 1 and buses[0]["bus"] == 0, "unknown buses")
    classes = []
    for entry in buses[0]["devices"]:
        code = entry["class_info"]["class"]
        need(type(code) is int and 0 <= code < 65536 and code >> 8 != 2
             and "pci_bridge" not in entry, "unapproved PCI device")
        classes.append(code)
    need(bool(classes), "empty bus")
    return classes


def inspect(replies, expected):
    need(set(replies) == {"qmp_capabilities", "query-kvm", "query-block", "query-status", "query-pci"},
         "missing response")
    need(replies["qmp_capabilities"] == {} and
         canonical(replies["query-kvm"]) == canonical(dict(enabled=True, present=True)), "KVM")
    status = replies["query-status"]
    need(status["running"] is False and status["status"] in ("prelaunch", "paused"), "not paused")
    drives = []
    for dev in replies["query-block"]:
        d = dev["inserted"]
        need(not d.get("encrypted", False) and dev.get("locked") is False, "unexpected drive")
        drives.append([d["file"], d["ro"], d["drv"]])
    need(canonical(sorted(drives)) == canonical(sorted(expected)), "unapproved drive")
    return dict(was_paused=True, kvm=True, drives=drives, pci_classes=devices(replies["query-pci"]))


def monitor(base, scratch, env, witness, guard, expected, arguments, limit=930):
    console, overlay = scratch/"console", scratch/"overlay.qcow2"
    parent = os.getpid()

    def restrict():
        # An interrupted coordinator must not leave this disposable builder behind.
        base.restrictions()
        if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) or os.getppid() != parent:
            os._exit(122)

    guard(scratch.parent)
    started = time.monotonic()
    witness.update(started=base.now().isoformat(), argv=arguments)
    out, err, buffer = bytearray(), bytearray(), bytearray()
    replies, events = {}, []
    launched = False
    commands = ["qmp_capabilities", "query-kvm", "query-status", "query-block", "query-pci"]
    with subprocess.Popen(arguments, env=env, cwd=scratch, preexec_fn=restrict, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True) as vm, \
            selectors.DefaultSelector() as selector:
        def send(op, label):
            vm.stdin.write(canonical(dict(execute=op, id=label))+b"\n")
            vm.stdin.flush()

        try:
            selector.register(vm.stdout, selectors.EVENT_READ, out)
            selector.register(vm.stderr, selectors.EVENT_READ, err)
            for op in commands:
                send(op, op)
            while vm.poll() is None or selector.get_map():
                guard(scratch.parent)
                need(time.monotonic() - started < (limit if launched else 35)
                     and base.stamp(overlay)["size"] <= 6000000000 and
                     (not console.exists() or base.stamp(console)["size"] <= 4194304), "guest limits")
                for key,_ in selector.select(timeout=.35):
                    chunk = os.read(key.fd,8192)
                    if not chunk:
                        selector.unregister(key.fd)
                        continue
                    key.data.extend(chunk)
                    need(len(key.data) <= 1048576,"monitor limit")
                    if key.data is err:
                        continue
                    buffer.extend(chunk)
                    while b"\n" in buffer:
                        record, _, tail = buffer.partition(b"\n")
                        buffer[:] = tail
                        result = json.loads(record,object_pairs_hook=unique)
                        need("error" not in result,"QMP command error")
                        if "return" in result:
                            label = result["id"]
                            need(label not in replies and label in commands + (["cont","active"] if launched else []),
                                 "unexpected monitor reply")
                            replies[label] = result["return"]
                        elif "event" in result:
                            events.append(result)
                            need(launched or result["event"] not in ("RESUME","SHUTDOWN"),"premature execution")
                        else:
                            need("QMP" in result and not replies,"unexpected QMP greeting")
                        if not launched and len(replies) == len(commands):
                            witness["qmp"] = inspect(replies,expected)
                            guard(scratch.parent)
                            launched = True
                            send("cont","cont")
                            send("query-status","active")
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    vm.kill()
                    vm.wait(timeout=6)
            witness.update(exit=vm.returncode,elapsed_seconds=round(time.monotonic()-started,3),
                           stderr_sha256=base.sha(err),qmp_sha256=base.sha(out))
    need(not buffer.strip() and launched and vm.returncode == 0 and replies.get("cont") == {} and
         replies["active"]["running"] is True and base.stamp(console)["size"] <= 4194304, "guest exit")
    shutdown = [row["data"] for row in events if row["event"] == "SHUTDOWN"]
    need(canonical(shutdown) == canonical([dict(guest=True,reason="guest-shutdown")]), "guest poweroff")
    witness["qmp"].update(shutdown=shutdown,events=[obj["event"] for obj in events])
    witness["overlay_bytes"] = base.stamp(overlay)["size"]
    with overlay.open("rb") as src:
        witness["discarded_overlay_sha256"] = hashlib.file_digest(src,"sha256").hexdigest()
    raw = console.read_bytes()
    witness.update(console_sha256=base.sha(raw), console_bytes=len(raw),
                   diagnostics={s:raw.lower().count(s.encode("ascii")) for s in
                                ("kernel panic","failed to start","traceback","error:","hx_b6:","hx_b7:")})
    need(re.findall(rb"(?m)^HX_B6_STAGE:([a-z]+)\r?$",raw) ==
         [b"layout", b"tools", b"media", b"resolver", b"results", b"complete"]
         and raw.count(b"HX_B6_STAGE:") == 6, "builder6 failed")
    return raw
