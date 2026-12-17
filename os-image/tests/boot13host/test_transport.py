"""Offline contract tests. QEMU, Linux descriptors, time and staging are all fakes."""
from contextlib import ExitStack, nullcontext
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "boot13")]
import transport as t
import accept

TOKEN = "0123456789abcdef" * 2
SCRATCH = t.volatile.directory("23" * 16) / "tmp"
PATHS = (SCRATCH / "vmlinuz", SCRATCH / "root.cpio.gz")
KERNEL, ARCHIVE = b"fake" * 512, b"test" * 1024
SERIAL = b"HIVE_BOOT13_REFUSED:product\r\nHIVE_NOTES13_V1:untrusted\r\n"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def expected():
    return dict(kernel_bytes=len(KERNEL), kernel_sha256=sha(KERNEL),
                initrd_bytes=len(ARCHIVE), initrd_sha256=sha(ARCHIVE), media_sha256=sha(KERNEL + ARCHIVE))


def hardware():
    return {
        "qmp_capabilities": {},
        "query-status": {"running": False, "status": "prelaunch", "singlestep": False},
        "query-kvm": {"enabled": True, "present": True},
        "query-block": [],
        "query-pci": [{"bus": 0, "devices": [{"class_info": {"class": k}} for k in (1536,1537,257,1664)]}],
        "query-cpus-fast": [{"target": "x86_64", "thread-id": 50 + i, "cpu-index": i} for i in (0, 1)],
        "query-memory-size-summary": {"base-memory": 6 << 30, "plugged-memory": 0},
        "query-named-block-nodes": [],
        "query-chardev": [{"label": "compat_monitor0", "filename": "stdio", "frontend-open": True},
                          {"label": "hxserial", "filename": "file", "frontend-open": True}]
    }


def reply(key, value):
    return t.canonical({"id": key, "return": value}) + b"\r\n"


GREETING = t.canonical({"QMP": {"version": {"qemu": {"major": 8, "minor": 2, "micro": 2},
                                             "package": "Debian"}, "capabilities": ["oob"]}}) + b"\n"
RESUME = b'{"event":"RESUME"}\r\n'
ACTIVE = reply("cont", {}) + reply("active", {"status": "running", "running": True})
SHUTDOWN = b'{"event":"SHUTDOWN","data":{"guest":true,"reason":"guest-shutdown"}}\r\n'


def paused(rows=None):
    return b"".join(reply(op, result) for op, result in (hardware() if rows is None else rows).items())


class Stream(io.BytesIO):
    def __init__(self, data, fd):
        super().__init__(data)
        self.fd = fd

    def fileno(self):
        return self.fd


class Simulator:
    def __init__(self):
        self.queue = [(10, GREETING[:5]), (10, GREETING[5:]), (10, paused()),
                      (10, RESUME + ACTIVE), (8, SERIAL[:9]), (11, b"noise"),
                      (8, SERIAL[9:]), (10, SHUTDOWN)]
        self.stdin, self.stdout, self.stderr = io.BytesIO(), 10, 11
        self.returncode = None
        self.status = 0
        self.stubborn = self.killed = self.terminated = False
        self.mapping, self.tick, self.stride = {}, 0, 0.01
        self.files = {p: Stream(data, 6 + i) for i, (p, data) in enumerate(zip(PATHS, (KERNEL, ARCHIVE)))}
        self.stats = {p: NS(st_mode=stat.S_IFREG | 0o400, st_size=len(stream.getvalue()),
                            st_dev=88, st_nlink=1, st_uid=1000, st_ino=i + 23, st_mtime_ns=10,
                            st_ctime_ns=20) for i, (p, stream) in enumerate(self.files.items())}
        self.writer = Stream(b"", 9)
        self.witness = dict(challenge="23" * 16, transfer=expected())
        self.env = t._environment(SCRATCH)
        self.guard = Mock()
        self.base = NS(QROOT=t.QROOT, QEMU=t.QEMU, now=Mock(), sha=sha, pin=Mock(), launch_context=Mock())
        self.base.now.return_value.isoformat.return_value = "synthetic"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if not self.stubborn:
            self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout):
        if self.returncode is None:
            raise t.subprocess.TimeoutExpired("fake", timeout)
        return self.returncode

    def register(self, fd, event, data):
        self.mapping[fd] = NS(fd=fd, data=data)

    def unregister(self, fd):
        del self.mapping[fd]

    def get_map(self):
        return self.mapping

    def select(self, timeout):
        if self.queue:
            fd, self.chunk = self.queue.pop(0)
        else:
            self.returncode = self.status
            fd, self.chunk = next(iter(self.mapping)), b""
        return [(self.mapping[fd], 1)]

    def monotonic(self):
        self.tick += self.stride
        return self.tick

    def sent(self):
        return [json.loads(row)["id"] for row in self.stdin.getvalue().splitlines()]

    def run(self, paths=PATHS, token=TOKEN):
        with ExitStack() as stack:
            def replace(mod, name, **kw):
                return stack.enter_context(patch.object(mod, name, **kw))
            self.spawn = replace(t.subprocess, "Popen", return_value=self)
            replace(t.selectors, "DefaultSelector", return_value=self)
            replace(t, "os", new=NS(getpid=lambda: 100, read=lambda fd, n: self.chunk,
                                   fstat=lambda fd: self.stats[PATHS[fd-6]]))
            replace(t, "time", new=NS(monotonic=self.monotonic))
            replace(t, "_pipe", return_value=nullcontext((8, self.writer)))
            replace(t, "_open", side_effect=self.files.__getitem__)
            replace(t, "KERNEL", new=(len(KERNEL), sha(KERNEL)))
            replace(t.volatile, "resources")
            replace(t.volatile, "private")
            replace(Path, "stat", return_value=NS(st_dev=88))
            replace(Path, "iterdir", return_value=iter(self.files))
            replace(Path, "lstat", autospec=True, side_effect=self.stats.__getitem__)
            return t.launch(self.base, SCRATCH, self.env, self.witness, self.guard, *paths, token)


