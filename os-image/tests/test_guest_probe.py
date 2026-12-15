"""Host-only W14 guest controls. No guest, device or network access."""
import ast
import base64
import json
from pathlib import Path
import runpy
import subprocess
import sys
from textwrap import dedent
from types import SimpleNamespace
from unittest.mock import patch

ENTRY = Path(__file__).with_name("guest_probe.py")
probe = SimpleNamespace(**runpy.run_path(str(ENTRY)))
TRIAL = "a5" * 16
OTHER = "41" * 16
probe.guard(TRIAL)
w14, archive = probe.fixture()
require, rejects = probe.require, w14.rejects
SAMPLE = dict(challenge=TRIAL, os="fedora:44", machine="x86_64", network=["lo"], fresh_marker=True,
              boot_id="789650af-b313-4333-9456-db63728b77ac", uid=65534, gid=65534,
              python="3.14.3", sqlite="3.51.2", archive=w14.ARCHIVE,
              result=dict(trial=TRIAL, files=w14.FILES, observed=w14.EXPECTED))


def serial(data):
    return b"\x1b[0mboot\r\nHIVE_W14_V1:" + base64.b64encode(data) + b"\r\npoweroff\r\n"


def cli(mode, raw=b""):
    return subprocess.run([sys.executable, "-IB", ENTRY, mode, TRIAL], input=raw,
                          capture_output=True, timeout=10, check=False)


def test():
    seed = probe.seed(TRIAL)
    generated = cli("seed")
    require(generated.returncode == 0 and not generated.stderr and json.loads(generated.stdout) == seed)
    require(set(seed) == {"user-data", "meta-data"})
    require(seed["meta-data"] == f"instance-id: w14-{TRIAL}\nlocal-hostname: hive-test.localdomain\n")
    script = dedent(seed["user-data"].split("<<'W14_PY'\n")[1].split("    W14_PY\n")[0])
    compile(script, "first-boot", "exec")
    values = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(script).body[:4]}
    require(values == dict(challenge=TRIAL, pins=w14.FILES, archive=w14.ARCHIVE,
                           encoded=base64.b64encode(archive).decode("ascii")))
    require(script.endswith(probe.SUPERVISOR))
    require(probe.seed(OTHER) == {k: v.replace(TRIAL, OTHER) for k, v in seed.items()})
    # Execute the real public owner read-only on this host. Never run the guest supervisor here.
    actual = dict(SAMPLE, result=dict(SAMPLE["result"], observed=w14.fallback()))
    checked = cli("check", serial(w14.wire(actual)))
    require(checked.returncode == 0 and not checked.stderr and json.loads(checked.stdout) == SAMPLE)
    print("Reproduced fixed NoCloud inputs, host SQL and synthetic console round trip", w14.ARCHIVE)


def contract():
    raw = w14.wire(SAMPLE)
    good = serial(raw)
    require(probe.check(TRIAL, good) == SAMPLE)
    rejects(probe.check, OTHER, good)
    for bad in (b"", good + good, b"HIVE_W14_ERR:sql\n" + good, good[:-12], good[20:],
                good.replace(b"_V1:", b"_V2:"), good.replace(b"\nHIVE", b" HIVE"),
                good.replace(b"_V1:", b"_V1:!"), good.replace(b"\r\npoweroff", b"=\r\npoweroff"),
                serial(b"{"), serial(b"[]"), serial(raw + raw), serial(b'{"uid":0,' + raw[1:]),
                serial(raw.replace(b"false", b"0")), serial(raw.replace(b"[[39]]", b"[[40]]"))):
        rejects(probe.check, TRIAL, bad)
    for field in SAMPLE:
        rejects(probe.check, TRIAL, serial(w14.wire({k: v for k, v in SAMPLE.items() if k != field})))
    for field, value in dict(boot_id="0" * 36, os="debian:13", machine="aarch64", sqlite="3.51.3",
                             python="3.14.4", network=["lo", "eth0"], uid=0, gid=0, passed=True,
                             archive="0" * 64, challenge=OTHER, fresh_marker=False).items():
        rejects(probe.check, TRIAL, serial(w14.wire(dict(SAMPLE, **{field: value}))))
    for field, value in dict(trial=OTHER, observed=w14.EXPECTED[::-1], files={}, passed=True).items():
        changed = dict(SAMPLE, result=dict(SAMPLE["result"], **{field: value}))
        rejects(probe.check, TRIAL, serial(w14.wire(changed)))
    print("Rejected malformed, stale, incomplete, duplicate, mismatched and self-declared observations")


def security():
    for bad in ("", "0" * 31, TRIAL.upper(), TRIAL + "\n", "x" * 32, "$()" + TRIAL):
        rejects(probe.seed, bad)
        rejects(probe.check, bad, b"")
    with patch("os.path.lexists", return_value=True):
        rejects(probe.seed, TRIAL)
    with patch.object(Path, "read_bytes", return_value=b"changed"):
        rejects(probe.seed, TRIAL)
        rejects(probe.check, TRIAL, serial(w14.wire(SAMPLE)))
    parts = w14.verify_archive(archive)
    for name in parts:
        changed = [(key, data + b"x" if key == name else data) for key, data in parts.items()]
        rejects(w14.verify_archive, w14.pack(changed))
        files = dict(w14.FILES, **{name: "0" * 64})
        rejects(probe.check, TRIAL, serial(w14.wire(dict(SAMPLE, result=dict(SAMPLE["result"], files=files)))))
    oversized = serial(w14.wire(SAMPLE)) + bytes(probe.CONSOLE_LIMIT)
    for mode, data in (("check", oversized), ("check", b""), ("other", b"")):
        result = cli(mode, data)
        require(result.returncode != 0 and not result.stdout and result.stderr.strip() == b"W14 probe rejected")
    print("Rejected STOP, bad challenges, changed controller, members and digests, excess console and dispatch")


if __name__ == "__main__":
    {"test": test, "contract": contract, "security": security}[sys.argv[1]]()
    probe.guard(TRIAL)
