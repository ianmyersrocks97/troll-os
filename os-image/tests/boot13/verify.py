"""Host-only verification. Callers own media authentication and durable one-use booking."""
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRODUCT = HERE.parent / "product_probe.py"
LOCK_PIN = "bc847d9708134096e0cc9b91f08d4c0d10c12873d23c37ee5c8ebf58e9d124e4"
NOTES = HERE.parent / "linux_notes13"
MEDIA = "82eee57952f0c9eaf5eaee9a549ca8b6f2bb145402658ba4601a44de79093317"
OVERLAY = "081bcaf36d133698eda9457970bcdd1a90060c65448f3af8c054a6f9079dadf2"


def checked(path, pin):
    if not (path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
            and 0 < path.stat().st_size <= 262144):
        raise ValueError("source")
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != pin:
        raise ValueError("source-hash")
    return raw


def trusted(path, pin):
    module = ModuleType("_hx13_" + path.stem)
    module.__file__ = str(path)
    old = sys.path[:]
    try:
        exec(compile(checked(path, pin), str(path), "exec"), module.__dict__)
        return module
    finally:
        sys.path[:] = old


f = trusted(HERE / "frames.py", "459a1cd42de21a50ce83c5c9e0a381242aff930e0100fe48fd4c3434212b7fce")
probe = trusted(PRODUCT, "1690a9becb17e2f836bfe8a7509fdad36e62efde28f12e6582dee239595f1e70")


def notes_checker():
    # The frozen checker imports its sibling by name. Keep that name local to this import.
    prior = sys.modules.get("contract")
    try:
        sys.modules["contract"] = trusted(
            NOTES / "contract.py", "7d89819f312bb6c39efbef3ce556ff06df207d69375c03d6b1079acd46d466ef")
        return trusted(NOTES / "check.py", "6797f47cdc651c48c4ebf89360f9739b4d1d2aecb4a8bc88a0bf50f3fcfe5761")
    finally:
        if prior is None:
            sys.modules.pop("contract", None)
        else:
            sys.modules["contract"] = prior


checker = notes_checker()


def guard():
    probe.guard()
    for directory in (HERE, NOTES, ROOT.parent / "genesis-checks-1217/boot13"):
        f.need(not os.path.lexists(directory / "STOP"), "STOP")
    checked(HERE.parent / "builder8/package-plan.json", f.PLAN)
    lock = json.loads(probe.read(ROOT, "os-image/tests/boot13/boot.lock.json",
                                 LOCK_PIN, limit=8192))
    f.need(lock["media_sha256"] == MEDIA and lock["overlay_sha256"] == OVERLAY == f.sha(f.wire(lock["members"]))
           and tuple(sorted(lock["members"])) == f.FILES and lock["image_id"] == f.IMAGE
           and lock["package_plan_sha256"] == f.PLAN and lock["runtime_media_sha256"] == f.RUNTIME
           and lock["notes_media_sha256"] == f.BRIDGE, "boot-overlay")


def line(console, prefix, limit):
    match = re.search(rb"^" + re.escape(prefix) + rb"([A-Za-z0-9+/=]{4,%d})\r?\n" % limit, console, re.M)
    f.need(match is not None, "serial-line")
    return prefix + match[1] + b"\n", match.start()


def media(expected):
    f.need(type(expected) is dict and set(expected) == {"image_id", "media_sha256"}
           and expected["image_id"] == f.IMAGE and f.pin(expected["media_sha256"]) not in (
               MEDIA, OVERLAY, f.PLAN, f.PAYLOAD, f.BRIDGE, f.RUNTIME), "product-media")


def parse(console, product, expected):
    guard()
    media(expected)
    f.need(type(console) is bytes and len(console) <= f.MAX_CONSOLE and console.count(b"HIVE_NOTES") == 1
           and b"HIVE_W14_" not in console and f.STAMP not in console
           and f.STAGE.lower() not in console.lower(), "serial")  # A stage line is always a guest failure.
    notes_line, notes_at = line(console, f.NOTES, f.MAX_NOTES)
    value = f.decode(notes_line, f.NOTES)
    token = f.challenge(value["challenge"])
    boot = f.boot(value["boot_id"])
    if product is None:
        denied = re.search(rb"^HIVE_BOOT13_REFUSED:product\r?\n", console, re.M)
        f.need(denied is not None and denied.start() < notes_at and console.count(b"HIVE_BOOT13_") == 1
               and b"HIVE_PRODUCT_" not in console, "missing-refusal")
        product_line = None
    else:
        f.need(type(product) is dict and console.count(b"HIVE_PRODUCT_") == 1
               and b"HIVE_BOOT13_" not in console, "product-count")
        product_line, product_at = line(console, f.PRODUCT, f.MAX_PRODUCT)
        f.need(product_at < notes_at and f.encode(f.PRODUCT, product) == product_line, "product-line")
    raw = f.wire(value["notes"]) + b"\n"
    verified = checker.validate(raw)
    binding = f.binding(token, boot, OVERLAY, product_line, raw)
    f.need(f.encode(f.NOTES, binding) == notes_line, "boot-binding")
    guard()
    return dict(boot={k: v for k, v in binding.items() if k != "notes"}, notes=verified)


def closed(fn):
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (KeyError, OSError, IndexError, TypeError, AttributeError, OverflowError, RecursionError):
            raise ValueError("malformed boot evidence") from None
    return call


@closed
def verify_notes(console, product, expected):
    """The caller must pass the output of product_probe.verify for this exact trial."""
    f.need(type(product) is dict, "verified-product-required")
    return parse(console, product, expected)


@closed
def verify(issued, expected, console, now, seen=None):
    """Both records, cross-bound to one boot. Does not consume a host ledger entry."""
    guard()
    product = probe.verify(issued, expected, console, now, seen)
    return dict(product=product, **verify_notes(console, product, expected))


@closed
def verify_notes_only(issued, expected, console, now, seen=None):
    """Diagnostic result only. Requires an explicit product refusal, never a product pass."""
    guard()
    media(expected)
    f.need(type(issued) is dict and set(issued) == {"challenge", "profile", "issued_utc", "expires_utc", "delivery"}
           and issued["profile"] == f.PROFILE, "issuance")
    token = f.challenge(issued["challenge"])
    f.need(issued["delivery"] == {"fw_cfg": {"name": probe.FW_CFG, "string": token},
                                  "kernel_arg": f"{probe.KERNEL_ARG}={token}"}, "delivery")
    start, end = probe.when(issued["issued_utc"]), probe.when(issued["expires_utc"])
    f.need(start <= now < end and end - start <= timedelta(seconds=probe.TTL_MAX), "trial-window")
    _, _, base = probe.stock()
    profile = probe.profiles(probe.load_evidence(), base)[f.PROFILE]
    probe.live(profile, now)
    f.need(expected["media_sha256"] not in probe.stock_hashes(profile), "stock-media")
    diagnostic = parse(console, None, expected)
    boot = diagnostic["boot"]
    prior = set() if seen is None else seen
    f.need(boot["challenge"] == token and boot["boot_id"] not in prior and token not in prior,
           "foreign-or-used")
    return dict(product=None, **diagnostic)
