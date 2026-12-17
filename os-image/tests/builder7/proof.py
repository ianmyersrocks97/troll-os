"""Independent host checks for the networkless minbase bootstrap on a fresh disk."""
from base64 import b64decode, b64encode
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import tarfile
import textwrap


def need(ok, message):
    if not ok:
        raise ValueError(message)


def fingerprint(rows):
    return sha256("".join(k+"\0"+v+"\n" for k, v in sorted(rows.items())).encode("ascii")).hexdigest()


def canonical(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def unique(pairs):
    values = dict(pairs)
    need(len(values) == len(pairs), "duplicate field")
    return values


def identities(raw, names):
    """Only the trixie suite used by debootstrap. Independently hash the chosen deb names."""
    need(len(names) == len(set(names)) == 78 and
         sha256(("\n".join(sorted(names))+"\n").encode("ascii")).hexdigest() ==
         "ea2650348db3a7daa4381394459d6e122369d4aa541116373098c2090b376630", "wrong suite")
    want = set(names)
    versions, archives = {}, {}
    for package in raw.split(b"\n\n"):
        if not package.startswith(b"Package: "):
            continue
        name = package.partition(b"\n")[0][9:].decode("ascii")
        if name not in want:
            continue
        values = unique(re.findall(rb"^(Version|Architecture|SHA256|Filename): (.*)$", package, re.M))
        need(name not in versions and len(values) == 4, "ambiguous Debian identity")
        version = values[b"Version"].decode("ascii")
        arch = values[b"Architecture"].decode("ascii")
        digest = values[b"SHA256"].decode("ascii")
        need(arch in ("amd64", "all") and re.fullmatch("[a-f0-9]{64}", digest) and
             re.fullmatch(r"(?:[0-9]+:)?[0-9][A-Za-z0-9.+~-]{0,63}", version), "Debian identity")
        versions[name] = version
        cache = f"{name}_{version.replace(':','%3a')}_{arch}.deb"
        need(cache not in archives, "duplicate archives")
        archives[cache] = digest
    need(versions.keys() == want, "incomplete minbase")
    return versions, fingerprint(archives)


def lock(mirror, names):
    with tarfile.open(mirror, "r:") as tar:
        member = tar.getmember("mirror/debian/dists/trixie/main/binary-amd64/Packages.xz")
        need(member.isreg() and member.size < 20_000_000, "Packages.xz shape")
        raw = tar.extractfile(member).read()
    need(sha256(raw).hexdigest() == "be3d7d96a040eda0505c1808cccc67f183bbc05dff0842c50f88e6c396557412",
         "Packages.xz identity")
    return identities(lzma.decompress(raw), names)


def seed(original, guest, identities):
    """Extend the approved builder seed directly after its complete B6 report."""
    text = original["user-data"]
    entry = "     b6_closure(msg['challenge'],msg['boot_id'])\n"
    define = "\n    b6_checkpoint('layout')\n    b6_layout()\n    guest()\n    HX_UNPACK\n"
    need(text.count(define) == text.count(entry) == 1 and "HX_UNPACK" not in guest, "injection boundary")
    # Load Fedora's dynamic resource extension before the namespace worker chroots.
    code = 'import resource\nB7_EXPECTED = '+canonical(identities).decode("ascii")+'\n'+guest.rstrip()
    text = text.replace(entry, entry+"     b7_run(msg['challenge'],msg['boot_id'])\n")
    text = text.replace(define, "\n"+textwrap.indent(code, "    ")+define)
    need(text.isascii() and len(text) < 128000, "seed too large")
    piece = textwrap.dedent(text.split("<<'HX_UNPACK'\n")[1].split("\n    HX_UNPACK\n")[0])
    compile(piece, "<NoCloud:builder7>", "exec")
    return dict(original, **{"user-data":text})


STAGES = ["layout", "expect", "tools", "prepare", "probe", "install", "audit", "judge", "clean", "done"]


def decode(raw):
    need(type(raw) is bytes and len(raw) <= 4194304 and raw.count(b"HX_B7:") == 1, "missing or duplicate B7")
    match = re.search(rb"^HX_B7:([a-zA-Z0-9+/=]{4,3060})\r?\n", raw, re.M)
    need(match, "noncanonical B7")
    decoded = b64decode(match[1], validate=True)
    row = json.loads(decoded, object_pairs_hook=unique)
    need(type(row) is dict and b64encode(decoded) == match[1] and canonical(row) == decoded, "B7 fields")
    return row


def stage_names(raw):
    steps = re.findall(rb"^HX_B7_STAGE:([a-z]{1,10})\r?\n", raw, re.M)
    need(len(steps) <= len(STAGES) and raw.count(b"HX_B7_STAGE:") == len(steps), "unexpected stage")
    return [s.decode("ascii") for s in steps]


def verify(raw, token, boot, versions, archives):
    row = decode(raw)
    need(row.get("challenge") == token and row.get("boot_id") == boot and
         re.fullmatch("[a-f0-9]{32}", token) and re.fullmatch("[a-f0-9-]{36}", boot), "foreign guest")
    need(row.get("ok") is True and row.get("status") == "base-installed-verified"
         and row.get("count") == 78 and row.get("target_removed") is True
         and row.get("cleaned") is True and b"HX_B7_DIAG:" not in raw, "guest did not finish")
    need(stage_names(raw) == STAGES, "guest stage order")
    need(row["expected_sha256"] == row["installed_sha256"] == fingerprint(versions)
         and row["archives_sha256"] == archives, "package readback")
    for field in ("usr_tree_sha256", "keyring_sha256", "log_sha256"):
        need(re.fullmatch("[0-9a-f]{64}", row[field]) and row[field] != "0"*64, "missing inventory proof")
    md5, limits, install = row["md5"], row["limits"], row["debootstrap"]
    need(md5["pkgs"] + md5["nomd5"] == 78 and md5["pkgs"] >= 70 and
         md5["files"] > 0 and md5["bytes"] > 0 and row["log_bytes"] > 0, "installed file survey")
    need(limits["namespaces"] == ["mnt","pid","ipc","uts","net"] and limits["free_before"] >= 1200000000
         and limits["mem_kb"] >= 3400000 and limits["caps_dropped"] >= 25, "containment")
    need(type(install["rc"]) is int and install["rc"] == 0 and 0 < install["wall"] <= 425
         and re.fullmatch("[0-9a-f]{64}", install["stdout_sha256"]) and install["stdout_bytes"] > 0,
         "installation")
    return row