class Transport(unittest.TestCase):
    def test_actual_boot_contract(self):
        plan = json.loads((HERE.parent / "builder8/package-plan.json").read_bytes())
        pinned = plan["payload"]["/boot/vmlinuz-" + plan["kernel"]]
        self.assertEqual((pinned["size"], pinned["sha256"]), t.KERNEL)
        args = t._argv((6, 7, 9), TOKEN)
        self.assertEqual(accept.cmdline(args[-1].encode("ascii") + b"\n"), TOKEN)
        unit = (HERE.parent / "boot13/hexgenie-check.service").read_text(encoding="ascii")
        for line in unit.splitlines():
            if line.startswith("ConditionKernelCommandLine="):
                self.assertIn(line.split("=", 1)[1], args[-1])
        self.assertNotIn("root=", args[-1])
        self.assertIn("apparmor=1 security=apparmor", args[-1])
        for fds in ((3, 4), (3, 4, 3), (0, 4, 5), (3, False, 4)):
            with self.assertRaises(ValueError):
                t._argv(fds, TOKEN)

    def test_private_pipes_and_diagnostic_pass_through(self):
        s = Simulator()
        self.assertEqual(s.run(), SERIAL)
        s.base.pin.assert_called_once_with(t.QEMU, t.QEMU_HASH)
        s.spawn.assert_called_once()
        args = s.spawn.call_args.args[0]
        options = s.spawn.call_args.kwargs
        self.assertEqual(args, t._argv((6, 7, 9), TOKEN))
        self.assertEqual(options["pass_fds"], (6, 7, 9))
        self.assertTrue(options["close_fds"])
        self.assertTrue(s.writer.closed and all(f.closed for f in s.files.values()))
        self.assertFalse(options.get("shell"))
        self.assertEqual(options["env"], s.env)
        self.assertEqual(options["cwd"], SCRATCH)
        for op, value in (("-nic", "none"), ("-display", "none"), ("-monitor", "none"),
                          ("-qmp", "stdio"), ("-smp", "2"), ("-m", "6144"), ("-serial", "chardev:hxserial"),
                          ("-machine", "pc,accel=kvm,usb=off"), ("-kernel", "/proc/self/fd/6"),
                          ("-initrd", "/proc/self/fd/7"), ("-chardev", "file,id=hxserial,path=/proc/self/fd/9")):
            self.assertEqual(args[args.index(op)+1], value)
        self.assertTrue({"-S", "-nodefaults", "-no-user-config", "-no-reboot", "-sandbox"} <= set(args))
        self.assertFalse({"-netdev", "-virtfs", "-drive", "-fsdev", "-device", "-blockdev", "-fw_cfg"} & set(args))
        self.assertEqual(s.sent(), list(t.COMMANDS) + ["cont", "active"])
        self.assertNotIn(TOKEN, json.dumps(s.witness))
        self.assertNotIn("HIVE_", json.dumps(s.witness))
        self.assertEqual(s.witness["qmp"]["events"], ["RESUME", "SHUTDOWN"])
        self.assertEqual(s.witness["qmp"]["drives"], [])
        self.assertEqual(s.witness["console_sha256"], sha(SERIAL))
        self.assertEqual(s.witness["exit"], 0)
        self.assertFalse(s.terminated)
        self.assertGreater(s.guard.call_count, 10)

    def test_reject_inputs_before_spawn(self):
        for value in ("", "ab" * 16, "a" * 32, True, TOKEN.upper(), TOKEN + "\n", "0" * 31,
                      TOKEN + " init=/bin/sh"):
            s = Simulator()
            with self.subTest(value=value), self.assertRaises(ValueError):
                s.run(token=value)
            s.spawn.assert_not_called()
        for field, bad in (("kernel_bytes", True), ("initrd_bytes", 480 * t.MIB), ("initrd_bytes", 4095),
                           ("kernel_sha256", "0" * 64), ("initrd_sha256", "a" * 64),
                           ("media_sha256", "c" * 64), ("media_sha256", "A" * 64)):
            s = Simulator()
            s.witness["transfer"][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                s.run()
            s.spawn.assert_not_called()
        s = Simulator()
        with self.assertRaises(ValueError):
            s.run(paths=PATHS[::-1])
        s.spawn.assert_not_called()
        s = Simulator()
        s.env["LD_PRELOAD"] = "host-injection"
        with self.assertRaises(ValueError):
            s.run()
        s.spawn.assert_not_called()

    def test_modes_links_owner_and_device(self):
        for field, bad in (("st_uid", 0), ("st_nlink", 2), ("st_mode", stat.S_IFREG | 0o600),
                           ("st_mode", stat.S_IFLNK | 0o400), ("st_dev", 3), ("st_size", 0)):
            s = Simulator()
            setattr(s.stats[PATHS[0]], field, bad)
            with self.subTest(field=field), self.assertRaises(ValueError):
                s.run()
            s.spawn.assert_not_called()

    def test_no_resume_on_changed_topology(self):
        old = hardware()
        channels = old["query-chardev"]
        devices = old["query-pci"][0]["devices"]
        for key, value in (
            ("query-block", [{"inserted": {"ro": True}}]),
            ("query-named-block-nodes", [{"drv": "raw"}]),
            ("query-kvm", {"enabled": 1, "present": True}),
            ("query-status", {"running": True, "status": "running"}),
            ("query-pci", [{"bus": 0, "devices": devices + [{"class_info": {"class": 0x200}}]}]),
            ("query-pci", [{"bus": 0, "devices": devices + [{"class_info": {"class": 0x100}}]}]),
            ("query-pci", [{"bus": 0, "devices": devices[:-1] + [devices[-1] | {"pci_bridge": {}}]}]),
            ("query-cpus-fast", old["query-cpus-fast"][:1]),
            ("query-cpus-fast", old["query-cpus-fast"][:1] * 2),
            ("query-memory-size-summary", {"base-memory": 4 << 30}),
            ("query-memory-size-summary", {"base-memory": 6 << 30, "plugged-memory": 1}),
            ("query-chardev", channels * 2),
            ("query-chardev", [channels[0], channels[1] | {"filename": "tcp:example.invalid"}]),
            ("query-chardev", [channels[0], channels[1] | {"frontend-open": False}]),
        ):
            s = Simulator()
            s.queue[2] = (10, paused(old | {key: value}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                s.run()
            self.assertNotIn("cont", s.sent())
            self.assertTrue(s.terminated)

    def test_old_qemu_unexpected_events_or_malformed_frames(self):
        for fd, record in ((10, RESUME), (10, SHUTDOWN), (10, GREETING), (10, reply("active", {})),
                           (10, reply("query-block", []) * 2), (10, b'{"error":{}}\n'),
                           (10, b'{"id":"query-status","id":"query-block","return":[]}\n'),
                           (10, paused() + RESUME), (10, paused() + b"{"), (8, b"premature")):
            s = Simulator()
            s.queue[2] = (fd, record)
            with self.subTest(record=record[:16]), self.assertRaises(ValueError):
                s.run()
            self.assertNotIn("cont", s.sent())
            self.assertTrue(s.terminated)
        s = Simulator()
        s.queue[0] = (10, GREETING.replace(b'"micro":2', b'"micro":1'))
        with self.assertRaisesRegex(ValueError, "version"):
            s.run()
        self.assertEqual(s.sent(), [])

    def test_shutdown_requires_a_running_guest_and_clean_exit(self):
        for active, shutdown in (
            (ACTIVE, SHUTDOWN),
            (RESUME, SHUTDOWN),
            (RESUME + ACTIVE.replace(b"true", b"false"), SHUTDOWN),
            (RESUME + ACTIVE, SHUTDOWN.replace(b"true", b"1")),
            (RESUME + ACTIVE, SHUTDOWN.replace(b"guest-shutdown", b"guest-reset")),
            (RESUME + ACTIVE, SHUTDOWN + SHUTDOWN),
            (RESUME + ACTIVE, SHUTDOWN + b"{"),
            (RESUME + ACTIVE, b'{"event":"RESET"}\n'),
            (RESUME + ACTIVE, b""),
        ):
            s = Simulator()
            s.queue[3] = (10, active)
            if shutdown:
                s.queue[-1] = (10, shutdown)
            else:
                s.queue.pop()
            with self.subTest(shutdown=shutdown), self.assertRaises(ValueError):
                s.run()
        s = Simulator()
        s.status = 1
        with self.assertRaisesRegex(ValueError, "exit"):
            s.run()

    def test_bounded_drain_and_timeout_escalate_to_kill(self):
        for fd, limit in ((8, t.MAX_SERIAL), (10, t.MIB), (11, t.MIB)):
            s = Simulator()
            s.queue[4:4] = [(fd, b"." * 8192)] * (1 + limit // 8192)
            with self.subTest(fd=fd), self.assertRaisesRegex(ValueError, "byte limit"):
                s.run()
            self.assertTrue(s.terminated)
        s = Simulator()
        s.stride = 36
        s.stubborn = True
        with self.assertRaisesRegex(ValueError, "deadline"):
            s.run()
        self.assertTrue(s.terminated and s.killed)
        self.assertEqual(s.witness["exit"], -9)
        self.assertNotIn("cont", s.sent())

    def test_cancel_or_change_media_before_cont(self):
        for failure in ("STOP", "changed"):
            s = Simulator()
            def interrupt(_):
                if "qmp" in s.witness:
                    if failure == "STOP":
                        raise ValueError("STOP")
                    s.stats[PATHS[1]].st_ctime_ns += 1
            s.guard.side_effect = interrupt
            with self.subTest(failure=failure), self.assertRaisesRegex(ValueError, failure):
                s.run()
            self.assertNotIn("cont", s.sent())
            self.assertTrue(s.terminated)
            self.assertTrue(s.writer.closed and all(f.closed for f in s.files.values()))

    def test_unclean_exit_keeps_counts_without_serial_data(self):
        s = Simulator()
        serial = (b"systemd[1]: FAIL AppArmor SELinux Kernel panic Power down\n"
                  b"HIVE_BOOT13_REFUSED:notes\n" + TOKEN.encode() + b" unauthorized-serial-text\n")
        s.queue[4:] = [(8, serial), (11, TOKEN.encode() + b" KVM permission denied unauthorized-stderr")]
        with self.assertRaisesRegex(ValueError, "incomplete QMP"):
            s.run()
        report = s.witness["transport_diagnostics"]
        self.assertEqual(report["sha256"], sha(serial))
        for key in ("systemd", "systemd_pid1", "failure", "apparmor", "selinux", "panic", "poweroff",
                    "hive", "refusal", "notes_refusal"):
            self.assertEqual(report["counts"][key], 1)
        self.assertEqual(report["qemu_counts"]["permission"], 1)
        self.assertNotIn(TOKEN, json.dumps(s.witness))
        self.assertNotIn("unauthorized", json.dumps(s.witness))

    def test_after_resume_deadline_and_postflight_digest(self):
        s = Simulator()
        def jump(_):
            if "cont" in s.sent():
                s.tick += t.MAX_WALL
        s.guard.side_effect = jump
        with self.assertRaisesRegex(ValueError, "deadline"):
            s.run()
        self.assertTrue(s.terminated)
        s = Simulator()
        def corrupt(_):
            if s.returncode == 0:
                s.files[PATHS[0]].seek(0)
                s.files[PATHS[0]].write(b"bad")
        s.guard.side_effect = corrupt
        with self.assertRaisesRegex(ValueError, "digest"):
            s.run()


if __name__ == "__main__":
    unittest.main()
