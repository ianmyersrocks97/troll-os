"""Pure serial framing and expected Debian guest facts. No service operations."""
import base64
import errno
from hashlib import sha256
import json
import re
import uuid

IMAGE = "hexgenie-debian13-boot13-v1"
KERNEL = "6.12.121+deb13-amd64"
PROFILE = "debian13"
PRODUCT = b"HIVE_PRODUCT_V1:"
NOTES = b"HIVE_NOTES13_V1:"
REFUSED = b"HIVE_BOOT13_REFUSED:"
STAMP = b"HX_PRODUCT_EXIT_0:"
MAX_PRODUCT = 98304
MAX_NOTES = 8192
MAX_CONSOLE = 4 * 1024 * 1024
PLAN = "7e43425b58ba965bbd331977b623d4350977b28cb40b0836646f7a1a7946ed22"
MEASURE = "55260339e9ccf0037410523dd871cf10d32d15dffa6dab54de833c5ed1fd80bf"
TARGET = "8447a10dc674f5f80c0915a830162573ac097b20de365b58be55dac9ec9e88c4"
RUNTIME_PATHS = "4d428046b5d30e4e58c5cc750a3ff09594b094ed10dc0e76c82c0ebf45977388"
PAYLOAD = "b4d9bc63e51a3a83eb41ff6f84621624db7ff0e0948472d3f36d7d30aa991c20"
RUNTIME = "586c37d7e753d20b660f9dc5250c411e07100340472ccbe3a4a511f98cfa97e2"
BRIDGE = "f86b643e1e23661446b0c476a6c7a2955c5144936f3757737894f18ae29c65f9"
NOTES_CODE = "5e46d8258584c7de5a404392a4e4251a609046d8ca811b0206771330f7e1cfe3"
FIXTURE = "4b8cc3d638745bc469d55ec0888e70815ebf8dadd5c4aafb2ac97f4417f443df"
OBSERVED = "16020698eac74ba0f043671ad47776882c394dbf58d36167680a73e4e013b9c8"
SQL_FILES = "2ece03fea37f53973967abc2825731837217f5e5b63c2b886d401e8a37309801"
FILES = (
    "etc/systemd/system/hexgenie-check.service", "etc/systemd/system/hexgenie-emitter.service",
    "usr/lib/hexgenie-boot13/accept.py", "usr/lib/hexgenie-boot13/frames.py",
    "usr/lib/hexgenie-boot13/measure.json", "usr/lib/hexgenie-boot13/stamp.py",
    "usr/libexec/hexgenie-product-probe/fixture/cases.json",
    "usr/libexec/hexgenie-product-probe/fixture/comparison_fixture.py",
    "usr/libexec/hexgenie-product-probe/fixture/shop.sqlite",
    "usr/libexec/hexgenie-product-probe/fixture/sqlcheck.py",
    "usr/libexec/hexgenie-product-probe/guest_emit.py", "usr/libexec/hexgenie-product-probe/image-id",
)


# A supervisor exit names its phase and one fixed code on serial, never a path, value or message.
STAGE = b"HX_BOOT13_STAGE:"
PHASES = ("identity", "measure", "claim", "product", "notes", "postflight", "import", "exec")
# Written only by the check unit's ExecStopPost hook for a failure before Python ran (one fixed word each).
EXEC = frozenset(("usage", "lib", "chdir", "exec", "limits", "stdout", "group", "user", "caps", "nnp",
                  "seccomp", "timeout", "signal", "oom", "other"))
CODES = frozenset((
    "STOP", "alternate-boot", "boot-command", "cap-ambient", "cap-bnd-extra", "cap-bnd-missing", "cap-eff-extra",
    "cap-eff-missing", "cap-format", "cap-inheritable", "cap-prm-extra", "cap-prm-missing", "challenge-channel", "claim", "claim-readback",
    "cmdline", "console", "debian-guest", "dpkg", "dpkg-fields", "dpkg-state", "file-kind", "file-race",
    "image-id", "init", "measurement-lock", "network", "notes-exit", "notes-overflow", "notes-supervisor",
    "notes-timeout", "overlay-mode", "ownership", "package-data", "package-link", "package-set", "path-lock",
    "postflight", "no-new-privs", "read", "serial", "serial-write", "base64", "boot-id", "canonical", "challenge",
    "comparison", "digest", "frame", "frame-length", "message", "notes-header", "notes-length",
    "product-header", "product-inventory", "EPERM", "ENOENT", "ESRCH", "EINTR", "EIO", "ENXIO", "E2BIG",
    "EBADF", "ECHILD", "EAGAIN", "ENOMEM", "EACCES", "EBUSY", "EEXIST", "ENODEV", "ENOTDIR", "EISDIR",
    "EINVAL", "ENFILE", "EMFILE", "ENOTTY", "EFBIG", "ENOSPC", "EROFS", "ELOOP", "ENAMETOOLONG", "ENOSYS",
    "os", "other"))


