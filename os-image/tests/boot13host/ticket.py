"""Append-only trial accounting for a disposable diskless boot. No raw logs or case material."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import base64
import json
import os
import re
import stat
import uuid

LIMIT = 4194304
FRAMES = (b"HIVE_PRODUCT_V1:", b"HIVE_NOTES13_V1:")
STAGE = b"HX_BOOT13_STAGE:"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def key(value):
    need(type(value) is str and (re.fullmatch("[0-9a-f]{32}",value) or valid_boot(value)),
         "invalid identifier")
    return sha256(value.encode("ascii")).hexdigest()


def valid_boot(value):
    if type(value) is str and re.fullmatch("[0-9a-f-]{36}", value):
        try:
            parsed = uuid.UUID(value)
            return parsed.version == 4 and str(parsed) == value
        except ValueError:
            pass
    return False


def wire(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode("ascii")


def append(path, obj):
    data = wire(obj)
    need(len(data) <= 512 << 10, "record limit")
    with path.open("xb") as sink:
        need(sink.write(data) == len(data),"short record")
        sink.flush()
        os.fsync(sink.fileno())
    need(path.resolve(strict=True) == path and path.stat().st_nlink == 1 and
         path.read_bytes() == data,"record readback")


class Spent:
    """Snapshot of identifiers consumed before this launch. Only digest filenames are kept."""
    def __init__(self, directory):
        if not os.path.lexists(directory):
            directory.mkdir(mode=0o700)
        st = directory.lstat()
        need(directory.is_absolute() and directory.resolve(strict=True)==directory and
             stat.S_ISDIR(st.st_mode),"unsafe replay ledger")
        self.origin, self.path = st,directory
        self.old = set()
        for item in directory.iterdir():
            info = item.lstat()
            need(stat.S_ISDIR(info.st_mode) and item.resolve(strict=True)==item
                 and re.fullmatch("[0-9a-f]{64}",item.name) and len(self.old)<32768,"ledger entry")
            self.old.add(item.name)

    def __contains__(self, value):
        return key(value) in self.old

    def burn(self, value):
        digest = key(value)
        need(digest not in self.old and os.path.samestat(self.origin,self.path.lstat())
             and self.path.resolve(strict=True)==self.path,"prior or changed trial")
        try:
            (self.path/digest).mkdir(mode=0o700)
        except FileExistsError:
            raise ValueError("duplicate trial identifier") from None
        return digest


def observed_ids(console):
    """Never accept through this decoder. Even a partial or refused result consumes visible UUIDs."""
    need(type(console) is bytes and len(console) <= LIMIT,"console limit")
    found = set()
    for prefix in FRAMES:
        need(console.count(prefix) <= 12,"marker flood")
        for match in re.finditer(rb"(?m)^"+prefix+rb"([a-zA-Z0-9+/=]{4,98304})\r?$", console):
            try:
                value = json.loads(base64.b64decode(match[1], validate=True))
                if type(value) is dict and valid_boot(value.get("boot_id")):
                    found.add(value["boot_id"])
            except (RecursionError,ValueError,UnicodeError):
                continue
    return found


def diagnostics(console):
    """Do not persist tty data, secrets, arbitrary unit names or the challenge."""
    need(type(console) is bytes and len(console) <= LIMIT, "console limit")
    flags = {
        "product": FRAMES[0], "notes": FRAMES[1], "product_refusal": b"HIVE_BOOT13_REFUSED:product",
        "notes_refusal": b"HIVE_BOOT13_REFUSED:notes", "stock": b"HIVE_W14_", "panic": b"kernel panic",
        "traceback": b"Traceback (most recent call last)", "oom": b"out of memory", "avc": b"apparmor=\"denied\"",
        "unpack": b"initramfs unpacking failed", "no_init": b"failed to execute", "error": b"error:",
        "service_failed": b"failed to start", "poweroff": b"power down", "emergency": b"emergency mode",
        "stage": STAGE,
    }
    lower = console.lower()
    return dict(bytes=len(console),sha256=sha256(console).hexdigest(),
                counts={k:lower.count(p.lower()) for k,p in flags.items()})


def stages(console, vocab):
    """Guest stop markers as fixed enum pairs only. Anything outside the vocabulary is recorded as 'other'.
    The unit's exec hook has its own codes; the import guard only ever says 'other'."""
    found = re.findall(rb"(?m)^"+STAGE+rb"([a-z]{1,12}):([A-Za-z0-9-]{1,24})\r?$", console)[:4]
    pairs = []
    for p, c in found:
        p = p.decode() if p.decode() in vocab.PHASES else "other"
        allowed = vocab.EXEC if p == "exec" else {"other"} if p in ("import", "other") else vocab.CODES
        pairs.append([p, c.decode() if c.decode() in allowed else "other"])
    return pairs


