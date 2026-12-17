"""Independent, stdlib-only host checks for the isolated T3 RAM guest.

No guest code is imported. Treat the serial stream as untrusted bytes. The
caller owns challenge issuance, durable burn accounting, QMP and teardown.
"""
from hashlib import sha256
import json
import re
import threading

LIMIT = 4 << 20
MAX_FRAME = 2048
PREFIX = b"HX_T3_V1:"
HEX32 = re.compile("[0-9a-f]{32}")
HASH = re.compile("[0-9a-f]{64}")
UUID4 = re.compile("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
LOCK = threading.Lock()

# Pinned separately from the probe. The index is for the *original* archive
# modes and includes the removed parent directory.
APP = "2b1bf68473172390ea36885fb73cb5ef1c93e1d5f8d6afcfc380ae607a1f3957"
INDEX = "8ea6e15547b74b9eee75cde106e7f9f1dde7252d2a99d4dcd016afc280b87cd1"
CLIENT = "3a391f2ed19a3661b8813a950f12fe1d08369dd0c2876099ef37c080f7a25f75"
CHECKS = ("python", "identity", "caps", "serial", "network", "cmdline", "boot", "env",
          "providers", "state", "limits", "tree", "binary", "client_file", "version",
          "launch", "sockets", "get", "body", "xfo", "csp", "stop", "residue")
FIXED = dict(schema="hexgenie-t3-probe-v1", status="PASS", app_sha256=APP,
             tree_sha256=INDEX, body_sha256=CLIENT, body_bytes=23678, version="0.1.16",
             http_status=200, xfo="DENY", csp_frame_ancestors="none", extra_listeners=0,
             block_devices=0)
BOUNDS = {"mem_mib": (5632, 6144), "elapsed_ms": (1, 300000), "state_entries": (0, 9999)}
FIELDS = set(FIXED) | set(BOUNDS) | {"challenge", "boot_id", "checks"}

# The exact projection computed by builder7.virtual.inspect + boot13host.transport._inspect
# followed by _Session.finish. In particular, no other drive, NIC or monitor is accepted.
QMP = dict(was_paused=True, kvm=True, drives=[], pci_classes=[0x600, 0x601, 0x101, 0x680],
           vcpus=2, memory_bytes=6144 << 20, serial="pipe", named_nodes=[],
           events=["RESUME", "SHUTDOWN"], shutdown=[dict(guest=True, reason="guest-shutdown")])

FATAL = {
    "kernel_panic": b"kernel panic", "oom": b"out of memory", "killed": b"oom-kill",
    "traceback": b"traceback (most recent call last)", "emergency": b"emergency mode",
    "unpack": b"initramfs unpacking failed", "init": b"failed to execute",
    "unit_failure": b"failed to start", "process_failure": b"failed at step",
    "conflicting_trial": b"hive_", "apparmor_denied": b'apparmor="denied"',
}
HINTS = {"markers": PREFIX.lower(), "poweroff": b"power down", "pid1": b"systemd[1]",
         "t3_markers": b"hx_t3", "namespace": b"namespace", "timeout": b"timed out",
         "denied": b"permission denied", "serial": b"ttys0"}


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _same(value, reference):
    if type(value) is not type(reference):
        return False
    if type(reference) is dict:
        return (value.keys() == reference.keys() and
                all(_same(value[k], v) for k, v in reference.items()))
    if type(reference) is list:
        return len(value) == len(reference) and all(_same(a, b) for a, b in zip(value, reference))
    return value == reference


def require_shutdown(qmp, returncode):
    """Call on the verified host transport witness, outside the serial channel."""
    _need(type(returncode) is int and returncode == 0 and _same(qmp, QMP), "guest shutdown")
    return True


def _console(console):
    _need(type(console) is bytes and len(console) <= LIMIT, "serial bound")


def _uuid(value):
    return type(value) is str and UUID4.fullmatch(value) is not None


def observed_boot_ids(console):
    """Volatile accounting only. Burn visible boot IDs even for refused trials.

    Never copy the raw identifiers to a receipt. This extraction is deliberately
    independent of acceptance and can identify malformed/partial records.
    """
    _console(console)
    observed = set()
    for m in re.finditer(rb'"boot_id"[ \t]*:[ \t]*"([a-f0-9-]{36})"', console):
        value = m[1].decode("ascii")
        if _uuid(value):
            observed.add(value)
            _need(len(observed) <= 16, "too many boot identities")
    return observed


def _unique(pairs):
    result = dict(pairs)
    _need(len(result) == len(pairs), "duplicate key")
    return result


def _bad_number(_):
    raise ValueError("non-integer")


def _decode(console):
    _console(console)
    # Firmware and kernel chatter can coexist on the wire. Never scan past a
    # second, malformed or differently versioned marker to select a good one.
    _need(console.lower().count(b"hx_t3") == 1, "missing or ambiguous marker")
    pos = console.find(PREFIX)
    _need(pos >= 0 and (pos == 0 or console[pos-1] == 10), "unframed result")
    end = console.find(b"\n", pos, pos + MAX_FRAME + 1)
    _need(end >= 0, "incomplete result")
    payload = console[pos+len(PREFIX):end]
    if payload.endswith(b"\r"):    # Linux TTY ONLCR, only at this boundary.
        payload = payload[:-1]
    _need(0 < len(payload) and len(PREFIX) + len(payload) + 1 <= MAX_FRAME, "result bound")
    try:
        doc = json.loads(payload.decode("ascii"), object_pairs_hook=_unique,
                         parse_constant=_bad_number, parse_float=_bad_number)
        encoded = json.dumps(doc, sort_keys=True, ensure_ascii=True, allow_nan=False,
                             separators=(",", ":")).encode("ascii")
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ValueError("invalid result") from None
    _need(encoded == payload and type(doc) is dict and doc.keys() == FIELDS, "noncanonical result")
    checks = doc["checks"]
    _need(type(checks) is dict and checks.keys() == set(CHECKS)
          and all(type(flag) is bool for flag in checks.values()), "invalid check vector")
    return doc


def diagnostics(console):
    """A small closed set of counters and failed check names. Never return guest text."""
    if type(console) is not bytes or len(console) > LIMIT:
        return dict(bounded=False, frame=False, counts={}, failed=[])
    lower = console.lower()
    counts = {key: lower.count(pattern) for key, pattern in (HINTS | FATAL).items()}
    try:
        doc = _decode(console)
    except ValueError:
        return dict(bounded=True, frame=False, counts=counts, failed=[])
    return dict(bounded=True, frame=True, counts=counts,
                failed=[name for name in CHECKS if doc["checks"][name] is False])


def accept(console: bytes, challenge: str, spent_boot_ids: set[str]) -> dict:
    """Accept one app frame. A separate verified QMP shutdown is mandatory.

    Supply a snapshot *before* accounting this boot. The shared snapshot
    receives the new digest only on successful acceptance. The host must also
    durably reserve the challenge and burn observed identities on failures.
    """
    _need(type(challenge) is str and HEX32.fullmatch(challenge)
          and len(set(bytes.fromhex(challenge))) > 1, "invalid challenge")
    doc = _decode(console)
    lower = console.lower()
    _need(not any(marker in lower for marker in FATAL.values()), "conflicting serial evidence")
    boot = doc["boot_id"]
    _need(type(doc["challenge"]) is str and doc["challenge"] == challenge
          and _uuid(boot) and observed_boot_ids(console) == {boot}, "challenge or boot identity")
    _need(all(doc["checks"].values()) and all(_same(doc[k], v) for k, v in FIXED.items()),
          "guest evidence")
    _need(all(type(doc[k]) is int and low <= doc[k] <= high for k, (low, high) in BOUNDS.items()),
          "observation out of range")
    boot_hash = sha256(boot.encode("ascii")).hexdigest()
    with LOCK:
        _need(type(spent_boot_ids) is set and len(spent_boot_ids) < 32768 and all(
            type(k) is str and (HASH.fullmatch(k) or _uuid(k)) for k in spent_boot_ids),
            "invalid replay snapshot")
        _need(boot not in spent_boot_ids and boot_hash not in spent_boot_ids, "reused boot")
        spent_boot_ids.add(boot_hash)
    # Reconstruct from trusted constants and checked counts, never forward doc.
    return dict(**FIXED, checks=dict.fromkeys(CHECKS, True), boot_id_sha256=boot_hash,
                **{k: doc[k] for k in BOUNDS})