def need(ok, why):
    if not ok:
        raise ValueError(why)


def stage(phase, error):
    """One bounded LF line. Unknown phases or codes collapse to fixed words; error text never leaves."""
    if isinstance(error, OSError):
        code = errno.errorcode.get(error.errno, "os")
        code = code if code in CODES else "os"
    else:
        code = str(error) if type(error) is ValueError and str(error) in CODES else "other"
    return b"\n" + STAGE + (phase if phase in PHASES else "other").encode("ascii") + b":" + code.encode("ascii") + b"\n"


def sha(data):
    return sha256(data).hexdigest()


def wire(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def canonical(raw):
    try:
        value = json.loads(raw.decode("ascii"))
        need(type(value) is dict and wire(value) == raw, "canonical")
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError("message") from None
    return value


def challenge(value):
    need(type(value) is str and re.fullmatch("[0-9a-f]{32}", value)
         and len(set(bytes.fromhex(value))) > 1, "challenge")
    return value


def boot(value):
    need(type(value) is str and str(uuid.UUID(value)) == value and uuid.UUID(value).version == 4, "boot-id")
    return value


def pin(value):
    need(type(value) is str and re.fullmatch("[0-9a-f]{64}", value), "digest")
    return value


def encode(prefix, doc):
    data = base64.b64encode(wire(doc))
    need(prefix in (PRODUCT, NOTES) and 4 <= len(data) <= (MAX_PRODUCT if prefix == PRODUCT else MAX_NOTES),
         "frame-length")
    return prefix + data + b"\n"


def decode(line, prefix):
    need(type(line) is bytes and line.startswith(prefix) and line.endswith(b"\n")
         and len(line) <= len(prefix) + (MAX_PRODUCT if prefix == PRODUCT else MAX_NOTES) + 1, "frame")
    raw = base64.b64decode(line[len(prefix):-1], validate=True)
    doc = canonical(raw)
    need(encode(prefix, doc) == line, "base64")
    return doc


def product(line, token, boot_id):
    doc = decode(line, PRODUCT)
    base = dict(profile=PROFILE, os="debian:13", image_id=IMAGE, challenge=challenge(token), boot_id=boot(boot_id),
                uid=65534, gid=65534, machine="x86_64", network=["lo"], python="3.13.5", sqlite="3.46.1",
                fresh_marker=True, archive=FIXTURE, payload_sha256=PAYLOAD)
    need(set(doc) == base.keys() | {"inventory", "result"}
         and wire({key: doc[key] for key in base}) == wire(base), "product-header")
    need(type(doc["inventory"]) is dict and len(doc["inventory"]) == 89
         and sha(wire(doc["inventory"])) == PAYLOAD, "product-inventory")
    result = doc["result"]
    need(type(result) is dict and set(result) == {"trial", "files", "observed"} and result["trial"] == token
         and sha(wire(result["observed"])) == OBSERVED and sha(wire(result["files"])) == SQL_FILES,
         "comparison")
    return doc


def notes(raw):
    need(type(raw) is bytes and 0 < len(raw) <= 4096 and raw.endswith(b"\n"), "notes-length")
    record = canonical(raw[:-1])
    need(record.get("schema") == "hexgenie-linux-notes13-v1" and record.get("status") == "PASS"
         and record.get("code") == NOTES_CODE, "notes-header")
    return record


def binding(token, boot_id, overlay, line, raw):
    if line is not None:
        product(line, token, boot_id)
    return dict(schema="hexgenie-debian-boot13-v1", challenge=challenge(token), boot_id=boot(boot_id),
                image_id=IMAGE, profile=PROFILE, kernel=KERNEL, pid1="systemd", network=["lo"],
                package_plan_sha256=PLAN, package_count=111, packages_sha256=TARGET,
                path_count=29, paths_sha256=RUNTIME_PATHS, payload_sha256=PAYLOAD,
                runtime_media_sha256=RUNTIME, notes_media_sha256=BRIDGE, overlay_sha256=pin(overlay),
                product_line_sha256=sha(line) if line is not None else None,
                notes_sha256=sha(raw), notes=notes(raw))