def consume(console,issued,expected,now,seen,verifier,witness):
    diag = witness["serial_check"] = diagnostics(console)
    if diag["counts"]["stage"]:  # Same case-folded test as the count, so a counted marker is never skipped.
        diag["stages"] = stages(console, verifier.f)
    observed = observed_ids(console)
    # This is also done for diagnostics, noncanonical records, or replies to a wrong challenge.
    for value in sorted(observed):
        seen.burn(value)
    # A stage line is a guest stop that never prints a boot record: report it before the identifier check.
    # Only the enum pairs from stages() reach the reason, never console text.
    if diag["counts"]["stage"]:
        raise ValueError("guest stage " + (",".join(p + ":" + c for p, c in diag["stages"]) or "unparsed"))
    need(len(observed)==1,"guest boot identifier missing or ambiguous")
    boot = next(iter(observed))
    witness["boot_id_sha256"] = key(boot)
    need(not any(diag["counts"][k] for k in ("panic","stock","oom","unpack","traceback","emergency")),
         "guest failure marker")
    if diag["counts"]["product_refusal"]:
        diagnostic = verifier.verify_notes_only(issued,expected,console,now,seen)
        need(diagnostic["boot"]["boot_id"]==boot and diagnostic["product"] is None, "invalid diagnostic")
        witness["diagnostic_notes"] = diagnostic["notes"]
        raise ValueError("product refused")
    result = verifier.verify(issued,expected,console,now,seen)
    need(result["product"]["boot_id"] == result["boot"]["boot_id"] == boot and
         result["product"]["challenge"] == result["boot"]["challenge"] == issued["challenge"],
         "guest record identity")
    return result


def clean_path(folder):
    need(folder.resolve(strict=True)==folder and folder.is_dir() and not os.path.lexists(folder/"STOP"),
         "evidence directory")


@contextmanager
def exclusive(folder):
    """A busy builder and any interrupted boot require inspection before reuse."""
    clean_path(folder)
    lock = folder/"builder6-running"
    lock.mkdir(mode=0o700)
    st = lock.lstat()
    try:
        clean_path(lock)
        yield
    finally:
        need(os.path.samestat(st,lock.lstat()) and lock.resolve(strict=True)==lock,"changed run lock")
        lock.rmdir()


@contextmanager
def copies(files, transfer, scratch, check):
    """Stream two known read-only inputs to a fresh RAM directory. Never unlink another file."""
    made = {}
    complete = sha256()
    try:
        for attr, name in (("kernel","vmlinuz"),("initrd","root.cpio.gz")):
            src,dst = files/name,scratch/name
            check(scratch.parent)
            expected = transfer[attr+"_bytes"]
            info = src.lstat()
            need(src.resolve(strict=True)==src and stat.S_ISREG(info.st_mode) and info.st_nlink==1 and
                 type(expected) is int and expected==info.st_size and 1024<=expected<(480<<20),"input type")
            hashed = sha256()
            with src.open("rb") as source, dst.open("xb") as tmp:
                made[dst] = os.fstat(tmp.fileno())
                need(os.path.samestat(info,os.fstat(source.fileno())), "input identity")
                left = expected
                while left:
                    data = source.read(min(1048576,left))
                    need(data and tmp.write(data)==len(data),"short RAM staging")
                    complete.update(data)
                    hashed.update(data)
                    left -= len(data)
                need(not source.read(1) and hashed.hexdigest()==transfer[attr+"_sha256"],"input digest")
                tmp.flush()
                os.fsync(tmp.fileno())
                os.fchmod(tmp.fileno(),0o400)
            current = src.lstat()
            need(os.path.samestat(info,current) and current.st_mtime_ns==info.st_mtime_ns,
                 "input replaced")
        check(scratch.parent)
        need(complete.hexdigest()==transfer["media_sha256"],"medium digest")
        yield scratch/"vmlinuz",scratch/"root.cpio.gz"
    finally:
        for dst,created in made.items():
            info = dst.lstat()
            need(dst.parent==scratch and dst.resolve(strict=True)==dst and
                 os.path.samestat(info,created) and info.st_nlink==1,"changed staged file")
            dst.unlink()
